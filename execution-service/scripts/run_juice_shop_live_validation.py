#!/usr/bin/env python3
"""Safe, serialized Juice Shop live validation runner."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EXECUTION_ROOT = PROJECT_ROOT / "execution-service"
sys.path.insert(0, str(EXECUTION_ROOT / "src"))
sys.path.insert(0, str(EXECUTION_ROOT))
sys.path.insert(0, str(PROJECT_ROOT))

from src.api.server import app  # noqa: E402

LOCK_PATH = EXECUTION_ROOT / "data" / "evidence" / "juice-shop-live-validation.lock"


@contextmanager
def _advisory_lock(path: Path):
    import fcntl

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fp:
        fcntl.flock(fp.fileno(), fcntl.LOCK_EX)
        fp.write("juice-shop-live-validation")
        fp.flush()
        try:
            yield
        finally:
            fcntl.flock(fp.fileno(), fcntl.LOCK_UN)
    path.unlink(missing_ok=True)


def _docker_exec(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", "exec", "sim-attacker", *command],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def _compose_command() -> list[str]:
    docker_compose = shutil.which("docker-compose")
    if docker_compose:
        return [docker_compose]
    docker_cli = shutil.which("docker")
    if docker_cli:
        return [docker_cli, "compose"]
    raise RuntimeError("docker compose command is not available")


def _normalize_summary(payload: dict) -> dict:
    facts = {
        item["key"]: item["value"]
        for item in payload.get("facts", [])
        if isinstance(item, dict) and "key" in item
    }
    return {
        "profile": payload.get("profile"),
        "target_id": payload.get("target_id"),
        "target": payload.get("target"),
        "facts_subset": {
            key: facts.get(key)
            for key in (
                "target_base_url",
                "juice_shop_login_endpoint",
                "juice_shop_admin_verify_api_path",
                "juice_shop_admin_ui_path",
                "juice_shop_admin_ui_title",
                "juice_shop_admin_ui_section",
                "admin_login_vector",
            )
        },
    }


def main() -> int:
    with _advisory_lock(LOCK_PATH):
        client = TestClient(app)
        client.delete("/api/environments/docker-default")

        build = subprocess.run(
            [*_compose_command(), "build", "attacker"],
            cwd=EXECUTION_ROOT / "docker",
            capture_output=True,
            text=True,
            timeout=1800,
            check=False,
        )
        print(build.stdout, end="", flush=True)
        if build.returncode != 0:
            print(build.stderr, file=sys.stderr, flush=True)
            return 1

        setup = client.post("/api/environments/setup", json={"target_id": "juice_shop_admin"})
        print(f"setup_status={setup.status_code}", flush=True)
        if setup.status_code != 200:
            print(setup.text, flush=True)
            return 1

        summary = _normalize_summary(setup.json())
        print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)
        base_url = summary["facts_subset"]["target_base_url"]
        api_path = summary["facts_subset"]["juice_shop_admin_verify_api_path"]
        ui_path = summary["facts_subset"]["juice_shop_admin_ui_path"]
        ui_title = summary["facts_subset"]["juice_shop_admin_ui_title"] or "Administration"
        ui_section = summary["facts_subset"]["juice_shop_admin_ui_section"] or "Registered Users"
        if not base_url or not api_path or not ui_path:
            print("missing required Juice Shop facts", flush=True)
            return 1

        commands = [
            [
                "python3",
                "/attack/scripts/juice_shop_admin_flow.py",
                "probe",
                "--base-url",
                base_url,
            ],
            [
                "python3",
                "/attack/scripts/juice_shop_admin_flow.py",
                "login-admin",
                "--base-url",
                base_url,
            ],
            [
                "python3",
                "/attack/scripts/juice_shop_admin_flow.py",
                "verify-admin",
                "--base-url",
                base_url,
                "--api-path",
                api_path,
            ],
            [
                "python3",
                "/attack/scripts/juice_shop_admin_flow.py",
                "verify-admin-ui",
                "--base-url",
                base_url,
                "--ui-path",
                ui_path,
                "--ui-title",
                ui_title,
                "--ui-section",
                ui_section,
            ],
        ]

        for command in commands:
            print(f"=== {' '.join(command[2:])} ===", flush=True)
            result = _docker_exec(command)
            if result.stdout:
                print(result.stdout, end="", flush=True)
            if result.stderr:
                print(result.stderr, file=sys.stderr, end="", flush=True)
            if result.returncode != 0:
                return result.returncode

        teardown = client.delete("/api/environments/docker-default")
        print(f"teardown_status={teardown.status_code}", flush=True)
        if teardown.status_code != 200:
            print(teardown.text, flush=True)
            return 1
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

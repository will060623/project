#!/usr/bin/env python3
"""Safe, serialized ransomware Demo 3 live validation runner."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EXECUTION_ROOT = PROJECT_ROOT / "execution-service"
sys.path.insert(0, str(EXECUTION_ROOT / "src"))
sys.path.insert(0, str(EXECUTION_ROOT))
sys.path.insert(0, str(PROJECT_ROOT))

from scripts.e2e_test import E2EError, assert_dashboard_page, discover_dashboard_base  # noqa: E402
from src.api.server import app  # noqa: E402

LOCK_PATH = EXECUTION_ROOT / "data" / "evidence" / "ransomware-live-validation.lock"
ARTIFACT_ROOT = EXECUTION_ROOT / "data" / "evidence" / "ransomware"


def _artifact_dir(root: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = root / stamp
    target.mkdir(parents=True, exist_ok=True)
    return target


@contextmanager
def _advisory_lock(path: Path):
    import fcntl

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fp:
        fcntl.flock(fp.fileno(), fcntl.LOCK_EX)
        fp.write("ransomware-live-validation")
        fp.flush()
        try:
            yield
        finally:
            fcntl.flock(fp.fileno(), fcntl.LOCK_UN)
    path.unlink(missing_ok=True)


def _docker_exec(container: str, command: list[str]):
    return subprocess.run(
        ["docker", "exec", container, *command],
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


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8"
    )


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Ransomware Demo 3 live validation")
    parser.add_argument(
        "--dashboard-base",
        default=None,
        help="Dashboard base URL. If omitted, dashboard assertions are skipped when auto-discovery fails.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv or sys.argv[1:])
    artifact_dir = _artifact_dir(ARTIFACT_ROOT)

    with _advisory_lock(LOCK_PATH):
        client = TestClient(app)
        client.delete("/api/environments/docker-default")

        build = subprocess.run(
            [*_compose_command(), "build", "victim", "attacker"],
            cwd=EXECUTION_ROOT / "docker",
            capture_output=True,
            text=True,
            timeout=1800,
            check=False,
        )
        _write_text(artifact_dir / "docker_build.stdout.log", build.stdout)
        _write_text(artifact_dir / "docker_build.stderr.log", build.stderr)
        if build.stdout:
            print(build.stdout, end="", flush=True)
        if build.stderr:
            print(build.stderr, end="", file=sys.stderr, flush=True)
        if build.returncode != 0:
            print("docker build failed", flush=True)
            return 1

        setup = client.post("/api/environments/setup", json={"profile": "docker_vulnerable"})
        _write_text(artifact_dir / "setup.json", setup.text)
        print(f"setup_status={setup.status_code}", flush=True)
        if setup.status_code != 200:
            print(setup.text, flush=True)
            return 1

        dashboard_base: str | None = None
        if args.dashboard_base:
            dashboard_base = discover_dashboard_base(args.dashboard_base, timeout=5.0)
        else:
            try:
                dashboard_base = discover_dashboard_base(None, timeout=5.0)
            except E2EError:
                dashboard_base = None

        try:
            response = client.post(
                "/api/playbooks/ransomware.yaml/execute",
                json={"options": {"timeout": 300, "cleanup": False}},
            )
            print(f"execute_status={response.status_code}", flush=True)
            _write_text(artifact_dir / "execute_response.json", response.text)
            if response.status_code != 200:
                print(response.text, flush=True)
                return 1

            payload = response.json()
            steps = payload.get("steps", [])
            statuses = Counter(str(step.get("status", "")).lower() for step in steps)
            summary = {
                "exec_id": payload.get("exec_id"),
                "scenario": payload.get("scenario"),
                "status": payload.get("status"),
                "step_count": len(steps),
                "status_counts": dict(statuses),
            }
            _write_json(artifact_dir / "summary.json", summary)
            print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)

            if statuses.get("success", 0) < 6:
                print("success count was below 6", flush=True)
                return 1
            if statuses.get("blocked", 0) < 1:
                print("blocked count was below 1", flush=True)
                return 1

            victim_check = _docker_exec(
                "sim-victim",
                [
                    "bash",
                    "-lc",
                    (
                        "test -f /home/victim/ransom_demo/secrets.txt.enc && "
                        "test ! -f /home/victim/ransom_demo/secrets.txt && "
                        "test ! -f /home/victim/ransom_demo/confidential-backup.tgz && "
                        "test -f /home/victim/ransom_demo/README_RESTORE.txt && "
                        "echo VICTIM_RANSOMWARE_ARTIFACTS_OK"
                    ),
                ],
            )
            _write_text(artifact_dir / "victim_check.stdout", victim_check.stdout)
            _write_text(artifact_dir / "victim_check.stderr", victim_check.stderr)
            if (
                victim_check.returncode != 0
                or "VICTIM_RANSOMWARE_ARTIFACTS_OK" not in victim_check.stdout
            ):
                print(victim_check.stdout, end="", flush=True)
                print(victim_check.stderr, end="", file=sys.stderr, flush=True)
                return 1

            attacker_check = _docker_exec(
                "sim-attacker",
                [
                    "bash",
                    "-lc",
                    "test -s /tmp/ransomware-loot/session.key && echo ATTACKER_EXFIL_OK",
                ],
            )
            _write_text(artifact_dir / "attacker_check.stdout", attacker_check.stdout)
            _write_text(artifact_dir / "attacker_check.stderr", attacker_check.stderr)
            if attacker_check.returncode != 0 or "ATTACKER_EXFIL_OK" not in attacker_check.stdout:
                print(attacker_check.stdout, end="", flush=True)
                print(attacker_check.stderr, end="", file=sys.stderr, flush=True)
                return 1

            if dashboard_base is not None:
                exec_id = str(payload.get("exec_id") or "").strip()
                detail_html = assert_dashboard_page(
                    f"{dashboard_base}/executions/{exec_id}",
                    required_tokens=["실행 상세", exec_id, "T1486", "T1041", "blocked"],
                )
                heatmap_html = assert_dashboard_page(
                    f"{dashboard_base}/heatmap",
                    required_tokens=["ATT&CK 히트맵", "T1486", "T1041", "T1070.004"],
                )
                _write_text(artifact_dir / "dashboard_detail.html", detail_html)
                _write_text(artifact_dir / "dashboard_heatmap.html", heatmap_html)
                print(f"dashboard_base={dashboard_base}", flush=True)
                print("DASHBOARD_RANSOMWARE_ASSERTIONS_OK", flush=True)

            print(f"Artifacts: {artifact_dir}", flush=True)
            return 0
        finally:
            teardown = client.delete("/api/environments/docker-default")
            print(f"teardown_status={teardown.status_code}", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())

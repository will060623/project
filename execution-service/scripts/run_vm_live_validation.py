#!/usr/bin/env python3
"""Safe, serialized VM live validation runner.

This script exists to avoid ad-hoc live VM checks from interactive VS Code/WSL
shells. It forces serialized setup/teardown, prefers TCG in WSL/VS Code unless
explicitly overridden, and reports a compact requested-vs-observed summary.
"""

from __future__ import annotations

import json
import os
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

LOCK_PATH = EXECUTION_ROOT / "data" / "evidence" / "vm-live-validation.lock"
PROFILES = ("vm_vulnerable", "vm_defended")


@contextmanager
def _advisory_lock(path: Path):
    import fcntl

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fp:
        fcntl.flock(fp.fileno(), fcntl.LOCK_EX)
        fp.write(str(os.getpid()))
        fp.flush()
        try:
            yield
        finally:
            fcntl.flock(fp.fileno(), fcntl.LOCK_UN)
    path.unlink(missing_ok=True)


def _in_vscode_wsl() -> bool:
    return bool(os.environ.get("WSL_INTEROP")) and (
        os.environ.get("TERM_PROGRAM") == "vscode" or bool(os.environ.get("VSCODE_IPC_HOOK_CLI"))
    )


def _normalize_summary(payload: dict) -> dict:
    env = payload.get("environment", payload)
    facts = {
        item["key"]: item["value"]
        for item in env.get("facts", [])
        if isinstance(item, dict) and "key" in item
    }
    return {
        "profile": env.get("profile"),
        "requested": env.get("binary_protections", {}).get("requested", {}),
        "observed": env.get("binary_protections", {}).get("observed", {}),
        "facts_subset": {
            key: facts.get(key)
            for key in (
                "aslr",
                "nx",
                "stack_canary",
                "pie",
                "relro",
                "bof_service_port",
                "bof_service_ready",
                "cgi_enabled",
            )
        },
    }


def main() -> int:
    if _in_vscode_wsl():
        os.environ.setdefault("ATTACK_SIM_VM_ACCEL", "tcg")
        print(
            "[safe-mode] VS Code/WSL session detected. "
            "Using ATTACK_SIM_VM_ACCEL=tcg for live VM validation.",
            flush=True,
        )

    with _advisory_lock(LOCK_PATH):
        client = TestClient(app)
        client.delete("/api/environments/vm-default")

        summaries: list[dict] = []
        for profile in PROFILES:
            print(f"=== setup {profile} ===", flush=True)
            resp = client.post("/api/environments/setup", json={"profile": profile})
            print(f"status={resp.status_code}", flush=True)
            if resp.status_code != 200:
                print(resp.text, flush=True)
                return 1

            payload = resp.json()
            summary = _normalize_summary(payload)
            summaries.append(summary)
            print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)

            if summary["requested"] != summary["observed"]:
                print("requested/observed mismatch", flush=True)
                return 1
            if summary["facts_subset"].get("bof_service_ready") is not True:
                print("bof_service_ready was not true", flush=True)
                return 1

            teardown = client.delete("/api/environments/vm-default")
            print(f"teardown={teardown.status_code}", flush=True)
            if teardown.status_code != 200:
                print(teardown.text, flush=True)
                return 1

        invalid = client.post(
            "/api/environments/setup",
            json={"profile": "vm_vulnerable", "web_surface": {"cgi_enabled": True}},
        )
        print(f"invalid_override_status={invalid.status_code}", flush=True)
        if invalid.status_code != 422:
            print(invalid.text, flush=True)
            return 1

        print("=== vm live validation summary ===", flush=True)
        print(json.dumps(summaries, indent=2, ensure_ascii=False), flush=True)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

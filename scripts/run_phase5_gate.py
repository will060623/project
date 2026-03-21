#!/usr/bin/env python3
"""Phase 5 closure gate: Core -> Execution -> Dashboard + Demo runners."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib import error, request

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.e2e_test import (  # noqa: E402
    DEFAULT_DASHBOARD_BASE,
    E2EError,
    assert_dashboard_page,
    build_smoke_request,
    discover_dashboard_base,
    discover_execution_base,
    fetch_json,
    fetch_text,
)

ARTIFACT_ROOT = REPO_ROOT / "data" / "evidence" / "phase5"
SUCCESS_STATUSES = {"success", "completed"}
DEFAULT_APP_BASE_CANDIDATES = (
    "http://127.0.0.1:8000",
    "http://127.0.0.1:5001",
)


def _artifact_dir() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = ARTIFACT_ROOT / stamp
    target.mkdir(parents=True, exist_ok=True)
    return target


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8"
    )


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _open_json(
    url: str, *, method: str = "GET", payload: dict | None = None, timeout: float = 10.0
) -> dict:
    data = None
    headers = {"User-Agent": "attack-simulator-phase5-gate/1.0", "Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = request.Request(url, data=data, method=method, headers=headers)
    try:
        with request.urlopen(req, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8", errors="replace"))
    except error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        raise E2EError(f"HTTP {exc.code} from {url}: {raw}") from exc


def discover_app_base(explicit: str | None, *, timeout: float) -> str:
    candidates: list[str] = []
    if explicit:
        candidates.append(explicit)
    for candidate in DEFAULT_APP_BASE_CANDIDATES:
        if candidate not in candidates:
            candidates.append(candidate)

    errors: list[str] = []
    for base in candidates:
        normalized = base.rstrip("/")
        try:
            payload = fetch_json(f"{normalized}/health", timeout=timeout)
        except E2EError as exc:
            errors.append(f"{normalized}: {exc}")
            continue

        service = str(payload.get("service") or "").strip().lower()
        status = str(payload.get("status") or "").strip().lower()
        if status == "ok" and service == "app-fastapi":
            return normalized
        errors.append(f"{normalized}: unexpected health payload {payload}")

    joined = " | ".join(errors) or "no candidates tried"
    raise E2EError(f"App base detection failed: {joined}")


def _run_command(
    label: str,
    cmd: list[str],
    *,
    cwd: Path,
    artifact_dir: Path,
    env: dict[str, str] | None = None,
    timeout: int = 3600,
) -> None:
    print(f"=== {label} ===", flush=True)
    result = subprocess.run(
        cmd,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    _write_text(artifact_dir / f"{label}.stdout.log", result.stdout)
    _write_text(artifact_dir / f"{label}.stderr.log", result.stderr)
    if result.stdout:
        print(result.stdout, end="", flush=True)
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr, flush=True)
    if result.returncode != 0:
        raise E2EError(f"{label} failed with exit code {result.returncode}")


def _wait_for_core_result(core_base: str, run_id: str, *, timeout_seconds: float) -> dict:
    deadline = time.time() + timeout_seconds
    last_payload: dict | None = None
    while time.time() < deadline:
        payload = fetch_json(f"{core_base}/api/executions/{run_id}/result", timeout=10.0)
        last_payload = payload
        status = str(payload.get("status") or "").strip().lower()
        if status in SUCCESS_STATUSES:
            return payload
        if status in {"failed", "blocked", "timeout", "cancelled"}:
            raise E2EError(f"Core execution ended in failure status: {payload}")
        time.sleep(1.0)
    raise E2EError(f"Timed out waiting for core result: {last_payload}")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Phase 5 gate runner")
    parser.add_argument("--execution-base-url", default=None)
    parser.add_argument("--dashboard-base-url", default=None)
    parser.add_argument("--app-base-url", default=None)
    parser.add_argument("--core-base-url", default="http://127.0.0.1:5000")
    parser.add_argument("--timeout-seconds", type=float, default=300.0)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv or sys.argv[1:])
    artifact_dir = _artifact_dir()

    execution_base = discover_execution_base(args.execution_base_url, timeout=5.0)
    dashboard_base = discover_dashboard_base(args.dashboard_base_url, timeout=5.0)
    app_base = discover_app_base(args.app_base_url, timeout=5.0)
    core_base = args.core_base_url.rstrip("/")

    print("=== Phase 5 Gate ===", flush=True)
    print(f"Artifacts: {artifact_dir}", flush=True)

    print("[1/6] Service health...", flush=True)
    exec_health = fetch_json(f"{execution_base}/health", timeout=5.0)
    app_health = fetch_json(f"{app_base}/health", timeout=5.0)
    core_health = fetch_json(f"{core_base}/health", timeout=5.0)
    dashboard_index = fetch_text(f"{dashboard_base}/", timeout=5.0)
    _write_json(artifact_dir / "execution_health.json", exec_health)
    _write_json(artifact_dir / "app_health.json", app_health)
    _write_json(artifact_dir / "core_health.json", core_health)
    _write_text(artifact_dir / "dashboard_index.html", dashboard_index)
    print("Health OK", flush=True)

    print("[2/6] Execution -> Dashboard smoke...", flush=True)
    _run_command(
        "e2e_smoke",
        [
            sys.executable,
            "scripts/e2e_test.py",
            "--execution-base-url",
            execution_base,
            "--dashboard-base-url",
            dashboard_base,
            "--artifact-root",
            str(artifact_dir / "e2e"),
        ],
        cwd=REPO_ROOT,
        artifact_dir=artifact_dir,
        timeout=900,
    )

    print("[3/6] Core -> App -> Execution -> Dashboard smoke...", flush=True)
    smoke = build_smoke_request()
    core_payload = {
        "playbook": smoke["playbook"],
        "options": smoke["options"],
        "variables": smoke["variables"],
        "start_execution": True,
    }
    core_response = _open_json(
        f"{core_base}/api/execute",
        method="POST",
        payload=core_payload,
        timeout=30.0,
    )
    _write_json(artifact_dir / "core_execute_request.json", core_payload)
    _write_json(artifact_dir / "core_execute_response.json", core_response)
    run_id = str(core_response.get("run_id") or "").strip()
    if not run_id:
        raise E2EError(f"Missing run_id from core execute response: {core_response}")
    if core_response.get("stream_started") is not True:
        raise E2EError(f"Core execution did not start stream: {core_response}")
    core_result = _wait_for_core_result(core_base, run_id, timeout_seconds=args.timeout_seconds)
    _write_json(artifact_dir / "core_result.json", core_result)
    detail_html = assert_dashboard_page(
        f"{dashboard_base}/executions/{run_id}",
        required_tokens=["실행 상세", run_id, "T1049", "T1033", "T1083"],
    )
    heatmap_html = assert_dashboard_page(
        f"{dashboard_base}/heatmap",
        required_tokens=["ATT&CK 히트맵", "T1049", "T1033", "T1083"],
    )
    _write_text(artifact_dir / "core_dashboard_detail.html", detail_html)
    _write_text(artifact_dir / "core_dashboard_heatmap.html", heatmap_html)
    print(f"core_run_id={run_id}", flush=True)
    print("Core pipeline OK", flush=True)

    print("[4/6] Juice Shop live...", flush=True)
    _run_command(
        "juice_shop_live",
        ["make", "juice-shop-live-safe"],
        cwd=REPO_ROOT,
        artifact_dir=artifact_dir,
        timeout=1800,
    )

    print("[5/6] VM live...", flush=True)
    _run_command(
        "vm_live",
        ["make", "vm-live-safe"],
        cwd=REPO_ROOT,
        artifact_dir=artifact_dir,
        timeout=2400,
    )

    print("[6/6] Ransomware live...", flush=True)
    _run_command(
        "ransomware_live",
        [
            "make",
            "ransomware-live-safe",
            f"DASHBOARD_BASE={dashboard_base or DEFAULT_DASHBOARD_BASE}",
        ],
        cwd=REPO_ROOT,
        artifact_dir=artifact_dir,
        timeout=1800,
    )

    summary = {
        "execution_base": execution_base,
        "dashboard_base": dashboard_base,
        "app_base": app_base,
        "core_base": core_base,
        "core_run_id": run_id,
        "artifacts": str(artifact_dir),
        "status": "ok",
    }
    _write_json(artifact_dir / "summary.json", summary)
    print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)
    print("=== Phase 5 Gate Complete ===", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

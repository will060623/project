#!/usr/bin/env python3
"""Deterministic Execution -> Dashboard E2E smoke test.

This runner validates the current minimum end-to-end contract without relying on
LLM generation:

1. Execution Service health
2. Dashboard availability (standalone `/` or gateway `/ops`)
3. Async execution start
4. Dashboard SSE proxy stream
5. Final result + persisted log file
6. Dashboard executions/detail/heatmap pages
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib import error, request

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ARTIFACT_ROOT = REPO_ROOT / "data" / "evidence" / "e2e"
DEFAULT_LOG_DIR = REPO_ROOT / "execution-service" / "data" / "logs"
DEFAULT_EXECUTION_BASE_CANDIDATES = (
    "http://127.0.0.1:5002",
    "http://127.0.0.1:5001",
)
DEFAULT_DASHBOARD_BASE = "http://127.0.0.1:8080"
SUCCESS_STATUSES = {"success", "completed"}
FAIL_STATUSES = {"failed", "blocked", "timeout", "cancelled"}
JSON_CONTENT_TYPES = ("application/json", "+json")
USER_AGENT = "attack-simulator-e2e/1.0"
EXPECTED_SMOKE_STEP_COUNT = 3


class E2EError(RuntimeError):
    """Raised when the smoke test detects a contract violation."""


@dataclass(frozen=True)
class ExecutionTargets:
    execution_base: str
    dashboard_base: str


@dataclass(frozen=True)
class SseEvent:
    event: str
    data: str


def _normalize_base(url: str) -> str:
    return url.rstrip("/")


def _preview(text: str, *, limit: int = 200) -> str:
    compact = " ".join(text.split())
    return compact[:limit]


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )


def _open(
    url: str,
    *,
    method: str = "GET",
    payload: Any | None = None,
    timeout: float = 10.0,
    headers: dict[str, str] | None = None,
):
    body: bytes | None = None
    final_headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, text/html;q=0.9, text/event-stream;q=0.8",
    }
    if headers:
        final_headers.update(headers)
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        final_headers.setdefault("Content-Type", "application/json")
    req = request.Request(url, data=body, method=method, headers=final_headers)
    return request.urlopen(req, timeout=timeout)


def fetch_json(
    url: str, *, method: str = "GET", payload: Any | None = None, timeout: float = 10.0
) -> dict[str, Any]:
    try:
        with _open(url, method=method, payload=payload, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
            content_type = response.headers.get("content-type", "")
            if not any(marker in content_type.lower() for marker in JSON_CONTENT_TYPES):
                raise E2EError(
                    f"JSON expected but got {content_type or 'unknown'} from {url}: {_preview(raw)}"
                )
            try:
                data = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise E2EError(f"Invalid JSON from {url}: {_preview(raw)}") from exc
            if not isinstance(data, dict):
                raise E2EError(f"Unexpected JSON shape from {url}: {type(data).__name__}")
            return data
    except error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        raise E2EError(f"HTTP {exc.code} from {url}: {_preview(raw)}") from exc
    except error.URLError as exc:
        raise E2EError(f"Connection failed for {url}: {exc.reason}") from exc
    except TimeoutError as exc:
        raise E2EError(f"Timeout while calling {url}") from exc


def fetch_text(url: str, *, timeout: float = 10.0) -> str:
    try:
        with _open(url, timeout=timeout) as response:
            return response.read().decode("utf-8", errors="replace")
    except error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        raise E2EError(f"HTTP {exc.code} from {url}: {_preview(raw)}") from exc
    except error.URLError as exc:
        raise E2EError(f"Connection failed for {url}: {exc.reason}") from exc
    except TimeoutError as exc:
        raise E2EError(f"Timeout while calling {url}") from exc


def discover_execution_base(explicit: str | None, *, timeout: float) -> str:
    candidates: list[str] = []
    if explicit:
        candidates.append(explicit)
    for candidate in DEFAULT_EXECUTION_BASE_CANDIDATES:
        if candidate not in candidates:
            candidates.append(candidate)

    errors: list[str] = []
    for base in candidates:
        normalized = _normalize_base(base)
        try:
            payload = fetch_json(f"{normalized}/health", timeout=timeout)
        except E2EError as exc:
            errors.append(f"{normalized}: {exc}")
            continue

        service = str(payload.get("service") or "").strip().lower()
        status = str(payload.get("status") or "").strip().lower()
        if status == "ok" and service in {"execution-service", ""}:
            return normalized
        errors.append(f"{normalized}: unexpected health payload {payload}")

    joined = " | ".join(errors) or "no candidates tried"
    raise E2EError(f"Execution Service base detection failed: {joined}")


def discover_dashboard_base(explicit: str | None, *, timeout: float) -> str:
    base = _normalize_base(explicit or DEFAULT_DASHBOARD_BASE)
    candidates: list[str] = []
    if base.endswith("/ops"):
        candidates.append(base)
        parent = base[: -len("/ops")] or "http://127.0.0.1:8080"
        candidates.append(_normalize_base(parent))
    else:
        candidates.append(f"{base}/ops")
        candidates.append(base)
    errors: list[str] = []
    for candidate in candidates:
        try:
            html = fetch_text(f"{candidate}/executions", timeout=timeout)
        except E2EError as exc:
            errors.append(f"{candidate}: {exc}")
            continue
        if "exec_id" in html and "실행 이력" in html:
            return candidate
        errors.append(f"{candidate}: executions page did not look like dashboard HTML")

    joined = " | ".join(errors) or "no candidates tried"
    raise E2EError(f"Dashboard base detection failed: {joined}")


def build_smoke_request() -> dict[str, Any]:
    return {
        "playbook": {
            "scenario": "E2E Smoke - Lab Recon",
            "tests": [
                {
                    "technique": "T1049",
                    "executor": "bash",
                    "command": "curl -fsS 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=ss+-ltn'",
                    "target": "attacker",
                    "execution_mode": "docker",
                    "expected_output": "LISTEN",
                },
                {
                    "technique": "T1033",
                    "executor": "bash",
                    "command": "curl -fsS 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=whoami'",
                    "target": "attacker",
                    "execution_mode": "docker",
                    "expected_output": "(root|www-data|victim)",
                },
                {
                    "technique": "T1083",
                    "executor": "bash",
                    "command": (
                        "sshpass -p '{{VICTIM_PASSWORD}}' ssh "
                        "-o StrictHostKeyChecking=no {{VICTIM_USER}}@{{VICTIM_IP}} "
                        "'ls /home/victim/confidential'"
                    ),
                    "target": "attacker",
                    "execution_mode": "docker",
                    "expected_output": "secrets\\.txt",
                },
            ],
        },
        "options": {
            "timeout": 180,
            "cleanup": False,
        },
        "variables": {
            "VICTIM_IP": "10.10.0.3",
            "VICTIM_USER": "victim",
            "VICTIM_PASSWORD": "password123",  # pragma: allowlist secret
        },
    }


def start_execution(
    execution_base: str, payload: dict[str, Any], *, timeout: float
) -> dict[str, Any]:
    response = fetch_json(
        f"{execution_base}/api/execute/async",
        method="POST",
        payload=payload,
        timeout=timeout,
    )
    exec_id = str(response.get("exec_id") or "").strip()
    if not exec_id:
        raise E2EError(f"Missing exec_id in async response: {response}")
    return response


def iter_sse_messages(lines: Iterable[str]) -> list[SseEvent]:
    events: list[SseEvent] = []
    current_event = "message"
    current_data: list[str] = []

    for raw_line in lines:
        line = raw_line.rstrip("\r\n")
        if not line:
            if current_data or current_event != "message":
                events.append(SseEvent(event=current_event, data="\n".join(current_data)))
            current_event = "message"
            current_data = []
            continue
        if line.startswith(":"):
            continue
        if line.startswith("event:"):
            current_event = line.split(":", 1)[1].strip() or "message"
            continue
        if line.startswith("data:"):
            current_data.append(line.split(":", 1)[1].lstrip())
    if current_data or current_event != "message":
        events.append(SseEvent(event=current_event, data="\n".join(current_data)))
    return events


def collect_stream_events(
    events_url: str,
    *,
    timeout_seconds: float,
    connect_timeout: float = 10.0,
) -> list[SseEvent]:
    start = time.monotonic()
    raw_lines: list[str] = []
    try:
        with _open(
            events_url,
            timeout=connect_timeout,
            headers={"Accept": "text/event-stream"},
        ) as response:
            while True:
                if time.monotonic() - start > timeout_seconds:
                    raise E2EError(f"SSE stream timeout after {timeout_seconds:.1f}s")

                line = response.readline()
                if not line:
                    break
                decoded = line.decode("utf-8", errors="replace")
                raw_lines.append(decoded)
                if not decoded.strip():
                    parsed = iter_sse_messages(raw_lines)
                    if any(event.event == "done" for event in parsed):
                        return parsed
    except error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        raise E2EError(f"SSE HTTP {exc.code} from {events_url}: {_preview(raw)}") from exc
    except error.URLError as exc:
        raise E2EError(f"SSE connection failed for {events_url}: {exc.reason}") from exc
    except TimeoutError as exc:
        raise E2EError(f"SSE socket timeout for {events_url}") from exc

    events = iter_sse_messages(raw_lines)
    if not any(event.event == "done" for event in events):
        raise E2EError(f"SSE stream ended before done event: {[event.event for event in events]}")
    return events


def wait_for_final_result(
    execution_base: str,
    exec_id: str,
    *,
    timeout_seconds: float,
    poll_interval: float = 1.0,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_seconds
    last: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        last = fetch_json(f"{execution_base}/api/status/{exec_id}", timeout=10.0)
        status = str(last.get("status") or "").strip().lower()
        if status and status not in {"running", "pending", "queued"}:
            return last
        time.sleep(poll_interval)
    raise E2EError(f"Execution {exec_id} did not finish in time: {last}")


def assert_stream_contract(events: list[SseEvent]) -> None:
    event_names = [event.event for event in events]
    error_events = [event for event in events if event.event in {"error", "timeout"}]
    if error_events:
        raise E2EError(f"SSE returned error events: {error_events}")
    if not any(name == "status" for name in event_names):
        raise E2EError(f"SSE missing status event: {event_names}")
    if not any(name == "step" for name in event_names):
        raise E2EError(f"SSE missing step event: {event_names}")
    step_events = [event for event in events if event.event == "step"]
    if len(step_events) != EXPECTED_SMOKE_STEP_COUNT:
        raise E2EError(
            f"SSE expected {EXPECTED_SMOKE_STEP_COUNT} step events, got {len(step_events)}"
        )
    if not any(name == "done" for name in event_names):
        raise E2EError(f"SSE missing done event: {event_names}")
    done_values = {
        str(event.data or "").strip().lower() for event in events if event.event == "done"
    }
    if not done_values.intersection(SUCCESS_STATUSES):
        raise E2EError(f"SSE done event was not successful: {sorted(done_values)}")


def assert_execution_result(result: dict[str, Any]) -> None:
    status = str(result.get("status") or "").strip().lower()
    if status not in SUCCESS_STATUSES:
        raise E2EError(f"Execution finished with non-success status: {result}")

    steps = result.get("steps")
    if not isinstance(steps, list) or not steps:
        raise E2EError(f"Execution result has no steps: {result}")
    if len(steps) != EXPECTED_SMOKE_STEP_COUNT:
        raise E2EError(
            f"Execution result expected {EXPECTED_SMOKE_STEP_COUNT} steps, got {len(steps)}"
        )

    step_statuses = [str(step.get("status") or "").strip().lower() for step in steps]
    if any(status == "dry_run" for status in step_statuses):
        raise E2EError(f"Dry-run step detected in E2E result: {step_statuses}")
    failed_steps = [status for status in step_statuses if status not in SUCCESS_STATUSES]
    if failed_steps:
        raise E2EError(f"E2E smoke requires all steps to succeed: {step_statuses}")


def assert_file_result(log_dir: Path, exec_id: str, expected_status: str) -> dict[str, Any]:
    log_path = log_dir / f"{exec_id}.json"
    if not log_path.exists():
        raise E2EError(f"Persisted result file missing: {log_path}")
    try:
        payload = json.loads(log_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise E2EError(f"Persisted result file is invalid JSON: {log_path}") from exc

    file_status = str(payload.get("status") or "").strip().lower()
    if file_status != expected_status:
        raise E2EError(
            f"Persisted result status mismatch: expected {expected_status}, got {file_status}"
        )
    return payload


def assert_dashboard_page(url: str, *, required_tokens: list[str]) -> str:
    html = fetch_text(url, timeout=10.0)
    missing = [token for token in required_tokens if token not in html]
    if missing:
        raise E2EError(f"Dashboard page {url} missing tokens {missing}")
    return html


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Execution -> Dashboard E2E smoke test")
    parser.add_argument(
        "--execution-base-url",
        default=None,
        help="Execution Service base URL. Defaults to auto-detect (5002, then 5001).",
    )
    parser.add_argument(
        "--dashboard-base-url",
        default=None,
        help="Dashboard or public gateway base URL. Defaults to http://127.0.0.1:8080.",
    )
    parser.add_argument(
        "--timeout-seconds",
        type=float,
        default=180.0,
        help="Overall async execution/SSE timeout.",
    )
    parser.add_argument(
        "--artifact-root",
        default=str(DEFAULT_ARTIFACT_ROOT),
        help="Directory where E2E artifacts will be stored.",
    )
    parser.add_argument(
        "--log-dir",
        default=str(DEFAULT_LOG_DIR),
        help="Execution Service persisted log directory.",
    )
    return parser.parse_args(argv)


def _artifact_dir(root: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = root / stamp
    target.mkdir(parents=True, exist_ok=True)
    return target


def run(argv: list[str]) -> int:
    args = parse_args(argv)
    artifact_dir = _artifact_dir(Path(args.artifact_root))

    execution_base = discover_execution_base(args.execution_base_url, timeout=5.0)
    dashboard_base = discover_dashboard_base(args.dashboard_base_url, timeout=5.0)
    targets = ExecutionTargets(execution_base=execution_base, dashboard_base=dashboard_base)

    print("=== E2E 통합 테스트 ===")
    print(f"Execution base: {targets.execution_base}")
    print(f"Dashboard base: {targets.dashboard_base}")

    print("[1/6] 서비스 헬스 체크...")
    exec_health = fetch_json(f"{targets.execution_base}/health", timeout=5.0)
    dashboard_index = assert_dashboard_page(
        f"{targets.dashboard_base}/",
        required_tokens=["Attack Simulator"],
    )
    _write_json(artifact_dir / "execution_health.json", exec_health)
    _write_text(artifact_dir / "dashboard_index.html", dashboard_index)
    print("Execution Service OK")
    print("Dashboard OK")

    print("[2/6] 비동기 실행 시작...")
    smoke_request = build_smoke_request()
    accepted = start_execution(targets.execution_base, smoke_request, timeout=10.0)
    exec_id = str(accepted["exec_id"])
    _write_json(artifact_dir / "execute_async_request.json", smoke_request)
    _write_json(artifact_dir / "execute_async_response.json", accepted)
    print(f"exec_id: {exec_id}")

    print("[3/6] SSE 스트림 검증...")
    events = collect_stream_events(
        f"{targets.dashboard_base}/events/{exec_id}",
        timeout_seconds=args.timeout_seconds,
    )
    assert_stream_contract(events)
    _write_text(
        artifact_dir / "sse_events.log",
        "\n".join(f"{event.event}: {event.data}" for event in events),
    )
    print(f"SSE OK ({len(events)} events)")

    print("[4/6] 최종 결과 및 로그 파일 검증...")
    result = wait_for_final_result(
        targets.execution_base,
        exec_id,
        timeout_seconds=args.timeout_seconds,
    )
    assert_execution_result(result)
    file_result = assert_file_result(
        Path(args.log_dir),
        exec_id,
        str(result.get("status") or "").strip().lower(),
    )
    _write_json(artifact_dir / "result.json", result)
    _write_json(artifact_dir / "result_file.json", file_result)
    print("Result OK")
    print("Persisted file OK")

    print("[5/6] Dashboard 이력/상세 확인...")
    executions_html = assert_dashboard_page(
        f"{targets.dashboard_base}/executions",
        required_tokens=["실행 이력", exec_id],
    )
    detail_html = assert_dashboard_page(
        f"{targets.dashboard_base}/executions/{exec_id}",
        required_tokens=["실행 상세", exec_id, "Step Results"],
    )
    _write_text(artifact_dir / "dashboard_executions.html", executions_html)
    _write_text(artifact_dir / "dashboard_detail.html", detail_html)
    print("Dashboard executions/detail OK")

    print("[6/6] Dashboard 히트맵 확인...")
    heatmap_html = assert_dashboard_page(
        f"{targets.dashboard_base}/heatmap",
        required_tokens=["ATT&CK 히트맵", "T1049", "T1033", "T1083"],
    )
    _write_text(artifact_dir / "dashboard_heatmap.html", heatmap_html)
    print("Dashboard heatmap OK")

    print(f"Artifacts: {artifact_dir}")
    print("=== E2E 테스트 완료 ===")
    return 0


def main() -> int:
    try:
        return run(sys.argv[1:])
    except KeyboardInterrupt:
        print("Interrupted", file=sys.stderr)
        return 130
    except E2EError as exc:
        print(f"E2E FAILED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Dashboard Flask entrypoint."""

from __future__ import annotations

import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any, cast

from flask import (
    Flask,
    Response,
    flash,
    redirect,
    render_template,
    request,
    stream_with_context,
    url_for,
)
from werkzeug.middleware.proxy_fix import ProxyFix

_DASHBOARD_ROOT = Path(__file__).resolve().parent
if str(_DASHBOARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD_ROOT))

from api_client import ApiClientError, ExecutionApiClient  # noqa: E402
from heatmap_data import TACTIC_ORDER, TECHNIQUE_TACTIC_MAP  # noqa: E402

PAGE_SIZE = 20
HEATMAP_MAX_EXECUTIONS = 1000
HEATMAP_PAGE_SIZE = 200
CANCELLABLE_STATUSES = {"queued", "running"}
_SUCCESS_STATUSES = {"success", "completed"}
_STATUS_PRIORITY = {
    "unknown": 0,
    "success": 1,
    "pending": 2,
    "queued": 2,
    "running": 2,
    "failed": 3,
    "blocked": 3,
    "timeout": 3,
    "cancelled": 3,
}

app = Flask(
    __name__,
    template_folder=str(_DASHBOARD_ROOT / "templates"),
    static_folder=str(_DASHBOARD_ROOT / "static"),
)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)
app.secret_key = os.getenv("DASHBOARD_SECRET_KEY", "attack-simulator-dashboard")
app.config["EXECUTION_API_BASE"] = os.getenv("EXECUTION_API_BASE", "http://localhost:5001")


def _api_client() -> ExecutionApiClient:
    return ExecutionApiClient(base_url=app.config["EXECUTION_API_BASE"])


def _safe_int(raw: str | None, default: int) -> int:
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _normalize_status(raw: Any) -> str:
    status = str(raw or "").strip().lower()
    if not status:
        return "unknown"
    if status in _SUCCESS_STATUSES:
        return "success"
    return status


def _merge_status(existing: str | None, incoming: str) -> str:
    normalized_incoming = _normalize_status(incoming)
    if existing is None:
        return normalized_incoming

    normalized_existing = _normalize_status(existing)
    incoming_priority = _STATUS_PRIORITY.get(normalized_incoming, 0)
    existing_priority = _STATUS_PRIORITY.get(normalized_existing, 0)
    if incoming_priority > existing_priority:
        return normalized_incoming
    return normalized_existing


def _list_recent_executions(api: ExecutionApiClient, *, max_items: int) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    offset = 0

    while len(items) < max_items:
        limit = min(HEATMAP_PAGE_SIZE, max_items - len(items))
        page = api.list_executions(offset=offset, limit=limit)
        page_items = page.get("items", [])
        if not page_items:
            break

        items.extend(page_items)
        if not page.get("has_more"):
            break
        offset += len(page_items)

    return items[:max_items]


@app.get("/")
def index() -> str:
    health: dict[str, Any] | None = None
    recent: dict[str, Any] = {"items": [], "total": 0}
    error: str | None = None
    api = _api_client()
    try:
        health = api.health()
        recent = api.list_executions(limit=5, offset=0)
    except ApiClientError as exc:
        error = str(exc)

    return cast(
        str,
        render_template(
            "index.html",
            health=health,
            recent=recent,
            error=error,
            api_base=app.config["EXECUTION_API_BASE"],
        ),
    )


@app.get("/executions")
def executions() -> str:
    status = (request.args.get("status") or "").strip()
    offset = max(_safe_int(request.args.get("offset"), 0), 0)

    api = _api_client()
    try:
        data = api.list_executions(status=status or None, offset=offset, limit=PAGE_SIZE)
    except ApiClientError as exc:
        flash(f"실행 이력 조회 실패: {exc}", "error")
        data = {"items": [], "total": 0, "offset": offset, "limit": PAGE_SIZE, "has_more": False}

    prev_offset = max(offset - PAGE_SIZE, 0)
    next_offset = offset + PAGE_SIZE
    return cast(
        str,
        render_template(
            "executions.html",
            data=data,
            status=status,
            prev_offset=prev_offset,
            next_offset=next_offset,
            cancellable_statuses=CANCELLABLE_STATUSES,
        ),
    )


@app.get("/executions/<exec_id>")
def execution_detail(exec_id: str) -> str:
    api = _api_client()
    execution: dict[str, Any] | None = None
    error: str | None = None
    can_cancel = False
    try:
        execution = api.get_execution(exec_id)
        if execution is not None:
            can_cancel = _normalize_status(execution.get("status")) in CANCELLABLE_STATUSES
    except ApiClientError as exc:
        error = str(exc)

    return cast(
        str,
        render_template(
            "execution_detail.html",
            execution=execution,
            exec_id=exec_id,
            error=error,
            can_cancel=can_cancel,
        ),
    )


@app.get("/playbooks")
def playbooks() -> str:
    api = _api_client()
    data: dict[str, Any] = {"playbooks": [], "total": 0}
    error: str | None = None
    try:
        data = api.list_playbooks()
    except ApiClientError as exc:
        error = str(exc)
    return cast(str, render_template("playbooks.html", data=data, error=error))


@app.post("/playbooks/execute")
def playbooks_execute() -> Response:
    filename = (request.form.get("filename") or "").strip()
    timeout = max(_safe_int(request.form.get("timeout"), 300), 1)
    cleanup = (request.form.get("cleanup") or "true").lower() == "true"

    if not filename:
        flash("실행할 Playbook 파일을 선택하세요.", "error")
        return redirect(url_for("playbooks"))

    api = _api_client()
    try:
        result = api.execute_playbook_async(filename, timeout=timeout, cleanup=cleanup)
        flash(f"실행 시작: {result.get('exec_id')}", "success")
        return redirect(url_for("execution_detail", exec_id=result["exec_id"]))
    except ApiClientError as exc:
        flash(f"Playbook 실행 실패: {exc}", "error")
        return redirect(url_for("playbooks"))


@app.post("/executions/<exec_id>/cancel")
def cancel_execution(exec_id: str) -> Response:
    """실행 취소 요청."""
    api = _api_client()
    try:
        api.cancel_execution(exec_id)
        flash("실행 취소 요청 완료", "success")
    except ApiClientError as exc:
        flash(f"취소 실패: {exc}", "error")
    return redirect(url_for("execution_detail", exec_id=exec_id))


@app.get("/heatmap")
def heatmap() -> str:
    """ATT&CK Technique 결과를 tactic 기준으로 집계한다."""
    api = _api_client()
    error: str | None = None
    rows: list[dict[str, Any]] = []
    tactic_totals: Counter[str] = Counter()
    status_totals: Counter[str] = Counter()

    try:
        executions = _list_recent_executions(api, max_items=HEATMAP_MAX_EXECUTIONS)
        techniques: dict[str, dict[str, Any]] = {}

        for item in executions:
            exec_id = str(item.get("exec_id") or "").strip()
            if not exec_id:
                continue

            try:
                logs = api.get_logs(exec_id)
            except ApiClientError:
                # 개별 실행 조회 실패는 전체 페이지 실패로 확장하지 않는다.
                continue

            for step in logs.get("steps", []):
                technique = str(step.get("technique") or "").strip().upper()
                if not technique:
                    continue

                technique_base = technique.split(".")[0]
                tactic = (
                    TECHNIQUE_TACTIC_MAP.get(technique)
                    or TECHNIQUE_TACTIC_MAP.get(technique_base)
                    or "Unknown"
                )
                status = _normalize_status(step.get("status"))

                if technique not in techniques:
                    techniques[technique] = {
                        "technique": technique,
                        "tactic": tactic,
                        "status": status,
                        "count": 1,
                    }
                    continue

                current = techniques[technique]
                current["status"] = _merge_status(str(current["status"]), status)
                current["count"] = int(current["count"]) + 1

        tactic_order_index = {name: index for index, name in enumerate(TACTIC_ORDER)}
        rows = sorted(
            techniques.values(),
            key=lambda row: (
                tactic_order_index.get(str(row["tactic"]), len(TACTIC_ORDER)),
                str(row["technique"]),
            ),
        )

        for row in rows:
            tactic_totals[str(row["tactic"])] += 1
            status_totals[str(row["status"])] += 1
    except ApiClientError as exc:
        error = str(exc)

    chart_labels = [name for name in TACTIC_ORDER if tactic_totals.get(name)]
    chart_labels.extend(sorted(name for name in tactic_totals if name not in TACTIC_ORDER))
    chart_values = [tactic_totals[name] for name in chart_labels]

    return cast(
        str,
        render_template(
            "heatmap.html",
            rows=rows,
            error=error,
            chart_labels=chart_labels,
            chart_values=chart_values,
            status_totals=dict(status_totals),
            heatmap_limit=HEATMAP_MAX_EXECUTIONS,
        ),
    )


@app.get("/events/<exec_id>")
def events_proxy(exec_id: str) -> Response:
    """Execution Service SSE를 Dashboard로 프록시한다."""
    api = _api_client()
    try:
        upstream = api.stream_logs(exec_id)
    except ApiClientError as exc:
        payload = f"event: error\ndata: {str(exc).replace(chr(10), ' ')}\n\n"
        return Response(payload, mimetype="text/event-stream")

    @stream_with_context
    def generate():
        with upstream:
            for line in upstream.iter_lines(decode_unicode=True):
                if line is None:
                    continue
                yield f"{line}\n"

    return Response(
        generate(),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.errorhandler(404)
def not_found(_: Exception) -> tuple[str, int]:
    return cast(str, render_template("404.html")), 404


@app.errorhandler(500)
def internal_server_error(_: Exception) -> tuple[str, int]:
    return cast(str, render_template("error.html", message="내부 서버 오류가 발생했습니다.")), 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080, debug=False)

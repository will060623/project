"""Dashboard Flask entrypoint."""

from __future__ import annotations

import os
from typing import Any

from flask import Flask, Response, flash, redirect, render_template, request, stream_with_context, url_for

from api_client import ApiClientError, ExecutionApiClient

PAGE_SIZE = 20

app = Flask(__name__)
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

    return render_template(
        "index.html",
        health=health,
        recent=recent,
        error=error,
        api_base=app.config["EXECUTION_API_BASE"],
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
    return render_template(
        "executions.html",
        data=data,
        status=status,
        prev_offset=prev_offset,
        next_offset=next_offset,
    )


@app.get("/executions/<exec_id>")
def execution_detail(exec_id: str) -> str:
    api = _api_client()
    execution: dict[str, Any] | None = None
    error: str | None = None
    try:
        execution = api.get_execution(exec_id)
    except ApiClientError as exc:
        error = str(exc)

    return render_template(
        "execution_detail.html",
        execution=execution,
        exec_id=exec_id,
        error=error,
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
    return render_template("playbooks.html", data=data, error=error)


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
        result = api.execute_playbook(filename, timeout=timeout, cleanup=cleanup)
        flash(f"실행 시작: {result.get('exec_id')}", "success")
        return redirect(url_for("execution_detail", exec_id=result["exec_id"]))
    except ApiClientError as exc:
        flash(f"Playbook 실행 실패: {exc}", "error")
        return redirect(url_for("playbooks"))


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


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080, debug=False)

"""Flask API for core-service to hand scenarios off to the simulator backend."""

from __future__ import annotations

import sys
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from flask import Flask, jsonify, request
from pydantic import BaseModel, Field, ValidationError, model_validator

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from shared.exceptions import (  # noqa: E402
    ConversionError,
    ExecutionServiceError,
    ExecutionServiceTimeout,
    ExecutionServiceUnavailable,
)
from shared.models import ExecutionOptions, Playbook  # noqa: E402

from .client import AppExecutionClient  # noqa: E402


class ScenarioStepInput(BaseModel):
    technique: str | None = Field(default=None, max_length=200)
    ttp: str | None = Field(default=None, max_length=200)
    name: str | None = Field(default=None, max_length=200)
    description: str = Field(default="", max_length=2000)
    parameters: dict[str, Any] = Field(default_factory=dict)
    command: str | None = Field(default=None, max_length=10000)
    cleanup_command: str | None = Field(default=None, max_length=10000)
    executor: str | None = Field(default=None, max_length=32)
    target: Literal["victim", "attacker"] | None = None
    expected_output: str | None = Field(default=None, max_length=500)
    execution_mode: str | None = Field(default=None, max_length=32)
    timeout: int | None = Field(default=None, ge=1, le=3600)
    safety: str | None = Field(default=None, max_length=32)
    on_fail: str | None = Field(default=None, max_length=32)
    depends_on: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _normalize_payload(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data

        merged = dict(data)
        if not merged.get("technique") and merged.get("ttp"):
            merged["technique"] = merged.get("ttp")
        return merged

    @model_validator(mode="after")
    def _normalize_values(self) -> ScenarioStepInput:
        self.depends_on = [str(dep).strip() for dep in self.depends_on if str(dep).strip()]
        mode = str(self.execution_mode or "").strip().lower()
        self.execution_mode = mode if mode in {"docker", "docker_only", "vm", "vm_only"} else None
        if not self.technique:
            raise ValueError("technique is required")
        return self


class CoreExecuteBody(BaseModel):
    scenario: dict[str, Any] | None = None
    playbook: dict[str, Any] | None = None
    scenario_name: str | None = Field(default=None, max_length=200)
    name: str | None = Field(default=None, max_length=200)
    description: str = Field(default="")
    objective: str | None = Field(default=None, max_length=500)
    steps: list[ScenarioStepInput] = Field(default_factory=list, max_length=100)
    options: ExecutionOptions = Field(default_factory=ExecutionOptions)
    variables: dict[str, str] = Field(default_factory=dict)
    start_execution: bool = True

    @model_validator(mode="before")
    @classmethod
    def _normalize_payload(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data

        merged = dict(data)
        nested = merged.get("scenario")
        if isinstance(nested, dict):
            for key in ("scenario_name", "name", "description", "objective", "steps"):
                merged.setdefault(key, nested.get(key))

        if not merged.get("scenario_name") and merged.get("name"):
            merged["scenario_name"] = merged.get("name")
        return merged

    @model_validator(mode="after")
    def _require_payload(self) -> CoreExecuteBody:
        if self.playbook is None and not self.steps:
            raise ValueError("playbook or steps is required")
        if not self.scenario_name and self.playbook is None:
            self.scenario_name = "core-imported-scenario"
        return self


def _normalize_execution_mode(raw_mode: str | None) -> str | None:
    mode = str(raw_mode or "").strip().lower()
    if mode in {"docker", "docker_only"}:
        return "docker"
    if mode in {"vm", "vm_only"}:
        return "vm"
    return None


def _serialize_step(step: ScenarioStepInput, index: int) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "name": step.name or f"Core Step {index}",
        "technique": str(step.technique),
        "description": step.description,
        "parameters": dict(step.parameters),
    }
    if step.command:
        payload["command"] = step.command
    if step.cleanup_command:
        payload["cleanup_command"] = step.cleanup_command
    if step.executor:
        payload["executor"] = step.executor
    if step.target:
        payload["target"] = step.target
    if step.expected_output:
        payload["expected_output"] = step.expected_output
    execution_mode = _normalize_execution_mode(step.execution_mode)
    if execution_mode:
        payload["execution_mode"] = execution_mode
    if step.timeout:
        payload["timeout"] = step.timeout
    if step.safety:
        payload["safety"] = step.safety
    if step.on_fail:
        payload["on_fail"] = step.on_fail
    if step.depends_on:
        payload["depends_on"] = step.depends_on
    return payload


def build_forward_payload(body: CoreExecuteBody) -> dict[str, Any]:
    if body.playbook is not None:
        playbook = Playbook.model_validate(body.playbook)
        return {
            "playbook": body.playbook,
            "scenario_name": playbook.scenario,
            "description": body.description,
            "options": body.options.model_dump(mode="json"),
            "variables": body.variables,
        }

    return {
        "scenario": {
            "scenario_name": body.scenario_name,
            "description": body.description,
            "objective": body.objective,
            "steps": [_serialize_step(step, idx) for idx, step in enumerate(body.steps, start=1)],
        },
        "options": body.options.model_dump(mode="json"),
        "variables": body.variables,
    }


def _json_error(message: str, status_code: int, *, details: Any | None = None):
    payload: dict[str, Any] = {"error": message}
    if details is not None:
        payload["details"] = details
    return jsonify(payload), status_code


def _external_base_url() -> str:
    forwarded_proto = (request.headers.get("X-Forwarded-Proto") or "").strip()
    forwarded_host = (request.headers.get("X-Forwarded-Host") or "").strip()

    if forwarded_proto and forwarded_host:
        base = f"{forwarded_proto}://{forwarded_host}"
    else:
        base = str(request.url_root).rstrip("/")

    raw_prefix = (request.headers.get("X-Forwarded-Prefix") or "").strip()
    if not raw_prefix:
        return base

    prefix = "/" + raw_prefix.strip("/")
    return f"{base}{prefix}" if prefix != "/" else base


def create_app(client_factory: Callable[[], AppExecutionClient] | None = None) -> Flask:
    app = Flask(__name__)

    def _client() -> AppExecutionClient:
        return client_factory() if client_factory is not None else AppExecutionClient()

    @app.errorhandler(ValidationError)
    def handle_validation_error(exc: ValidationError):
        details = []
        for err in exc.errors():
            field = ".".join(str(part) for part in err.get("loc", ()))
            details.append(
                {
                    "field": field,
                    "message": err.get("msg", "validation error"),
                    "type": err.get("type", "validation_error"),
                }
            )
        return _json_error("validation_error", 422, details=details)

    @app.errorhandler(ConversionError)
    def handle_conversion_error(exc: ConversionError):
        return _json_error("conversion_error", 400, details=str(exc))

    @app.errorhandler(ExecutionServiceUnavailable)
    def handle_service_unavailable(exc: ExecutionServiceUnavailable):
        return _json_error("execution_service_unavailable", 502, details=str(exc))

    @app.errorhandler(ExecutionServiceTimeout)
    def handle_service_timeout(exc: ExecutionServiceTimeout):
        return _json_error("execution_service_timeout", 504, details=str(exc))

    @app.errorhandler(ExecutionServiceError)
    def handle_service_error(exc: ExecutionServiceError):
        return _json_error("execution_service_error", 502, details=str(exc))

    @app.errorhandler(404)
    def handle_not_found(_):
        return _json_error("not_found", 404)

    @app.errorhandler(405)
    def handle_method_not_allowed(_):
        return _json_error("method_not_allowed", 405)

    @app.get("/")
    def root():
        base = _external_base_url()
        return jsonify(
            {
                "status": "ok",
                "service": "core-service",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "endpoints": {
                    "health": f"{base}/health",
                    "execute": f"{base}/api/execute",
                    "executions": f"{base}/api/executions",
                },
            }
        )

    @app.get("/health")
    def health():
        client = _client()
        return jsonify(
            {
                "status": "ok",
                "service": "core-service",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "execution_api_base": client.base_url,
                "public_base_url": _external_base_url(),
            }
        )

    @app.post("/api/scenarios/prepare")
    def prepare_scenario():
        payload = request.get_json(silent=True) or {}
        body = CoreExecuteBody.model_validate(payload)
        return jsonify({"payload": build_forward_payload(body)})

    @app.post("/api/execute")
    def execute():
        payload = request.get_json(silent=True) or {}
        body = CoreExecuteBody.model_validate(payload)
        forward_payload = build_forward_payload(body)
        client = _client()

        result = client.submit_core_payload(
            forward_payload,
            timeout=float(max(body.options.timeout, 30)),
        )
        run_id = str(result.get("run_id") or "")
        external_base = _external_base_url()
        response_payload = dict(result)
        response_payload["execution_status_url"] = (
            f"{external_base}/api/executions/{run_id}" if run_id else None
        )
        response_payload["execution_result_url"] = (
            f"{external_base}/api/executions/{run_id}/result" if run_id else None
        )

        if run_id and body.start_execution:
            client.start_stream_async(
                run_id,
                read_timeout=float(max(body.options.timeout + 30, 60)),
            )
            response_payload["stream_started"] = True
        else:
            response_payload["stream_started"] = False

        return jsonify(response_payload)

    @app.get("/api/executions")
    def list_executions():
        client = _client()
        status = request.args.get("status")
        offset = int(request.args.get("offset", 0))
        limit = int(request.args.get("limit", 20))
        return jsonify(client.list_executions(status=status, offset=offset, limit=limit))

    @app.get("/api/executions/<run_id>")
    def get_execution(run_id: str):
        client = _client()
        return jsonify(client.get_status(run_id))

    @app.get("/api/executions/<run_id>/result")
    def get_execution_result(run_id: str):
        client = _client()
        return jsonify(client.get_result(run_id))

    return app


app = create_app()

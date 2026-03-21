"""Execution backend that proxies playbooks to the execution-service API."""

from __future__ import annotations

import asyncio
import json
import threading
import time
from collections.abc import AsyncIterator, Generator
from dataclasses import dataclass
from typing import Any

import requests
from config import EXECUTION_SERVICE_URL

from .base import ExecutionBackend, ExecutionBackendError

_CONNECT_TIMEOUT_SEC = 5.0
_STREAM_READ_TIMEOUT_SEC = 600.0
_LIST_POLL_INTERVAL_SEC = 0.3
_LIST_POLL_LIMIT = 200


@dataclass(frozen=True)
class _StepMeta:
    step_ref: str
    technique_id: str
    command: str
    executor: str
    safety: str


@dataclass
class _SubmitState:
    response: dict[str, Any] | None = None
    error: Exception | None = None


class ExecutionServiceBackend(ExecutionBackend):
    """Bridge app playbook IR to execution-service Docker/VM execution."""

    name = "execution-service"

    def __init__(self, base_url: str = EXECUTION_SERVICE_URL):
        self.base_url = str(base_url or "").rstrip("/")
        if not self.base_url:
            raise ExecutionBackendError("execution-service URL is empty")

    async def stream_events(
        self,
        *,
        run_id: str,
        playbook_ir: dict[str, Any],
    ) -> AsyncIterator[dict[str, Any]]:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[object] = asyncio.Queue()
        sentinel = object()

        def _push(item: object) -> None:
            loop.call_soon_threadsafe(queue.put_nowait, item)

        def _worker() -> None:
            try:
                for event in self._run_streaming(run_id=run_id, playbook_ir=playbook_ir):
                    _push(event)
            except Exception as exc:  # pragma: no cover - defensive guard
                _push({"type": "error", "message": f"execution-service backend failed: {exc}"})
            finally:
                _push(sentinel)

        thread = threading.Thread(
            target=_worker,
            name=f"execution-service-backend-{run_id[:8]}",
            daemon=True,
        )
        thread.start()

        while True:
            item = await queue.get()
            if item is sentinel:
                break
            if isinstance(item, dict):
                yield item
            else:  # pragma: no cover - defensive guard
                yield {
                    "type": "error",
                    "message": "invalid event payload from execution-service backend",
                }

    def _run_streaming(
        self,
        *,
        run_id: str,
        playbook_ir: dict[str, Any],
    ) -> Generator[dict[str, Any], None, None]:
        payload, step_meta = self._build_execute_payload(playbook_ir, run_id=run_id)
        scenario_name = payload["playbook"]["scenario"]
        total_steps = len(step_meta)
        submit_timeout = float(max(int(payload["options"].get("timeout", 300) or 300), 30) + 30)
        environment_profile = self._extract_environment_profile(playbook_ir)
        target_id = self._extract_target_id(playbook_ir)
        web_surface = self._extract_web_surface(playbook_ir)
        binary_protections = self._extract_binary_protections(playbook_ir)

        yield {
            "type": "start",
            "message": f"실행 서비스 전달 시작: {scenario_name} ({total_steps}스텝)",
            "total_steps": total_steps,
        }
        self._prepare_environment(
            environment_profile,
            target_id=target_id,
            web_surface=web_surface,
            binary_protections=binary_protections,
        )

        start_state = self._start_remote_execution(
            payload=payload,
            scenario_name=scenario_name,
            run_id=run_id,
            submit_timeout=submit_timeout,
        )
        external_exec_id = start_state["exec_id"]

        emitted_step_count = 0
        if external_exec_id:
            for event in self._stream_remote_steps(
                external_exec_id=external_exec_id,
                step_meta=step_meta,
                read_timeout=submit_timeout,
            ):
                if event.get("type") == "step_result":
                    emitted_step_count += 1
                yield event

        final_response = self._await_final_response(
            start_state=start_state,
            external_exec_id=external_exec_id,
            submit_timeout=submit_timeout,
        )
        final_results = self._convert_final_results(final_response, step_meta=step_meta)
        for event in final_results["events"][emitted_step_count:]:
            yield event
        yield {
            "type": "done",
            "summary": final_results["summary"],
            "results": [e for e in final_results["events"] if e.get("type") == "step_result"],
        }

    def _start_remote_execution(
        self,
        *,
        payload: dict[str, Any],
        scenario_name: str,
        run_id: str,
        submit_timeout: float,
    ) -> dict[str, Any]:
        try:
            response = self._request_json(
                "POST",
                "/api/execute/async",
                json_body=payload,
                timeout=(_CONNECT_TIMEOUT_SEC, 30.0),
            )
            exec_id = str(response.get("exec_id") or "").strip()
            if not exec_id:
                raise ExecutionBackendError(
                    "execution-service async execute returned empty exec_id"
                )
            return {
                "mode": "async",
                "exec_id": exec_id,
                "response": response,
            }
        except ExecutionBackendError as exc:
            if not self._is_async_endpoint_missing(exc):
                raise

        # Backward-compatible fallback for older execution-service builds.
        state = _SubmitState()
        submit_thread = threading.Thread(
            target=self._submit_execute_worker,
            args=(payload, submit_timeout, state),
            name=f"execution-service-submit-{run_id[:8]}",
            daemon=True,
        )
        existing_ids = self._snapshot_execution_ids()
        submit_thread.start()
        exec_id = self._wait_for_execution_id(
            scenario_name=scenario_name,
            existing_ids=existing_ids,
            submit_thread=submit_thread,
            submit_timeout=submit_timeout,
            state=state,
        )
        return {
            "mode": "legacy",
            "exec_id": exec_id,
            "submit_thread": submit_thread,
            "state": state,
        }

    def _await_final_response(
        self,
        *,
        start_state: dict[str, Any],
        external_exec_id: str | None,
        submit_timeout: float,
    ) -> dict[str, Any]:
        mode = str(start_state.get("mode") or "")
        if mode == "async":
            if not external_exec_id:
                raise ExecutionBackendError("execution-service async execute missing exec_id")
            return self._request_json(
                "GET",
                f"/api/status/{external_exec_id}",
                timeout=(_CONNECT_TIMEOUT_SEC, max(submit_timeout, 30.0)),
            )

        submit_thread = start_state.get("submit_thread")
        state = start_state.get("state")
        if not isinstance(submit_thread, threading.Thread) or not isinstance(state, _SubmitState):
            raise ExecutionBackendError("execution-service legacy execution state is invalid")
        submit_thread.join(timeout=submit_timeout)
        if submit_thread.is_alive():
            raise ExecutionBackendError("execution-service execute request timed out")
        if state.error is not None:
            raise ExecutionBackendError(str(state.error))
        if not isinstance(state.response, dict):
            raise ExecutionBackendError("execution-service returned empty response")
        return state.response

    def _submit_execute_worker(
        self,
        payload: dict[str, Any],
        timeout: float,
        state: _SubmitState,
    ) -> None:
        try:
            state.response = self._request_json(
                "POST",
                "/api/execute",
                json_body=payload,
                timeout=(_CONNECT_TIMEOUT_SEC, timeout),
            )
        except Exception as exc:  # pragma: no cover - exercised through stream path
            state.error = exc

    def _build_execute_payload(
        self,
        playbook_ir: dict[str, Any],
        *,
        run_id: str,
    ) -> tuple[dict[str, Any], list[_StepMeta]]:
        raw_name = (
            playbook_ir.get("playbook_name")
            or playbook_ir.get("scenario_name")
            or playbook_ir.get("scenario")
            or "Generated Scenario"
        )
        suffix = f" [app-run:{run_id[:8]}]"
        scenario_name = f"{str(raw_name)[: max(1, 200 - len(suffix))]}{suffix}"

        raw_options = playbook_ir.get("options") or {}
        timeout = int(raw_options.get("timeout") or 300)
        cleanup = bool(raw_options.get("cleanup", True))
        variables = dict(playbook_ir.get("variables") or {})

        tests: list[dict[str, Any]] = []
        step_meta: list[_StepMeta] = []
        for idx, step in enumerate(playbook_ir.get("steps", []), start=1):
            control = step.get("control") or {}
            technique_id = str(step.get("technique_id") or step.get("technique") or "").strip()
            command = str(step.get("command") or "").strip()
            target = str(step.get("target_hint") or step.get("target") or "victim").strip().lower()
            if target not in {"attacker", "victim"}:
                target = "victim"

            executor = str(step.get("executor") or "bash").strip() or "bash"
            safety = str(control.get("safety") or "risky").strip().lower() or "risky"
            step_ref = str(step.get("step_id") or f"step-{idx:02d}")

            test_payload = {
                "technique": technique_id or f"STEP-{idx:02d}",
                "executor": executor,
                "command": command,
                "target": target,
            }
            execution_mode = str(step.get("execution_mode") or "").strip().lower()
            if execution_mode in {"docker", "vm", "auto"}:
                test_payload["execution_mode"] = execution_mode
            expected_output = step.get("expected_output")
            if expected_output:
                test_payload["expected_output"] = str(expected_output)

            tests.append(test_payload)
            step_meta.append(
                _StepMeta(
                    step_ref=step_ref,
                    technique_id=test_payload["technique"],
                    command=command,
                    executor=executor,
                    safety=safety,
                )
            )

        return (
            {
                "playbook": {
                    "scenario": scenario_name,
                    "tests": tests,
                    "variables": variables,
                },
                "options": {
                    "timeout": max(1, min(timeout, 3600)),
                    "cleanup": cleanup,
                },
                "variables": {},
            },
            step_meta,
        )

    def _snapshot_execution_ids(self) -> set[str]:
        try:
            items = self._list_execution_items()
        except Exception:
            return set()
        return {str(item.get("exec_id") or "") for item in items if item.get("exec_id")}

    def _wait_for_execution_id(
        self,
        *,
        scenario_name: str,
        existing_ids: set[str],
        submit_thread: threading.Thread,
        submit_timeout: float,
        state: _SubmitState,
    ) -> str | None:
        deadline = time.monotonic() + submit_timeout
        while time.monotonic() < deadline:
            if isinstance(state.response, dict):
                exec_id = str(state.response.get("exec_id") or "").strip()
                if exec_id:
                    return exec_id
            if state.error is not None:
                return None

            try:
                for item in self._list_execution_items():
                    candidate_id = str(item.get("exec_id") or "").strip()
                    candidate_name = str(item.get("scenario") or "").strip()
                    if (
                        candidate_id
                        and candidate_id not in existing_ids
                        and candidate_name == scenario_name
                    ):
                        return candidate_id
            except Exception:
                pass

            if not submit_thread.is_alive() and state.response is None:
                break
            time.sleep(_LIST_POLL_INTERVAL_SEC)
        return None

    def _list_execution_items(self) -> list[dict[str, Any]]:
        payload = self._request_json(
            "GET",
            f"/api/executions?offset=0&limit={_LIST_POLL_LIMIT}",
            timeout=(_CONNECT_TIMEOUT_SEC, _CONNECT_TIMEOUT_SEC),
        )
        items = payload.get("items", [])
        return items if isinstance(items, list) else []

    def _stream_remote_steps(
        self,
        *,
        external_exec_id: str,
        step_meta: list[_StepMeta],
        read_timeout: float,
    ) -> Generator[dict[str, Any], None, None]:
        url = f"{self.base_url}/api/logs/{external_exec_id}/stream"
        step_index = 0
        try:
            with requests.get(
                url,
                stream=True,
                timeout=(_CONNECT_TIMEOUT_SEC, max(read_timeout, _STREAM_READ_TIMEOUT_SEC)),
            ) as response:
                if response.status_code >= 400:
                    raise ExecutionBackendError(self._extract_error_message(response))

                event_name = "message"
                data_lines: list[str] = []
                for raw_line in response.iter_lines(decode_unicode=True):
                    if raw_line is None:
                        continue
                    line = raw_line.strip()
                    if not line:
                        if not data_lines:
                            event_name = "message"
                            continue
                        raw_data = "\n".join(data_lines)
                        if event_name == "step":
                            try:
                                payload = json.loads(raw_data)
                            except json.JSONDecodeError:
                                payload = {"status": "failure", "error": raw_data}
                            if step_index < len(step_meta):
                                meta = step_meta[step_index]
                            else:
                                meta = _StepMeta(
                                    step_ref=f"step-{step_index + 1:02d}",
                                    technique_id=str(payload.get("technique") or ""),
                                    command=str(payload.get("command") or ""),
                                    executor="bash",
                                    safety="risky",
                                )
                            yield {
                                "type": "step_start",
                                "step_ref": meta.step_ref,
                                "technique_id": meta.technique_id,
                                "command": meta.command,
                                "executor": meta.executor,
                                "safety": meta.safety,
                                "depends_on": [],
                            }
                            yield {
                                "type": "step_result",
                                "step_ref": meta.step_ref,
                                "technique_id": meta.technique_id,
                                "command": meta.command,
                                "executor": meta.executor,
                                "status": self._map_step_status(payload.get("status")),
                                "exit_code": None,
                                "stdout": str(payload.get("output") or ""),
                                "stderr": str(payload.get("error") or ""),
                                "safety": meta.safety,
                                "duration_ms": self._to_duration_ms(
                                    payload.get("duration_seconds")
                                ),
                            }
                            step_index += 1
                        elif event_name == "error":
                            yield {
                                "type": "error",
                                "message": raw_data,
                            }
                            return
                        elif event_name in {"done", "timeout"}:
                            return

                        event_name = "message"
                        data_lines = []
                        continue

                    if line.startswith(":"):
                        continue
                    if line.startswith("event:"):
                        event_name = line.split(":", 1)[1].strip() or "message"
                    elif line.startswith("data:"):
                        data_lines.append(line.split(":", 1)[1].lstrip())
        except requests.RequestException as exc:
            raise ExecutionBackendError(f"execution-service log stream failed: {exc}") from exc

    def _convert_final_results(
        self,
        response: dict[str, Any],
        *,
        step_meta: list[_StepMeta],
    ) -> dict[str, Any]:
        raw_steps = response.get("steps", [])
        events: list[dict[str, Any]] = []
        success = 0
        failure = 0
        skipped = 0

        for idx, raw_step in enumerate(raw_steps if isinstance(raw_steps, list) else [], start=1):
            meta = (
                step_meta[idx - 1]
                if idx - 1 < len(step_meta)
                else _StepMeta(
                    step_ref=f"step-{idx:02d}",
                    technique_id=str(raw_step.get("technique") or ""),
                    command=str(raw_step.get("command") or ""),
                    executor=str(raw_step.get("execution_mode") or "bash"),
                    safety="risky",
                )
            )
            status = self._map_step_status(raw_step.get("status"))
            if status == "success":
                success += 1
            elif status in {"failure", "timeout"}:
                failure += 1
            else:
                skipped += 1

            events.append(
                {
                    "type": "step_result",
                    "step_ref": meta.step_ref,
                    "technique_id": meta.technique_id,
                    "command": meta.command,
                    "executor": meta.executor,
                    "status": status,
                    "exit_code": None,
                    "stdout": str(raw_step.get("output") or ""),
                    "stderr": str(raw_step.get("error") or ""),
                    "safety": meta.safety,
                    "duration_ms": self._to_duration_ms(raw_step.get("duration_seconds")),
                }
            )

        summary = {
            "total": len(events),
            "success": success,
            "failure": failure,
            "skipped": skipped,
            "dry_run": 0,
        }
        return {"events": events, "summary": summary}

    def _extract_environment_profile(self, playbook_ir: dict[str, Any]) -> str | None:
        profile = playbook_ir.get("environment_profile")
        if isinstance(profile, str) and profile.strip():
            return profile.strip()

        metadata = playbook_ir.get("metadata")
        if isinstance(metadata, dict):
            candidate = metadata.get("environment_profile")
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
        return None

    def _extract_web_surface(self, playbook_ir: dict[str, Any]) -> dict[str, Any]:
        metadata = playbook_ir.get("metadata")
        if isinstance(metadata, dict) and isinstance(metadata.get("web_surface"), dict):
            return {
                key: value
                for key, value in dict(metadata["web_surface"]).items()
                if value is not None
            }
        return {}

    def _extract_target_id(self, playbook_ir: dict[str, Any]) -> str | None:
        candidate = playbook_ir.get("target_id")
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()

        metadata = playbook_ir.get("metadata")
        if isinstance(metadata, dict):
            candidate = metadata.get("target_id")
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
        return None

    def _extract_binary_protections(self, playbook_ir: dict[str, Any]) -> dict[str, Any]:
        metadata = playbook_ir.get("metadata")
        if isinstance(metadata, dict) and isinstance(metadata.get("binary_protections"), dict):
            return {
                key: value
                for key, value in dict(metadata["binary_protections"]).items()
                if value is not None
            }
        return {}

    def _prepare_environment(
        self,
        environment_profile: str | None,
        *,
        target_id: str | None = None,
        web_surface: dict[str, Any] | None = None,
        binary_protections: dict[str, Any] | None = None,
    ) -> None:
        if not environment_profile and not target_id and not web_surface and not binary_protections:
            return
        payload: dict[str, Any] = {}
        if environment_profile:
            payload["profile"] = environment_profile
        if target_id:
            payload["target_id"] = target_id
        if web_surface:
            payload["web_surface"] = web_surface
        if binary_protections:
            payload["binary_protections"] = binary_protections
        self._request_json(
            "POST",
            "/api/environments/setup",
            json_body=payload,
            timeout=(_CONNECT_TIMEOUT_SEC, 30.0),
        )

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        timeout: float | tuple[float, float],
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        try:
            response = requests.request(
                method=method,
                url=url,
                json=json_body,
                timeout=timeout,
            )
        except requests.RequestException as exc:
            raise ExecutionBackendError(f"execution-service request failed: {exc}") from exc

        if response.status_code >= 400:
            raise ExecutionBackendError(self._extract_error_message(response))

        try:
            payload = response.json()
        except ValueError as exc:
            raise ExecutionBackendError(
                f"execution-service returned non-JSON response: {response.text[:200]}"
            ) from exc
        if not isinstance(payload, dict):
            raise ExecutionBackendError("execution-service returned invalid JSON payload")
        return payload

    @staticmethod
    def _extract_error_message(response: requests.Response) -> str:
        try:
            payload = response.json()
            if isinstance(payload, dict):
                return str(payload.get("detail") or payload.get("error") or payload)
        except ValueError:
            pass
        body = response.text.strip().replace("\n", " ")
        snippet = body[:200] if body else "empty body"
        return f"execution-service HTTP {response.status_code}: {snippet}"

    @staticmethod
    def _is_async_endpoint_missing(exc: ExecutionBackendError) -> bool:
        message = str(exc).lower()
        return "http 404" in message or "http 405" in message or "not found" in message

    @staticmethod
    def _to_duration_ms(raw_duration: Any) -> int:
        try:
            return max(0, int(float(raw_duration or 0) * 1000))
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def _map_step_status(raw_status: Any) -> str:
        status = str(raw_status or "").strip().lower()
        if status in {"success", "completed"}:
            return "success"
        if status == "timeout":
            return "timeout"
        if status in {"blocked", "failed", "failure", "cancelled"}:
            return "failure"
        return status or "failure"

"""Core Service payload compatibility adapter for app execution API."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


def _normalize_execution_mode(raw: str | None) -> str | None:
    if raw is None:
        return None
    mode = str(raw).strip().lower()
    if mode in {"docker", "docker_only"}:
        return "docker"
    if mode in {"vm", "vm_only"}:
        return "vm"
    if mode in {"auto", ""}:
        return None
    return None


def _extract_technique_id(raw: str) -> str:
    text = str(raw or "").strip()
    if not text:
        return ""
    match = re.match(r"^(T\d{4}(?:\.\d{3})?)", text, flags=re.IGNORECASE)
    if not match:
        return ""
    return match.group(1).upper()


class CoreExecutionOptions(BaseModel):
    timeout: int = Field(default=300, ge=1, le=3600)
    cleanup: bool = True


class CoreScenarioStep(BaseModel):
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
    step_id: str | None = Field(default=None, max_length=64)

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
    def _normalize_values(self) -> CoreScenarioStep:
        self.execution_mode = _normalize_execution_mode(self.execution_mode)
        self.depends_on = [str(dep).strip() for dep in self.depends_on if str(dep).strip()]
        if not isinstance(self.parameters, dict):
            self.parameters = {}
        if not self.technique:
            raise ValueError("technique is required")
        return self


class CoreTestStep(BaseModel):
    technique: str = Field(..., min_length=1, max_length=200)
    command: str = Field(..., min_length=1, max_length=10000)
    executor: str = Field(default="bash", max_length=32)
    target: Literal["victim", "attacker"] = "victim"
    name: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    execution_mode: str | None = Field(default=None, max_length=32)
    expected_output: str | None = Field(default=None, max_length=500)
    cleanup: str | None = Field(default=None, max_length=10000)
    timeout: int | None = Field(default=None, ge=1, le=3600)
    safety: str | None = Field(default=None, max_length=32)
    on_fail: str | None = Field(default=None, max_length=32)
    depends_on: list[str] = Field(default_factory=list)
    step_id: str | None = Field(default=None, max_length=64)


class CoreExecuteRequest(BaseModel):
    """Accept both legacy and modern core payloads."""

    scenario: str | None = Field(default=None, max_length=200)
    scenario_name: str | None = Field(default=None, max_length=200)
    description: str = Field(default="")
    tests: list[CoreTestStep] = Field(default_factory=list, min_length=1, max_length=100)
    steps: list[CoreTestStep] | None = None
    playbook: dict[str, Any] | None = None
    options: CoreExecutionOptions = Field(default_factory=CoreExecutionOptions)
    timeout: int | None = Field(default=None, ge=1, le=3600)
    cleanup: bool | None = None
    execution_mode: str | None = Field(default=None, max_length=32)
    variables: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _normalize_payload(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data

        merged = dict(data)
        playbook = merged.get("playbook")
        if isinstance(playbook, dict):
            if not merged.get("scenario"):
                merged["scenario"] = playbook.get("scenario") or playbook.get("scenario_name")
            if "description" not in merged and playbook.get("description") is not None:
                merged["description"] = playbook.get("description")
            if "tests" not in merged:
                merged["tests"] = playbook.get("tests") or playbook.get("steps") or []

            pb_vars = playbook.get("variables")
            root_vars = merged.get("variables")
            merged_vars: dict[str, str] = {}
            if isinstance(pb_vars, dict):
                merged_vars.update({str(k): str(v) for k, v in pb_vars.items()})
            if isinstance(root_vars, dict):
                merged_vars.update({str(k): str(v) for k, v in root_vars.items()})
            if merged_vars:
                merged["variables"] = merged_vars

        if not merged.get("scenario") and merged.get("scenario_name"):
            merged["scenario"] = merged.get("scenario_name")

        if (not merged.get("tests")) and isinstance(merged.get("steps"), list):
            merged["tests"] = merged.get("steps")

        raw_options = merged.get("options")
        if not isinstance(raw_options, dict):
            raw_options = {}
        if merged.get("timeout") is not None:
            raw_options.setdefault("timeout", merged.get("timeout"))
        if merged.get("cleanup") is not None:
            raw_options.setdefault("cleanup", merged.get("cleanup"))
        merged["options"] = raw_options

        return merged

    @model_validator(mode="after")
    def _normalize_modes(self) -> CoreExecuteRequest:
        root_mode = _normalize_execution_mode(self.execution_mode)
        normalized: list[CoreTestStep] = []

        for idx, test in enumerate(self.tests, start=1):
            step_mode = _normalize_execution_mode(test.execution_mode) or root_mode
            step_id = test.step_id or f"step-{idx:02d}"
            depends_on = [str(dep).strip() for dep in test.depends_on if str(dep).strip()]

            normalized.append(
                test.model_copy(
                    update={
                        "execution_mode": step_mode,
                        "step_id": step_id,
                        "depends_on": depends_on,
                    }
                )
            )

        self.tests = normalized
        if not self.scenario:
            self.scenario = "core-imported-scenario"
        return self


class CoreScenarioRequest(BaseModel):
    """Core scenario payload that should be converted through the DSL pipeline."""

    scenario_name: str | None = Field(default=None, max_length=200)
    name: str | None = Field(default=None, max_length=200)
    description: str = Field(default="")
    objective: str | None = Field(default=None, max_length=500)
    steps: list[CoreScenarioStep] = Field(default_factory=list, min_length=1, max_length=100)
    options: CoreExecutionOptions = Field(default_factory=CoreExecutionOptions)
    timeout: int | None = Field(default=None, ge=1, le=3600)
    cleanup: bool | None = None
    variables: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _normalize_payload(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data

        merged = dict(data)
        nested = merged.get("scenario")
        if isinstance(nested, dict):
            nested_copy = dict(nested)
            for key in ("scenario_name", "name", "description", "objective", "steps"):
                merged.setdefault(key, nested_copy.get(key))

        if not merged.get("scenario_name") and merged.get("name"):
            merged["scenario_name"] = merged.get("name")

        raw_options = merged.get("options")
        if not isinstance(raw_options, dict):
            raw_options = {}
        if merged.get("timeout") is not None:
            raw_options.setdefault("timeout", merged.get("timeout"))
        if merged.get("cleanup") is not None:
            raw_options.setdefault("cleanup", merged.get("cleanup"))
        merged["options"] = raw_options
        return merged

    @model_validator(mode="after")
    def _normalize_name(self) -> CoreScenarioRequest:
        if not self.scenario_name:
            self.scenario_name = "core-imported-scenario"
        return self


@dataclass(frozen=True)
class CoreAdapterResult:
    scenario_json: dict[str, Any]
    dsl_yaml: str
    playbook_ir: dict[str, Any]


def to_internal_playbook(req: CoreExecuteRequest) -> CoreAdapterResult:
    """Build app-internal scenario/playbook payloads from core request."""
    step_rows: list[dict[str, Any]] = []
    scenario_steps: list[dict[str, Any]] = []

    for idx, test in enumerate(req.tests, start=1):
        technique = str(test.technique)
        technique_id = _extract_technique_id(technique)
        effective_timeout = int(test.timeout or req.options.timeout)
        cleanup_command = (test.cleanup or "").strip()
        on_fail = str(test.on_fail or "continue").strip().lower()
        safety = str(test.safety or "risky").strip().lower()

        control = {
            "safety": "harmless" if safety == "harmless" else "risky",
            "on_fail": "stop" if on_fail == "stop" else "continue",
            "timeout_sec": max(1, min(effective_timeout, 3600)),
        }

        step_rows.append(
            {
                "step": idx,
                "step_id": test.step_id or f"step-{idx:02d}",
                "technique_id": technique_id,
                "technique_name": technique,
                "description": test.description or "",
                "executor": test.executor,
                "command": test.command,
                "cleanup_command": cleanup_command or None,
                "target_hint": test.target,
                "mapped": True,
                "expected_output": test.expected_output,
                "control": control,
                "depends_on": test.depends_on,
                "execution_mode": test.execution_mode or "docker",
            }
        )

        scenario_steps.append(
            {
                "step": idx,
                "name": test.name or f"Core Step {idx}",
                "technique": technique,
                "description": test.description or "",
                "parameters": {
                    "command": test.command,
                    "cleanup_command": cleanup_command,
                },
                "expected_output": test.expected_output or "",
                "target": test.target,
                "depends_on": test.depends_on,
                "control": control,
            }
        )

    scenario_name = str(req.scenario or "core-imported-scenario")
    scenario_json = {
        "scenario_name": scenario_name,
        "description": req.description or f"Core imported scenario: {scenario_name}",
        "steps": scenario_steps,
    }

    playbook_ir = {
        "playbook_name": scenario_name,
        "description": req.description or "",
        "source": "core_adapter_v1",
        "options": req.options.model_dump(),
        "variables": req.variables,
        "total_steps": len(step_rows),
        "mapped_steps": len(step_rows),
        "steps": step_rows,
    }

    dsl_lines = [
        "dsl_version: scenario-dsl/1.1",
        f"scenario_name: {scenario_name!r}",
        "steps:",
    ]
    for step in scenario_steps:
        dsl_lines.extend(
            [
                f"  - step: {step['step']}",
                f"    name: {step['name']!r}",
                f"    technique: {step['technique']!r}",
                f"    description: {step['description']!r}",
                f"    target: {step['target']!r}",
            ]
        )
    dsl_yaml = "\n".join(dsl_lines) + "\n"

    return CoreAdapterResult(
        scenario_json=scenario_json,
        dsl_yaml=dsl_yaml,
        playbook_ir=playbook_ir,
    )


def to_pipeline_scenario(req: CoreScenarioRequest) -> dict[str, Any]:
    """Build normalized scenario JSON that should flow through run_pipeline()."""
    scenario_name = str(req.scenario_name or "core-imported-scenario")
    steps: list[dict[str, Any]] = []

    for idx, step in enumerate(req.steps, start=1):
        params = dict(step.parameters)
        if step.command:
            params.setdefault("command", step.command)
        if step.cleanup_command:
            params.setdefault("cleanup_command", step.cleanup_command)
        if step.executor:
            params.setdefault("executor", step.executor)
        if step.execution_mode:
            params.setdefault("execution_mode", step.execution_mode)

        control = {}
        effective_timeout = int(step.timeout or req.options.timeout)
        if effective_timeout > 0:
            control["timeout_sec"] = max(1, min(effective_timeout, 3600))
        if step.safety:
            control["safety"] = str(step.safety).strip().lower()
        if step.on_fail:
            control["on_fail"] = (
                "stop" if str(step.on_fail).strip().lower() == "stop" else "continue"
            )

        row: dict[str, Any] = {
            "step": idx,
            "name": step.name or f"Core Step {idx}",
            "technique": str(step.technique),
            "description": step.description,
            "parameters": params,
        }
        if step.target:
            row["target"] = step.target
        if step.expected_output:
            row["expected_output"] = step.expected_output
        if step.depends_on:
            row["depends_on"] = step.depends_on
        if control:
            row["control"] = control
        steps.append(row)

    return {
        "scenario_name": scenario_name,
        "description": req.description or f"Core imported scenario: {scenario_name}",
        "objective": req.objective,
        "steps": steps,
    }

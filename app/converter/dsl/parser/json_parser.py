"""Parser for structured JSON scenarios."""

import json
from datetime import datetime
from typing import Any

from ..data import TechniqueLookup


class JsonParser:
    """Parse structured JSON input into standardized scenario data."""

    def __init__(self):
        self.lookup = TechniqueLookup()

    def parse(self, content: str) -> dict[str, Any]:
        """Parse JSON content into structured scenario data."""
        data = json.loads(content)
        metadata = self._extract_metadata(data)
        attack_chain = self._extract_attack_chain(data)
        return {"metadata": metadata, "attack_chain": attack_chain}

    def _extract_metadata(self, data: dict[str, Any]) -> dict[str, Any]:
        """Extract and normalize metadata."""
        metadata = {
            "name": data.get("scenario_name", "Untitled Attack Scenario"),
            "description": data.get(
                "description", "Attack scenario generated from structured JSON"
            ),
            "author": data.get("author", "LLM Generated"),
            "created_at": data.get("created_at", datetime.now().isoformat() + "Z"),
            "severity": data.get("severity", "medium"),
            "scenario_type": data.get("scenario_type", "linear"),
        }
        return metadata

    def _extract_attack_chain(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        """Extract and normalize attack chain steps."""
        steps_data = data.get("steps", [])
        if not steps_data:
            return []
        attack_chain = []
        for i, step_data in enumerate(steps_data, 1):
            technique_field = step_data.get("technique", "")
            technique_id, technique_name = self._parse_technique(technique_field)
            if not technique_name:
                technique_name = self.lookup.get_technique_name(technique_id)
            tactic_id = self.lookup.get_first_tactic_id(technique_id)
            tactic_name = self.lookup.get_first_tactic_name(technique_id)
            parameters = step_data.get("parameters", {})
            if not isinstance(parameters, dict):
                parameters = {}
            if step_data.get("command") and "command" not in parameters:
                parameters["command"] = step_data.get("command")
            if step_data.get("cleanup_command") and "cleanup_command" not in parameters:
                parameters["cleanup_command"] = step_data.get("cleanup_command")
            if step_data.get("executor") and "executor" not in parameters:
                parameters["executor"] = step_data.get("executor")
            if step_data.get("execution_mode") and "execution_mode" not in parameters:
                parameters["execution_mode"] = step_data.get("execution_mode")
            step = {
                "step": i,
                "name": tactic_name,
                "tactic": tactic_id,
                "technique": {"id": technique_id, "name": technique_name},
                "description": step_data.get("description", ""),
                "parameters": parameters,
            }
            if step_data.get("name"):
                step["name"] = step_data.get("name")
            if step_data.get("target") in {"victim", "attacker"}:
                step["target"] = step_data.get("target")
            if step_data.get("expected_output") is not None:
                step["expected_output"] = step_data.get("expected_output")
            if isinstance(step_data.get("depends_on"), list):
                step["depends_on"] = step_data.get("depends_on")
            if isinstance(step_data.get("control"), dict):
                step["control"] = step_data.get("control")
            attack_chain.append(step)
        return attack_chain

    def _parse_technique(self, technique_field: str) -> tuple:
        """Parse technique ID and name from various formats."""
        if isinstance(technique_field, dict):
            technique_id = technique_field.get("id", "")
            technique_name = technique_field.get("name", "")
            return technique_id, technique_name
        technique_str = str(technique_field)
        if " - " in technique_str:
            parts = technique_str.split(" - ", 1)
            technique_id = parts[0].strip()
            technique_name = parts[1].strip()
        elif ":" in technique_str:
            parts = technique_str.split(":", 1)
            technique_id = parts[0].strip()
            technique_name = parts[1].strip()
        else:
            technique_id = technique_str.strip()
            technique_name = ""
        return technique_id, technique_name

    def _get_tactic_for_technique(self, technique_id: str) -> str:
        """Map technique ID to tactic ID."""
        if not technique_id:
            return "TA0000"
        return self.lookup.get_first_tactic_id(technique_id)

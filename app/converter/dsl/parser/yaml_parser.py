"""Parser for structured YAML scenarios."""

from datetime import datetime
from typing import Any

import yaml

from ..data import TechniqueLookup


class YamlParser:
    """Parse structured YAML input into standardized scenario data."""

    def __init__(self):
        self.lookup = TechniqueLookup()

    def parse(self, content: str) -> dict[str, Any]:
        """Parse YAML content into structured scenario data."""
        data = yaml.safe_load(content)
        if not isinstance(data, dict):
            raise ValueError("YAML content must be a mapping (dictionary) at the top level")
        metadata = self._extract_metadata(data)
        if "atomic_tests" in data:
            attack_chain = self._extract_from_atomic_tests(data)
        else:
            attack_chain = self._extract_attack_chain(data)
        return {"metadata": metadata, "attack_chain": attack_chain}

    def _extract_metadata(self, data: dict[str, Any]) -> dict[str, Any]:
        """Extract and normalize metadata."""
        # Support both top-level fields and nested 'metadata' key
        # Also support atomic_tests format: 'scenario' as name key
        meta_source = data.get("metadata", data)
        metadata = {
            "name": meta_source.get(
                "scenario",
                meta_source.get(
                    "scenario_name", meta_source.get("name", "Untitled Attack Scenario")
                ),
            ),
            "description": meta_source.get(
                "description", "Attack scenario generated from structured YAML"
            ),
            "author": meta_source.get("author", "LLM Generated"),
            "created_at": meta_source.get("created_at", datetime.now().isoformat() + "Z"),
            "severity": meta_source.get("severity", "medium"),
            "scenario_type": meta_source.get("scenario_type", "linear"),
            "platform": meta_source.get("platform", ""),
        }
        return metadata

    def _extract_from_atomic_tests(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        """Extract attack chain from Atomic Red Team atomic_tests format.

        Handles fields: attack_technique, auto_generated_guid, executor,
        input_arguments, depends_on, dependencies, expected_output.
        """
        atomic_tests = data.get("atomic_tests", [])
        attack_chain = []

        for i, test in enumerate(atomic_tests, 1):
            technique_id = str(test.get("attack_technique", ""))
            technique_name = self.lookup.get_technique_name(technique_id)
            tactic_id = self.lookup.get_first_tactic_id(technique_id)
            tactic_name = self.lookup.get_first_tactic_name(technique_id)

            executor = test.get("executor", {}) or {}
            input_args = test.get("input_arguments", {}) or {}

            # Build parameters from executor info + input_argument defaults
            parameters = {}
            command = (executor.get("command") or "").strip()
            if command:
                parameters["command"] = command
            cleanup = (executor.get("cleanup_command") or "").strip()
            if cleanup:
                parameters["cleanup_command"] = cleanup
            if executor.get("target"):
                parameters["target"] = executor.get("target")
            for k, v in input_args.items():
                if isinstance(v, dict):
                    parameters[k] = v.get("default", "")
                else:
                    parameters[k] = v

            # depends_on: scalar GUID → list for consistency
            raw_depends = test.get("depends_on", None)
            if isinstance(raw_depends, list):
                depends_on = raw_depends
            elif raw_depends:
                depends_on = [raw_depends]
            else:
                depends_on = []

            step = {
                "step": i,
                "id": test.get("auto_generated_guid", f"step-{i:02d}"),
                "name": tactic_name,
                "tactic": tactic_id,
                "technique": {"id": technique_id, "name": technique_name},
                "description": test.get("description", ""),
                "parameters": parameters,
                "executor": executor.get("name", "sh"),
                "elevation_required": executor.get("elevation_required", False),
                "expected_output": test.get("expected_output", ""),
                "depends_on": depends_on,
                "dependencies": test.get("dependencies", []),
            }
            attack_chain.append(step)

        return attack_chain

    def _extract_attack_chain(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        """Extract and normalize attack chain steps (legacy steps format)."""
        # Support both 'steps' and 'attack_chain' keys
        steps_data = data.get("steps", data.get("attack_chain", []))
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
            step = {
                "step": i,
                "name": tactic_name,
                "tactic": tactic_id,
                "technique": {"id": technique_id, "name": technique_name},
                "description": step_data.get("description", ""),
                "parameters": parameters,
            }
            attack_chain.append(step)
        return attack_chain

    def _parse_technique(self, technique_field) -> tuple[str, str]:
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

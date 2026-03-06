"""Parser for free-form text scenarios."""

import re
from datetime import datetime
from typing import Any

from ..data import TechniqueLookup


class TxtParser:
    """Parse free-form natural language text into structured attack scenario data."""

    def __init__(self):
        self.lookup = TechniqueLookup()
        self.technique_pattern = re.compile(r"T\d{4}(?:\.\d{3})?")
        self.url_pattern = re.compile(r"https?://[^\s\)]+")
        self.file_pattern = re.compile(r'["\']([^"\']+\.[a-z]{2,4})["\']')
        self.command_pattern = re.compile(
            r'["\']([^"\']*(?:powershell|cmd|bash|sh|exe)[^"\']*)["\']', re.IGNORECASE
        )
        self.path_pattern = re.compile(r'["\']([A-Za-z]:\\[^"\']+)["\']')

    def parse(self, content: str) -> dict[str, Any]:
        """Parse free-form text content into structured scenario data."""
        lines = content.strip().split("\n")
        metadata = self._extract_metadata(lines)
        attack_chain = self._extract_attack_chain(content)
        return {"metadata": metadata, "attack_chain": attack_chain}

    def _extract_metadata(self, lines: list[str]) -> dict[str, Any]:
        """Extract scenario metadata from text."""
        metadata = {
            "author": "LLM Generated",
            "created_at": datetime.now().isoformat() + "Z",
            "severity": "medium",
            "scenario_type": "linear",
        }
        for line in lines[:5]:
            if "시나리오:" in line or "scenario:" in line.lower():
                name = re.sub(r"시나리오:\s*|scenario:\s*", "", line, flags=re.IGNORECASE).strip()
                metadata["name"] = name
                break
        if "name" not in metadata:
            metadata["name"] = "Untitled Attack Scenario"
        if len(lines) > 1:
            for line in lines[1:5]:
                if (
                    line.strip()
                    and len(line.strip()) > 20
                    and not self.technique_pattern.search(line)
                ):
                    metadata["description"] = line.strip()
                    break
        if "description" not in metadata:
            metadata["description"] = "Attack scenario generated from natural language"
        full_text = "\n".join(lines).lower()
        if any(word in full_text for word in ["ransomware", "exfiltration", "apt", "critical"]):
            metadata["severity"] = "high"
        elif any(word in full_text for word in ["reconnaissance", "discovery", "scanning"]):
            metadata["severity"] = "low"
        return metadata

    def _extract_attack_chain(self, content: str) -> list[dict[str, Any]]:
        """Extract individual attack steps from content."""
        technique_matches = list(self.technique_pattern.finditer(content))
        if not technique_matches:
            return []
        steps = []
        for i, match in enumerate(technique_matches):
            technique_id = match.group()
            start_pos = match.start()
            end_pos = (
                technique_matches[i + 1].start() if i + 1 < len(technique_matches) else len(content)
            )
            text_before = content[max(0, start_pos - 200) : start_pos]
            text_segment = text_before + content[start_pos:end_pos]
            sentences = re.split(r"[.!?]\s+", text_segment)
            relevant_text = " ".join(
                [s for s in sentences if technique_id in s or len(s) > 30][-3:]
            )
            technique_name_match = re.search(
                rf"{re.escape(technique_id)}\s*[-–—]\s*([^.()]+)", text_segment
            )
            technique_name = technique_name_match.group(1).strip() if technique_name_match else ""
            if not technique_name:
                technique_name = self.lookup.get_technique_name(technique_id)
            tactic_id = self.lookup.get_first_tactic_id(technique_id)
            tactic_name = self.lookup.get_first_tactic_name(technique_id)
            description = self._clean_description(relevant_text, technique_id)
            parameters = self._extract_parameters(text_segment)
            step = {
                "step": i + 1,
                "name": tactic_name,
                "tactic": tactic_id,
                "technique": {"id": technique_id, "name": technique_name},
                "description": description,
                "parameters": parameters,
            }
            steps.append(step)
        return steps

    def _get_tactic_for_technique(self, technique_id: str) -> str:
        """Map technique ID to tactic ID."""
        return self.lookup.get_first_tactic_id(technique_id)

    def _clean_description(self, text: str, technique_id: str) -> str:
        """Clean and format description text."""
        text = re.sub(rf"{re.escape(technique_id)}\s*[-–—]\s*[^.()]+", "", text)
        text = re.sub(r"\([^)]*" + re.escape(technique_id) + r"[^)]*\)", "", text)
        text = " ".join(text.split())
        if len(text) > 300:
            text = text[:297] + "..."
        return text.strip()

    def _extract_parameters(self, text: str) -> dict[str, Any]:
        """Extract technical parameters from text."""
        parameters = {}
        urls = self.url_pattern.findall(text)
        if urls:
            if any(
                "c2" in url.lower() or "evil" in url.lower() or "malicious" in url.lower()
                for url in urls
            ):
                parameters["c2_url"] = urls[0]
            else:
                parameters["url"] = urls[0]
        files = self.file_pattern.findall(text)
        if files:
            parameters["filename"] = files[0]
        commands = self.command_pattern.findall(text)
        if commands:
            parameters["command"] = commands[0]
        paths = self.path_pattern.findall(text)
        if paths and "command" not in parameters:
            parameters["target_files"] = paths[0] if len(paths) == 1 else paths
        if "powershell" in text.lower():
            parameters["execution_method"] = "powershell"
        elif "macro" in text.lower():
            parameters["execution_method"] = "macro"
        if "https" in text.lower():
            parameters["protocol"] = "HTTPS"
        elif "http" in text.lower():
            parameters["protocol"] = "HTTP"
        if "zip" in text.lower() or "압축" in text:
            parameters["compression"] = "zip"
        return parameters

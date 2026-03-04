"""Unified MITRE ATT&CK technique lookup from pre-extracted JSON files."""
import json
import os
from typing import Dict, List, Optional, Any

DATA_DIR = os.path.dirname(os.path.abspath(__file__))

LOOKUP_FILES = {
    "enterprise": "enterprise_technique_lookup.json",
    "ics": "ics_technique_lookup.json",
    "mobile": "mobile_technique_lookup.json",
}


class TechniqueLookup:
    """Loads and queries MITRE ATT&CK technique data from lightweight JSON files."""

    def __init__(self, domains: Optional[List[str]] = None):
        """
        Args:
            domains: List of domains to load. Defaults to all available.
                     e.g. ["enterprise"], ["enterprise", "ics"]
        """
        if domains is None:
            domains = list(LOOKUP_FILES.keys())

        self._techniques: Dict[str, Any] = {}
        self._sub_techniques: Dict[str, Any] = {}

        for domain in domains:
            filename = LOOKUP_FILES.get(domain)
            if not filename:
                continue
            filepath = os.path.join(DATA_DIR, filename)
            if not os.path.exists(filepath):
                continue
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
            for tid, entry in data.items():
                self._techniques[tid] = entry
                for sub_id, sub_entry in entry.get("sub_techniques", {}).items():
                    self._sub_techniques[sub_id] = sub_entry

    def get(self, technique_id: str) -> Optional[Dict[str, Any]]:
        """Look up a technique or sub-technique by ID (e.g. T1055, T1055.011)."""
        if "." in technique_id:
            if technique_id in self._sub_techniques:
                return self._sub_techniques[technique_id]
            # Fallback to parent
            parent_id = technique_id.split(".")[0]
            return self._techniques.get(parent_id)
        return self._techniques.get(technique_id)

    def get_technique_name(self, technique_id: str) -> str:
        """Get the technique name for a given ID."""
        entry = self.get(technique_id)
        return entry["name"] if entry else ""

    def get_tactics(self, technique_id: str) -> List[Dict[str, str]]:
        """Get all tactics for a technique. Returns list of {"id": ..., "name": ...}."""
        entry = self.get(technique_id)
        return entry["tactics"] if entry else []

    def get_first_tactic_id(self, technique_id: str) -> str:
        """Get the first (primary) tactic ID. Returns 'TA0000' if unknown."""
        tactics = self.get_tactics(technique_id)
        return tactics[0]["id"] if tactics else "TA0000"

    def get_first_tactic_name(self, technique_id: str) -> str:
        """Get the first (primary) tactic name. Returns 'Unknown' if not found."""
        tactics = self.get_tactics(technique_id)
        return tactics[0]["name"] if tactics else "Unknown"

    def get_platforms(self, technique_id: str) -> List[str]:
        """Get platforms for a technique."""
        entry = self.get(technique_id)
        return entry.get("platforms", []) if entry else []

    def get_description(self, technique_id: str) -> str:
        """Get description for a technique."""
        entry = self.get(technique_id)
        return entry.get("description", "") if entry else ""

    def all_ids(self) -> List[str]:
        """Get all technique and sub-technique IDs sorted."""
        all_ids = list(self._techniques.keys()) + list(self._sub_techniques.keys())
        return sorted(all_ids)

    @property
    def technique_count(self) -> int:
        return len(self._techniques)

    @property
    def sub_technique_count(self) -> int:
        return len(self._sub_techniques)

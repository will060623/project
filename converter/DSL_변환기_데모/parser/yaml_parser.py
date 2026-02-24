"""Parser for structured YAML scenarios."""
import yaml
from datetime import datetime
from typing import Dict, List, Any

from data import TechniqueLookup


class YamlParser:
    """Parse structured YAML input into standardized scenario data."""

    def __init__(self):
        self.lookup = TechniqueLookup()

    def parse(self, content: str) -> Dict[str, Any]:
        """Parse YAML content into structured scenario data."""
        data = yaml.safe_load(content)
        if not isinstance(data, dict):
            raise ValueError("YAML content must be a mapping (dictionary) at the top level")
        metadata = self._extract_metadata(data)
        attack_chain = self._extract_attack_chain(data)
        return {'metadata': metadata, 'attack_chain': attack_chain}

    def _extract_metadata(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Extract and normalize metadata."""
        # Support both top-level fields and nested 'metadata' key
        meta_source = data.get('metadata', data)
        metadata = {
            'name': meta_source.get('scenario_name', meta_source.get('name', 'Untitled Attack Scenario')),
            'description': meta_source.get('description', 'Attack scenario generated from structured YAML'),
            'author': meta_source.get('author', 'LLM Generated'),
            'created_at': meta_source.get('created_at', datetime.now().isoformat() + 'Z'),
            'severity': meta_source.get('severity', 'medium'),
            'scenario_type': meta_source.get('scenario_type', 'linear')
        }
        return metadata

    def _extract_attack_chain(self, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Extract and normalize attack chain steps."""
        # Support both 'steps' and 'attack_chain' keys
        steps_data = data.get('steps', data.get('attack_chain', []))
        if not steps_data:
            return []
        attack_chain = []
        for i, step_data in enumerate(steps_data, 1):
            technique_field = step_data.get('technique', '')
            technique_id, technique_name = self._parse_technique(technique_field)
            if not technique_name:
                technique_name = self.lookup.get_technique_name(technique_id)
            tactic_id = self.lookup.get_first_tactic_id(technique_id)
            tactic_name = self.lookup.get_first_tactic_name(technique_id)
            parameters = step_data.get('parameters', {})
            if not isinstance(parameters, dict):
                parameters = {}
            step = {
                'step': i, 'name': tactic_name, 'tactic': tactic_id,
                'technique': {'id': technique_id, 'name': technique_name},
                'description': step_data.get('description', ''),
                'parameters': parameters
            }
            attack_chain.append(step)
        return attack_chain

    def _parse_technique(self, technique_field) -> tuple:
        """Parse technique ID and name from various formats."""
        if isinstance(technique_field, dict):
            technique_id = technique_field.get('id', '')
            technique_name = technique_field.get('name', '')
            return technique_id, technique_name
        technique_str = str(technique_field)
        if ' - ' in technique_str:
            parts = technique_str.split(' - ', 1)
            technique_id = parts[0].strip()
            technique_name = parts[1].strip()
        elif ':' in technique_str:
            parts = technique_str.split(':', 1)
            technique_id = parts[0].strip()
            technique_name = parts[1].strip()
        else:
            technique_id = technique_str.strip()
            technique_name = ''
        return technique_id, technique_name

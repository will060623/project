"""JSON exporter for attack scenario DSL."""

import json
from typing import Dict, Any


class JsonExporter:
    """Export structured scenario data to JSON format."""

    def export(self, data: Dict[str, Any]) -> str:
        """
        Export structured data to JSON string.

        Args:
            data: Structured dictionary with metadata and attack_chain

        Returns:
            JSON formatted string
        """
        json_output = json.dumps(
            data,
            ensure_ascii=False,
            indent=2,
            sort_keys=False
        )

        return json_output

    def export_to_file(self, data: Dict[str, Any], filepath: str) -> None:
        """
        Export structured data to JSON file.

        Args:
            data: Structured dictionary with metadata and attack_chain
            filepath: Path to output JSON file
        """
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(
                data,
                f,
                ensure_ascii=False,
                indent=2,
                sort_keys=False
            )

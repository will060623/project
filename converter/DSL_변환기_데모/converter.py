#!/usr/bin/env python3
"""
DSL Converter - Convert natural language attack scenarios to YAML/JSON DSL

This tool converts LLM-generated natural language descriptions of cyber attack
scenarios based on MITRE ATT&CK framework into structured YAML or JSON DSL format.
"""

import argparse
import sys
import os
from pathlib import Path
from typing import Optional

from parser import TxtParser, JsonParser, YamlParser
from exporter import YamlExporter, JsonExporter


class DSLConverter:
    """Main converter class for processing attack scenario files."""

    def __init__(self):
        self.txt_parser = TxtParser()
        self.json_parser = JsonParser()
        self.yaml_parser = YamlParser()
        self.yaml_exporter = YamlExporter()
        self.json_exporter = JsonExporter()

    def detect_input_format(self, filepath: str) -> str:
        """
        Detect input file format based on extension.

        Args:
            filepath: Path to input file

        Returns:
            'txt' or 'json'

        Raises:
            ValueError: If format cannot be determined
        """
        ext = Path(filepath).suffix.lower()

        if ext in ['.txt', '.md']:
            return 'txt'
        elif ext == '.json':
            return 'json'
        elif ext in ['.yaml', '.yml']:
            return 'yaml'
        else:
            raise ValueError(f"Unsupported file extension: {ext}. Supported: .txt, .md, .json, .yaml, .yml")

    def read_input_file(self, filepath: str) -> str:
        """
        Read content from input file.

        Args:
            filepath: Path to input file

        Returns:
            File content as string
        """
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                return f.read()
        except FileNotFoundError:
            raise FileNotFoundError(f"Input file not found: {filepath}")
        except Exception as e:
            raise Exception(f"Error reading file {filepath}: {str(e)}")

    def convert(self, input_filepath: str, output_format: str = 'yaml',
                output_filepath: Optional[str] = None) -> None:
        """
        Convert input file to DSL format.

        Args:
            input_filepath: Path to input file
            output_format: Output format ('yaml', 'json', or 'both')
            output_filepath: Path to output file (without extension for 'both')
        """
        print(f"[*] Reading input file: {input_filepath}")

        # Detect input format
        input_format = self.detect_input_format(input_filepath)
        print(f"[*] Detected input format: {input_format.upper()}")

        # Read input content
        content = self.read_input_file(input_filepath)

        # Parse based on format
        print(f"[*] Parsing content...")
        if input_format == 'txt':
            structured_data = self.txt_parser.parse(content)
        elif input_format == 'json':
            structured_data = self.json_parser.parse(content)
        else:  # yaml
            structured_data = self.yaml_parser.parse(content)

        # Check if parsing was successful
        if not structured_data.get('attack_chain'):
            print("[!] Warning: No attack steps were extracted. Check input format.")

        print(f"[*] Extracted {len(structured_data['attack_chain'])} attack steps")

        # Generate output filepath if not provided
        if output_filepath is None:
            base_name = Path(input_filepath).stem
            output_dir = Path(input_filepath).parent
            if output_format == 'both':
                output_filepath = str(output_dir / base_name)
            else:
                ext = 'yaml' if output_format == 'yaml' else 'json'
                output_filepath = str(output_dir / f"{base_name}_output.{ext}")

        # Export based on format
        if output_format == 'yaml':
            output_file = output_filepath if output_filepath.endswith('.yaml') else f"{output_filepath}.yaml"
            self.yaml_exporter.export_to_file(structured_data, output_file)
            print(f"[OK] YAML output saved to: {output_file}")

        elif output_format == 'json':
            output_file = output_filepath if output_filepath.endswith('.json') else f"{output_filepath}.json"
            self.json_exporter.export_to_file(structured_data, output_file)
            print(f"[OK] JSON output saved to: {output_file}")

        elif output_format == 'both':
            # Remove extension if present
            base_output = str(Path(output_filepath).with_suffix(''))

            yaml_file = f"{base_output}.yaml"
            json_file = f"{base_output}.json"

            self.yaml_exporter.export_to_file(structured_data, yaml_file)
            self.json_exporter.export_to_file(structured_data, json_file)

            print(f"[OK] YAML output saved to: {yaml_file}")
            print(f"[OK] JSON output saved to: {json_file}")


def main():
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(
        description='Convert natural language attack scenarios to YAML/JSON DSL format',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Convert to YAML (default)
  python converter.py input_scenario.txt

  # Convert to JSON
  python converter.py input_scenario.txt --format json

  # Specify output file
  python converter.py input_scenario.txt -o attack_scenario.yaml

  # Output both YAML and JSON
  python converter.py input_scenario.json --format both -o scenario

  # Process JSON input
  python converter.py structured_input.json --format yaml

  # Process YAML input
  python converter.py scenario_input.yaml --format json
        """
    )

    parser.add_argument(
        'input',
        help='Input file path (.txt, .md, .json, .yaml, or .yml)'
    )

    parser.add_argument(
        '-f', '--format',
        choices=['yaml', 'json', 'both'],
        default='yaml',
        help='Output format (default: yaml)'
    )

    parser.add_argument(
        '-o', '--output',
        help='Output file path (without extension for --format both)'
    )

    parser.add_argument(
        '-v', '--version',
        action='version',
        version='DSL Converter v1.0.0'
    )

    args = parser.parse_args()

    # Validate input file exists
    if not os.path.exists(args.input):
        print(f"[ERROR] Input file not found: {args.input}", file=sys.stderr)
        sys.exit(1)

    # Run converter
    try:
        converter = DSLConverter()
        converter.convert(args.input, args.format, args.output)
        print("\n[OK] Conversion completed successfully!")

    except ValueError as e:
        print(f"[ERROR] Validation Error: {str(e)}", file=sys.stderr)
        sys.exit(1)

    except Exception as e:
        print(f"[ERROR] {str(e)}", file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()

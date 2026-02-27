#!/usr/bin/env python3
"""Execution Service OpenAPI 스펙을 JSON 파일로 내보낸다."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export Execution Service OpenAPI spec")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/openapi/execution-service-openapi.json"),
        help="출력 파일 경로 (execution-service 디렉토리 기준)",
    )
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    project_root = Path(__file__).resolve().parents[1]
    output_path = args.output
    if not output_path.is_absolute():
        output_path = project_root / output_path

    sys.path.insert(0, str(project_root / "src"))
    sys.path.insert(0, str(project_root.parent))

    from api.server import app  # noqa: WPS433 - 런타임 import (경로 초기화 후)

    spec = app.openapi()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(spec, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    print(f"OpenAPI exported: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

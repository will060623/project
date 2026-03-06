#!/usr/bin/env python3
"""Export app FastAPI OpenAPI schema to JSON."""

from __future__ import annotations

import json
import sys
from pathlib import Path


def main() -> int:
    app_root = Path(__file__).resolve().parents[1]
    if str(app_root) not in sys.path:
        sys.path.insert(0, str(app_root))

    from main import app  # noqa: PLC0415

    out_path = app_root / "data" / "openapi" / "app-openapi.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(app.openapi(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"exported: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

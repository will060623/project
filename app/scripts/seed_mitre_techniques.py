#!/usr/bin/env python3
"""Seed mitre_techniques from app/llm/linux_attack_lookup.json."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import psycopg2
from psycopg2.extras import execute_values

# Ensure repository root is importable when script is run via absolute path.
REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _load_db_config() -> dict[str, str]:
    from app.config import DB_CONFIG

    return DB_CONFIG


def _default_lookup_file() -> Path:
    return Path(__file__).resolve().parents[1] / "llm" / "linux_attack_lookup.json"


def load_rows(lookup_file: Path) -> list[tuple[str, str]]:
    data = json.loads(lookup_file.read_text(encoding="utf-8"))
    by_id = data.get("by_id", {})

    rows: list[tuple[str, str]] = []
    for tid, info in by_id.items():
        if not isinstance(tid, str):
            continue
        name = str(info.get("name", "")).strip() if isinstance(info, dict) else ""
        rows.append((tid.strip(), name))
    return rows


def seed(rows: list[tuple[str, str]]) -> int:
    if not rows:
        return 0

    with psycopg2.connect(**_load_db_config()) as conn, conn.cursor() as cur:
        execute_values(
            cur,
            """
            INSERT INTO mitre_techniques (id, name)
            VALUES %s
            ON CONFLICT (id) DO UPDATE
            SET name = EXCLUDED.name
            """,
            rows,
        )
    return len(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed mitre_techniques table")
    parser.add_argument(
        "--lookup",
        type=Path,
        default=_default_lookup_file(),
        help="Path to linux_attack_lookup.json",
    )
    args = parser.parse_args()

    if not args.lookup.exists():
        raise SystemExit(f"Lookup file not found: {args.lookup}")

    rows = load_rows(args.lookup)
    count = seed(rows)
    print(f"Seeded mitre_techniques: {count} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

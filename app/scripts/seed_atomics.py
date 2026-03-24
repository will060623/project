#!/usr/bin/env python3
"""
Atomic Red Team YAML → DB 적재 스크립트.

대상: intersection_techniques.json에 포함된 기법만 처리
(linux_attack_lookup.json ∩ atomics/ 교집합 173개)

실행:
    cd lab_project/app
    python scripts/seed_atomics.py
    python scripts/seed_atomics.py --atomics-dir /custom/path/atomics
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path

import psycopg2
import psycopg2.extras
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.config import DB_CONFIG

ATOMICS_DEFAULT = Path(__file__).resolve().parents[3] / "atomics"
INTERSECTION_JSON = Path(__file__).resolve().parents[1] / "llm" / "intersection_techniques.json"


# ── 헬퍼 ─────────────────────────────────────────────────────────────────────

def _to_pg_array(val: list | None) -> list[str]:
    if not isinstance(val, list):
        return []
    # tactics가 dict 리스트인 경우 shortname 추출
    if val and isinstance(val[0], dict):
        return [str(v.get("shortname") or v.get("name", "")) for v in val]
    return [str(v) for v in val]


def _safe_uuid(val: str | None):
    if not val:
        return None
    try:
        return uuid.UUID(str(val))
    except ValueError:
        return None


# ── 메인 적재 로직 ────────────────────────────────────────────────────────────

def load_intersection_ids() -> set[str]:
    data = json.loads(INTERSECTION_JSON.read_text(encoding="utf-8"))
    return {t["technique_id"] for t in data["techniques"]}


def upsert_technique_meta(cur, tid: str, info: dict) -> None:
    """mitre_techniques 메타 컬럼 업데이트."""
    cur.execute(
        """
        INSERT INTO mitre_techniques (id, name, tactics, platforms, is_subtechnique, description, url)
        VALUES (%s, %s, %s::text[], %s::text[], %s, %s, %s)
        ON CONFLICT (id) DO UPDATE SET
            name            = EXCLUDED.name,
            tactics         = EXCLUDED.tactics,
            platforms       = EXCLUDED.platforms,
            is_subtechnique = EXCLUDED.is_subtechnique,
            description     = EXCLUDED.description,
            url             = EXCLUDED.url
        """,
        (
            tid,
            info.get("name", ""),
            _to_pg_array(info.get("tactics")),
            _to_pg_array(info.get("platforms")),
            bool(info.get("is_subtechnique", False)),
            info.get("description", ""),
            info.get("url", ""),
        ),
    )


def insert_atomic(cur, technique_id: str, test: dict) -> int:
    """technique_atomics 1행 삽입 후 id 반환."""
    executor = test.get("executor", {}) or {}
    cur.execute(
        """
        INSERT INTO technique_atomics
            (technique_id, atomic_guid, atomic_name, description,
             platforms, executor_type, elevation_required)
        VALUES (%s, %s, %s, %s, %s::text[], %s, %s)
        RETURNING id
        """,
        (
            technique_id,
            _safe_uuid(test.get("auto_generated_guid")),
            test.get("name", ""),
            test.get("description", ""),
            _to_pg_array(test.get("supported_platforms")),
            executor.get("name", ""),
            bool(executor.get("elevation_required", False)),
        ),
    )
    return cur.fetchone()[0]


def insert_steps(cur, atomic_id: int, test: dict) -> None:
    """atomic_steps 삽입: pre(dependency prereq) / execute / cleanup."""
    executor = test.get("executor", {}) or {}
    steps: list[tuple[str, int, str]] = []

    # pre: dependency prereq_command들
    for i, dep in enumerate(test.get("dependencies") or []):
        cmd = (dep.get("prereq_command") or "").strip()
        if cmd:
            steps.append(("pre", i, cmd))

    # execute
    cmd = (executor.get("command") or "").strip()
    if cmd:
        steps.append(("execute", 0, cmd))

    # cleanup
    cmd = (executor.get("cleanup_command") or "").strip()
    if cmd:
        steps.append(("cleanup", 0, cmd))

    if not steps:
        return

    psycopg2.extras.execute_values(
        cur,
        "INSERT INTO atomic_steps (atomic_id, phase, step_order, command) VALUES %s",
        [(atomic_id, phase, order, command) for phase, order, command in steps],
    )


def insert_inputs(cur, atomic_id: int, test: dict) -> None:
    """atomic_inputs 삽입."""
    args = test.get("input_arguments") or {}
    if not args:
        return

    rows = []
    for name, meta in args.items():
        if not isinstance(meta, dict):
            continue
        rows.append((
            atomic_id,
            name,
            str(meta.get("type", "")),
            str(meta.get("description", "")),
            str(meta.get("default", "")),
        ))

    if rows:
        psycopg2.extras.execute_values(
            cur,
            "INSERT INTO atomic_inputs (atomic_id, param_name, param_type, description, default_val) VALUES %s",
            rows,
        )


def insert_dependencies(cur, atomic_id: int, test: dict) -> None:
    """atomic_dependencies 삽입."""
    deps = test.get("dependencies") or []
    if not deps:
        return

    rows = [
        (
            atomic_id,
            i,
            str(d.get("description", "")),
            str(d.get("prereq_command", "")),
            str(d.get("get_prereq_command", "")),
        )
        for i, d in enumerate(deps)
    ]

    psycopg2.extras.execute_values(
        cur,
        """INSERT INTO atomic_dependencies
           (atomic_id, dep_order, description, prereq_command, get_prereq_command)
           VALUES %s""",
        rows,
    )


# ── 엔트리포인트 ──────────────────────────────────────────────────────────────

def seed(atomics_dir: Path) -> None:
    target_ids = load_intersection_ids()
    intersection_data = json.loads(INTERSECTION_JSON.read_text(encoding="utf-8"))
    meta_by_id = {t["technique_id"]: t for t in intersection_data["techniques"]}

    conn = psycopg2.connect(**DB_CONFIG)
    conn.autocommit = False

    stats = {"techniques": 0, "atomics": 0, "steps": 0}

    try:
        with conn.cursor() as cur:
            for tid in sorted(target_ids):
                yaml_path = atomics_dir / tid / f"{tid}.yaml"
                if not yaml_path.exists():
                    continue

                try:
                    data = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
                except Exception as e:
                    print(f"  [WARN] YAML 파싱 실패 {tid}: {e}")
                    continue

                # 기법 메타 업데이트
                upsert_technique_meta(cur, tid, meta_by_id.get(tid, {}))
                stats["techniques"] += 1

                for test in data.get("atomic_tests") or []:
                    atomic_id = insert_atomic(cur, tid, test)
                    insert_steps(cur, atomic_id, test)
                    insert_inputs(cur, atomic_id, test)
                    insert_dependencies(cur, atomic_id, test)
                    stats["atomics"] += 1

        conn.commit()
        print(f"완료: 기법 {stats['techniques']}개, atomic {stats['atomics']}개 적재")

    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Atomic Red Team → DB 적재")
    parser.add_argument(
        "--atomics-dir",
        type=Path,
        default=ATOMICS_DEFAULT,
        help=f"atomics 폴더 경로 (기본: {ATOMICS_DEFAULT})",
    )
    args = parser.parse_args()

    if not args.atomics_dir.exists():
        raise SystemExit(f"atomics 폴더를 찾을 수 없음: {args.atomics_dir}")

    if not INTERSECTION_JSON.exists():
        raise SystemExit(f"intersection_techniques.json 없음: {INTERSECTION_JSON}")

    seed(args.atomics_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

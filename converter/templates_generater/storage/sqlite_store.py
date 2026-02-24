"""SQLite를 이용한 템플릿 저장소."""
import json
import sqlite3
from typing import Dict, Any, List, Optional

from config import DB_PATH

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS templates (
    technique_id      TEXT PRIMARY KEY,
    technique_name    TEXT NOT NULL,
    tactic_id         TEXT NOT NULL,
    tactic_name       TEXT NOT NULL,
    platforms         TEXT NOT NULL,
    template_json     TEXT NOT NULL,
    generation_mode   TEXT NOT NULL DEFAULT 'direct_merge',
    atomic_test_count INTEGER DEFAULT 0,
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL
);
"""

CREATE_INDEXES_SQL = [
    "CREATE INDEX IF NOT EXISTS idx_tactic ON templates(tactic_id);",
    "CREATE INDEX IF NOT EXISTS idx_mode ON templates(generation_mode);",
]


class SQLiteStore:
    """템플릿 SQLite 저장소."""

    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        self._init_db()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(CREATE_TABLE_SQL)
            for idx_sql in CREATE_INDEXES_SQL:
                conn.execute(idx_sql)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def upsert_template(self, template: Dict[str, Any]) -> None:
        """템플릿을 저장 (이미 존재하면 업데이트)."""
        tactic = template.get("tactic", {})
        sql = """
        INSERT OR REPLACE INTO templates
            (technique_id, technique_name, tactic_id, tactic_name,
             platforms, template_json, generation_mode,
             atomic_test_count, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        with self._connect() as conn:
            conn.execute(sql, (
                template["technique_id"],
                template["technique_name"],
                tactic.get("id", ""),
                tactic.get("name", ""),
                json.dumps(template.get("platforms", []), ensure_ascii=False),
                json.dumps(template, ensure_ascii=False, indent=2),
                template.get("generation_mode", "direct_merge"),
                len(template.get("atomic_tests", [])),
                template.get("generated_at", ""),
                template.get("generated_at", ""),
            ))

    def get_template(self, technique_id: str) -> Optional[Dict[str, Any]]:
        """기법 ID로 템플릿 조회."""
        sql = "SELECT template_json FROM templates WHERE technique_id = ?"
        with self._connect() as conn:
            row = conn.execute(sql, (technique_id,)).fetchone()
        if row:
            return json.loads(row[0])
        return None

    def list_templates(self) -> List[Dict[str, str]]:
        """모든 템플릿의 요약 목록."""
        sql = """
        SELECT technique_id, technique_name, tactic_id, tactic_name,
               atomic_test_count, generation_mode
        FROM templates ORDER BY tactic_id, technique_id
        """
        with self._connect() as conn:
            rows = conn.execute(sql).fetchall()
        return [
            {
                "technique_id": r[0],
                "technique_name": r[1],
                "tactic_id": r[2],
                "tactic_name": r[3],
                "atomic_test_count": r[4],
                "generation_mode": r[5],
            }
            for r in rows
        ]

    def get_stats(self) -> Dict[str, Any]:
        """DB 통계."""
        with self._connect() as conn:
            total = conn.execute(
                "SELECT COUNT(*) FROM templates"
            ).fetchone()[0]
            by_tactic = conn.execute(
                "SELECT tactic_name, COUNT(*) FROM templates "
                "GROUP BY tactic_name ORDER BY COUNT(*) DESC"
            ).fetchall()
            by_mode = conn.execute(
                "SELECT generation_mode, COUNT(*) FROM templates "
                "GROUP BY generation_mode"
            ).fetchall()
            total_tests = conn.execute(
                "SELECT SUM(atomic_test_count) FROM templates"
            ).fetchone()[0] or 0

        return {
            "total_templates": total,
            "total_atomic_tests": total_tests,
            "by_tactic": {r[0]: r[1] for r in by_tactic},
            "by_mode": {r[0]: r[1] for r in by_mode},
        }

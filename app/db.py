"""PostgreSQL 연결 및 쿼리 헬퍼."""
import json
import uuid
from datetime import datetime
from typing import Any

import psycopg2
import psycopg2.extras

from config import DB_CONFIG


def get_conn():
    return psycopg2.connect(**DB_CONFIG)


# ── 시나리오 ──────────────────────────────────────────────────────────────────

def save_scenario(scenario_json: dict, dsl_yaml: str, playbook_ir: dict) -> str:
    """시나리오 + 스텝 + 플레이북을 DB에 저장. scenario_id 반환."""
    scenario_id = f"scn-{scenario_json.get('scenario_name','').replace(' ','-')[:40]}-{uuid.uuid4().hex[:6]}"
    name        = scenario_json.get("scenario_name", "Unnamed")
    description = scenario_json.get("description", "")
    steps_raw   = scenario_json.get("steps", [])

    conn = get_conn()
    cur  = conn.cursor()
    try:
        # scenarios
        cur.execute("""
            INSERT INTO scenarios
                (id, name, description, objective, severity, scenario_type,
                 environment, sandbox_only, safety_default, dsl_version,
                 raw_json, raw_dsl_yaml, validation_status, created_at, updated_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW(),NOW())
        """, (
            scenario_id, name, description,
            [description],
            "medium", "linear", "docker", True, "risky",
            "scenario-dsl/1.1",
            psycopg2.extras.Json(scenario_json),
            dsl_yaml, "valid",
        ))

        # mitre_techniques에 실제 존재하는 ID 목록 조회 (FK 검증용)
        cur.execute("SELECT id FROM mitre_techniques")
        valid_technique_ids = {row[0] for row in cur.fetchall()}

        # scenario_steps
        for i, step in enumerate(steps_raw, 1):
            tech_raw = step.get("technique", "")
            if isinstance(tech_raw, dict):
                tech_id = tech_raw.get("id", "")
            elif " - " in str(tech_raw):
                tech_id = str(tech_raw).split(" - ")[0].strip()
            else:
                tech_id = str(tech_raw).strip()

            # FK 미존재 시 NULL 저장 (LLM이 비표준 ID 생성하는 경우 대비)
            tech_id = tech_id if tech_id in valid_technique_ids else None

            step_id = f"step-{i:02d}"
            cur.execute("""
                INSERT INTO scenario_steps
                    (id, scenario_id, step_number, name, tactic_id, technique_id,
                     description, target, inputs, safety, on_fail, timeout_sec)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (id, scenario_id) DO NOTHING
            """, (
                step_id, scenario_id, i,
                step.get("name", step.get("tactic", "")),
                None,  # tactic_id – FK 검증 없이 NULL
                tech_id,
                step.get("description", ""),
                "victim",
                psycopg2.extras.Json(step.get("parameters", {})),
                "risky", "continue", 30,
            ))

        # playbooks
        import yaml as _yaml
        playbook_yaml_text = _yaml.dump(playbook_ir, allow_unicode=True, default_flow_style=False)
        cur.execute("""
            INSERT INTO playbooks (scenario_id, dsl_version, raw_yaml, version, created_at)
            VALUES (%s,%s,%s,1,NOW()) RETURNING id
        """, (scenario_id, "scenario-dsl/1.1", playbook_yaml_text))
        playbook_id = cur.fetchone()[0]

        # playbook_steps
        for pb_step in playbook_ir.get("steps", []):
            raw_tid = pb_step.get("technique_id") or ""
            tech_id = raw_tid if raw_tid in valid_technique_ids else None
            cur.execute("""
                INSERT INTO playbook_steps
                    (playbook_id, step_ref, technique_id, command, executor,
                     target, execution_mode, safety, on_fail, timeout_sec, depends_on)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """, (
                playbook_id,
                pb_step.get("step_id", f"step-{pb_step.get('step',0):02d}"),
                tech_id,
                pb_step.get("command", ""),
                pb_step.get("executor", "bash"),
                pb_step.get("target_hint", "victim"),
                "docker",
                pb_step.get("control", {}).get("safety", "risky"),
                pb_step.get("control", {}).get("on_fail", "continue"),
                pb_step.get("control", {}).get("timeout_sec", 30),
                pb_step.get("depends_on", []),
            ))

        conn.commit()
        return scenario_id

    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def list_scenarios(limit: int = 20) -> list[dict]:
    conn = get_conn()
    cur  = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        cur.execute("""
            SELECT id, name, description, severity, safety_default,
                   validation_status, created_at
            FROM scenarios
            ORDER BY created_at DESC LIMIT %s
        """, (limit,))
        rows = cur.fetchall()
        return [dict(r) for r in rows]
    finally:
        cur.close()
        conn.close()


def get_scenario(scenario_id: str) -> dict | None:
    conn = get_conn()
    cur  = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        cur.execute("SELECT * FROM scenarios WHERE id=%s", (scenario_id,))
        row = cur.fetchone()
        if not row:
            return None
        result = dict(row)

        cur.execute("""
            SELECT * FROM scenario_steps WHERE scenario_id=%s ORDER BY step_number
        """, (scenario_id,))
        result["steps"] = [dict(r) for r in cur.fetchall()]

        cur.execute("""
            SELECT id FROM playbooks WHERE scenario_id=%s ORDER BY created_at DESC LIMIT 1
        """, (scenario_id,))
        pb_row = cur.fetchone()
        result["playbook_id"] = pb_row["id"] if pb_row else None

        return result
    finally:
        cur.close()
        conn.close()


# ── 시뮬레이션 실행 ───────────────────────────────────────────────────────────

def create_run(scenario_id: str, playbook_id: int) -> str:
    """simulation_runs 레코드 생성, run_id(UUID) 반환."""
    conn = get_conn()
    cur  = conn.cursor()
    try:
        cur.execute("""
            INSERT INTO simulation_runs
                (scenario_id, playbook_id, status, environment, triggered_by, started_at)
            VALUES (%s,%s,%s,%s,%s,NOW()) RETURNING id
        """, (
            scenario_id, playbook_id, "running",
            psycopg2.extras.Json({"mode": "local_demo"}),
            "dashboard",
        ))
        run_id = str(cur.fetchone()[0])
        conn.commit()
        return run_id
    finally:
        cur.close()
        conn.close()


def save_step_result(run_id: str, step_ref: str, technique_id: str | None,
                     command: str, executor: str, status: str,
                     exit_code: int | None, stdout: str, stderr: str,
                     safety: str, duration_ms: int) -> None:
    conn = get_conn()
    cur  = conn.cursor()
    try:
        cur.execute("""
            INSERT INTO simulation_step_results
                (run_id, step_ref, technique_id, command, executor,
                 status, exit_code, stdout, stderr, safety,
                 started_at, finished_at, duration_ms)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW(),NOW(),%s)
        """, (
            run_id, step_ref, technique_id or None,
            command, executor, status, exit_code,
            stdout[:4096], stderr[:2048], safety, duration_ms,
        ))
        conn.commit()
    finally:
        cur.close()
        conn.close()


def finish_run(run_id: str, summary: dict) -> None:
    conn = get_conn()
    cur  = conn.cursor()
    try:
        cur.execute("""
            UPDATE simulation_runs
            SET status='completed', finished_at=NOW(), summary=%s
            WHERE id=%s
        """, (psycopg2.extras.Json(summary), run_id))
        conn.commit()
    finally:
        cur.close()
        conn.close()


def get_run(run_id: str) -> dict | None:
    conn = get_conn()
    cur  = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        cur.execute("SELECT * FROM simulation_runs WHERE id=%s", (run_id,))
        row = cur.fetchone()
        if not row:
            return None
        result = dict(row)
        cur.execute("""
            SELECT * FROM simulation_step_results WHERE run_id=%s ORDER BY id
        """, (run_id,))
        result["step_results"] = [dict(r) for r in cur.fetchall()]
        return result
    finally:
        cur.close()
        conn.close()


def get_latest_playbook_id(scenario_id: str) -> int | None:
    conn = get_conn()
    cur  = conn.cursor()
    try:
        cur.execute("""
            SELECT id FROM playbooks WHERE scenario_id=%s
            ORDER BY created_at DESC LIMIT 1
        """, (scenario_id,))
        row = cur.fetchone()
        return row[0] if row else None
    finally:
        cur.close()
        conn.close()


def list_runs(limit: int = 20) -> list[dict]:
    conn = get_conn()
    cur  = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        cur.execute("""
            SELECT r.id, r.scenario_id, s.name as scenario_name,
                   r.status, r.started_at, r.finished_at, r.summary
            FROM simulation_runs r
            LEFT JOIN scenarios s ON s.id = r.scenario_id
            ORDER BY r.started_at DESC LIMIT %s
        """, (limit,))
        return [dict(r) for r in cur.fetchall()]
    finally:
        cur.close()
        conn.close()

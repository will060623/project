"""PostgreSQL 연결 및 쿼리 헬퍼."""

import uuid

import psycopg2
import psycopg2.extras
import yaml
from config import DB_CONFIG
from psycopg2 import errorcodes


def get_conn():
    return psycopg2.connect(**DB_CONFIG)


# ── 시나리오 ──────────────────────────────────────────────────────────────────


def save_scenario(scenario_json: dict, dsl_yaml: str, playbook_ir: dict) -> str:
    """시나리오 + 스텝 + 플레이북을 DB에 저장. scenario_id 반환."""
    scenario_id = (
        f"scn-{scenario_json.get('scenario_name','').replace(' ','-')[:40]}-{uuid.uuid4().hex[:6]}"
    )
    name = scenario_json.get("scenario_name", "Unnamed")
    description = scenario_json.get("description", "")
    steps_raw = scenario_json.get("steps", [])

    conn = get_conn()
    cur = conn.cursor()
    try:
        # scenarios
        cur.execute(
            """
            INSERT INTO scenarios
                (id, name, description, objective, severity, scenario_type,
                 environment, sandbox_only, safety_default, dsl_version,
                 raw_json, raw_dsl_yaml, validation_status, created_at, updated_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW(),NOW())
        """,
            (
                scenario_id,
                name,
                description,
                [description],
                "medium",
                "linear",
                "docker",
                True,
                "risky",
                "scenario-dsl/1.1",
                psycopg2.extras.Json(scenario_json),
                dsl_yaml,
                "valid",
            ),
        )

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
            cur.execute(
                """
                INSERT INTO scenario_steps
                    (id, scenario_id, step_number, name, tactic_id, technique_id,
                     description, target, inputs, safety, on_fail, timeout_sec)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (id, scenario_id) DO NOTHING
            """,
                (
                    step_id,
                    scenario_id,
                    i,
                    step.get("name", step.get("tactic", "")),
                    None,  # tactic_id – FK 검증 없이 NULL
                    tech_id,
                    step.get("description", ""),
                    "victim",
                    psycopg2.extras.Json(step.get("parameters", {})),
                    "risky",
                    "continue",
                    30,
                ),
            )

        # playbooks
        import yaml as _yaml

        playbook_yaml_text = _yaml.dump(playbook_ir, allow_unicode=True, default_flow_style=False)
        cur.execute(
            """
            INSERT INTO playbooks (scenario_id, dsl_version, raw_yaml, raw_ir_json, version, created_at)
            VALUES (%s,%s,%s,%s,1,NOW()) RETURNING id
        """,
            (
                scenario_id,
                "scenario-dsl/1.1",
                playbook_yaml_text,
                psycopg2.extras.Json(playbook_ir),
            ),
        )
        playbook_id = cur.fetchone()[0]

        # playbook_steps
        for pb_step in playbook_ir.get("steps", []):
            raw_tid = pb_step.get("technique_id") or ""
            tech_id = raw_tid if raw_tid in valid_technique_ids else None
            cur.execute(
                """
                INSERT INTO playbook_steps
                    (playbook_id, step_ref, technique_id, command, executor,
                     target, execution_mode, safety, on_fail, timeout_sec, depends_on)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """,
                (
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
                ),
            )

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
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        cur.execute(
            """
            SELECT id, name, description, severity, safety_default,
                   validation_status, created_at
            FROM scenarios
            ORDER BY created_at DESC LIMIT %s
        """,
            (limit,),
        )
        rows = cur.fetchall()
        return [dict(r) for r in rows]
    finally:
        cur.close()
        conn.close()


def get_scenario(scenario_id: str) -> dict | None:
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        cur.execute("SELECT * FROM scenarios WHERE id=%s", (scenario_id,))
        row = cur.fetchone()
        if not row:
            return None
        result = dict(row)

        cur.execute(
            """
            SELECT * FROM scenario_steps WHERE scenario_id=%s ORDER BY step_number
        """,
            (scenario_id,),
        )
        result["steps"] = [dict(r) for r in cur.fetchall()]

        cur.execute(
            """
            SELECT id FROM playbooks WHERE scenario_id=%s ORDER BY created_at DESC LIMIT 1
        """,
            (scenario_id,),
        )
        pb_row = cur.fetchone()
        result["playbook_id"] = pb_row["id"] if pb_row else None

        return result
    finally:
        cur.close()
        conn.close()


# ── 시뮬레이션 실행 ───────────────────────────────────────────────────────────


def create_run(
    scenario_id: str,
    playbook_id: int,
    *,
    status: str = "pending",
    environment: dict | None = None,
    triggered_by: str = "dashboard",
) -> str:
    """simulation_runs 레코드 생성, run_id(UUID) 반환."""
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            INSERT INTO simulation_runs
                (scenario_id, playbook_id, status, environment, triggered_by, started_at)
            VALUES (%s,%s,%s,%s,%s,NOW()) RETURNING id
        """,
            (
                scenario_id,
                playbook_id,
                status,
                psycopg2.extras.Json(environment or {}),
                triggered_by,
            ),
        )
        run_id = str(cur.fetchone()[0])
        conn.commit()
        return run_id
    finally:
        cur.close()
        conn.close()


def save_step_result(
    run_id: str,
    step_ref: str,
    technique_id: str | None,
    command: str,
    executor: str,
    status: str,
    exit_code: int | None,
    stdout: str,
    stderr: str,
    safety: str,
    duration_ms: int,
) -> None:
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            INSERT INTO simulation_step_results
                (run_id, step_ref, technique_id, command, executor,
                 status, exit_code, stdout, stderr, safety,
                 started_at, finished_at, duration_ms)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW(),NOW(),%s)
        """,
            (
                run_id,
                step_ref,
                technique_id or None,
                command,
                executor,
                status,
                exit_code,
                stdout[:4096],
                stderr[:2048],
                safety,
                duration_ms,
            ),
        )
        conn.commit()
    finally:
        cur.close()
        conn.close()


def mark_run_running(run_id: str) -> None:
    """run 상태를 running으로 전환."""
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            UPDATE simulation_runs
            SET status='running', error_message=NULL
            WHERE id=%s
        """,
            (run_id,),
        )
        conn.commit()
    finally:
        cur.close()
        conn.close()


def finish_run(run_id: str, summary: dict) -> None:
    """run 상태를 completed로 전환."""
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            UPDATE simulation_runs
            SET status='completed', finished_at=NOW(), summary=%s, error_message=NULL
            WHERE id=%s
        """,
            (psycopg2.extras.Json(summary), run_id),
        )
        conn.commit()
    finally:
        cur.close()
        conn.close()


def fail_run(run_id: str, error_message: str, summary: dict | None = None) -> None:
    """run 상태를 failed로 전환."""
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            UPDATE simulation_runs
            SET status='failed',
                finished_at=NOW(),
                summary=%s,
                error_message=%s
            WHERE id=%s
            """,
            (
                psycopg2.extras.Json(summary or {}),
                error_message[:2000],
                run_id,
            ),
        )
        conn.commit()
    finally:
        cur.close()
        conn.close()


def get_run(run_id: str) -> dict | None:
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        cur.execute("SELECT * FROM simulation_runs WHERE id=%s", (run_id,))
        row = cur.fetchone()
        if not row:
            return None
        result = dict(row)
        try:
            cur.execute(
                """
                SELECT * FROM simulation_step_results WHERE run_id=%s ORDER BY id
                """,
                (run_id,),
            )
            result["step_results"] = [dict(r) for r in cur.fetchall()]
        except psycopg2.Error as exc:
            # 오류 주입/마이그레이션 누락 상황에서도 run 메타데이터 조회는 가능해야 한다.
            if exc.pgcode == errorcodes.UNDEFINED_TABLE:
                conn.rollback()
                result["step_results"] = []
            else:
                raise
        return result
    finally:
        cur.close()
        conn.close()


def get_latest_playbook_id(scenario_id: str) -> int | None:
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT id FROM playbooks WHERE scenario_id=%s
            ORDER BY created_at DESC LIMIT 1
        """,
            (scenario_id,),
        )
        row = cur.fetchone()
        return row[0] if row else None
    finally:
        cur.close()
        conn.close()


def get_playbook_ir(playbook_id: int) -> dict | None:
    """playbook 스냅샷(JSON)을 조회한다. 없으면 YAML을 파싱해 복구한다."""
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        cur.execute(
            """
            SELECT raw_ir_json, raw_yaml
            FROM playbooks
            WHERE id=%s
        """,
            (playbook_id,),
        )
        row = cur.fetchone()
        if not row:
            return None

        raw_ir = row.get("raw_ir_json")
        if isinstance(raw_ir, dict) and raw_ir:
            return raw_ir

        raw_yaml = row.get("raw_yaml")
        if not raw_yaml:
            return None
        parsed = yaml.safe_load(raw_yaml)
        return parsed if isinstance(parsed, dict) else None
    finally:
        cur.close()
        conn.close()


def list_runs(limit: int = 20) -> list[dict]:
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        cur.execute(
            """
            SELECT r.id, r.scenario_id, s.name as scenario_name,
                   r.status, r.started_at, r.finished_at, r.summary, r.error_message
            FROM simulation_runs r
            LEFT JOIN scenarios s ON s.id = r.scenario_id
            ORDER BY r.started_at DESC LIMIT %s
        """,
            (limit,),
        )
        return [dict(r) for r in cur.fetchall()]
    finally:
        cur.close()
        conn.close()


def list_runs_page(
    *,
    status: str | None = None,
    offset: int = 0,
    limit: int = 20,
) -> tuple[list[dict], int]:
    """대시보드 목록용 run 페이지 조회."""
    normalized_status = str(status or "").strip().lower() or None
    offset = max(int(offset), 0)
    limit = max(1, min(int(limit), 200))

    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        cur.execute(
            """
            SELECT COUNT(*) AS total
            FROM simulation_runs r
            WHERE (%s IS NULL OR LOWER(r.status) = %s)
            """,
            (normalized_status, normalized_status),
        )
        total = int(cur.fetchone()["total"])

        try:
            cur.execute(
                """
                SELECT
                    r.id,
                    r.scenario_id,
                    s.name AS scenario_name,
                    r.status,
                    r.started_at,
                    r.finished_at,
                    r.summary,
                    r.error_message,
                    COALESCE(sr.step_count, 0) AS step_count
                FROM simulation_runs r
                LEFT JOIN scenarios s
                    ON s.id = r.scenario_id
                LEFT JOIN (
                    SELECT run_id, COUNT(*)::INT AS step_count
                    FROM simulation_step_results
                    GROUP BY run_id
                ) sr
                    ON sr.run_id = r.id
                WHERE (%s IS NULL OR LOWER(r.status) = %s)
                ORDER BY r.started_at DESC
                OFFSET %s
                LIMIT %s
                """,
                (normalized_status, normalized_status, offset, limit),
            )
            rows = [dict(r) for r in cur.fetchall()]
        except psycopg2.Error as exc:
            # 오류 주입/마이그레이션 누락 환경에서는 step_count 없이 폴백한다.
            if exc.pgcode != errorcodes.UNDEFINED_TABLE:
                raise
            conn.rollback()
            cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
            cur.execute(
                """
                SELECT
                    r.id,
                    r.scenario_id,
                    s.name AS scenario_name,
                    r.status,
                    r.started_at,
                    r.finished_at,
                    r.summary,
                    r.error_message
                FROM simulation_runs r
                LEFT JOIN scenarios s
                    ON s.id = r.scenario_id
                WHERE (%s IS NULL OR LOWER(r.status) = %s)
                ORDER BY r.started_at DESC
                OFFSET %s
                LIMIT %s
                """,
                (normalized_status, normalized_status, offset, limit),
            )
            rows = [dict(r) for r in cur.fetchall()]
            for row in rows:
                row["step_count"] = 0

        return rows, total
    finally:
        cur.close()
        conn.close()


def cancel_run(run_id: str) -> bool:
    """pending/running 실행을 cancelled로 전환한다."""
    conn = get_conn()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            UPDATE simulation_runs
            SET status='cancelled',
                finished_at=NOW(),
                error_message='cancelled by dashboard'
            WHERE id=%s
              AND status IN ('pending', 'queued', 'running')
            RETURNING id
            """,
            (run_id,),
        )
        row = cur.fetchone()
        conn.commit()
        return row is not None
    finally:
        cur.close()
        conn.close()


def list_playbooks(limit: int = 200) -> list[dict]:
    """대시보드용 플레이북 목록."""
    limit = max(1, min(int(limit), 500))
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        cur.execute(
            """
            SELECT
                p.id,
                p.scenario_id,
                s.name AS scenario_name,
                p.created_at,
                CASE
                    WHEN p.raw_ir_json ? 'steps'
                    THEN jsonb_array_length(p.raw_ir_json -> 'steps')
                    ELSE 0
                END AS step_count
            FROM playbooks p
            LEFT JOIN scenarios s
                ON s.id = p.scenario_id
            ORDER BY p.created_at DESC
            LIMIT %s
            """,
            (limit,),
        )
        return [dict(r) for r in cur.fetchall()]
    finally:
        cur.close()
        conn.close()


def get_playbook_meta(playbook_id: int) -> dict | None:
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        cur.execute(
            """
            SELECT p.id, p.scenario_id, s.name AS scenario_name, p.created_at
            FROM playbooks p
            LEFT JOIN scenarios s
                ON s.id = p.scenario_id
            WHERE p.id = %s
            """,
            (playbook_id,),
        )
        row = cur.fetchone()
        return dict(row) if row else None
    finally:
        cur.close()
        conn.close()

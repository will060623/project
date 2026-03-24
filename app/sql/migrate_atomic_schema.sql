-- ============================================================
-- Migration: Atomic Red Team 기반 기법 시퀀스 스키마 확장
-- ============================================================

-- 1. mitre_techniques 컬럼 확장
ALTER TABLE mitre_techniques
    ADD COLUMN IF NOT EXISTS tactics         TEXT[],
    ADD COLUMN IF NOT EXISTS platforms       TEXT[],
    ADD COLUMN IF NOT EXISTS is_subtechnique BOOLEAN DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS description     TEXT,
    ADD COLUMN IF NOT EXISTS url             TEXT;

-- 2. Atomic 테스트 케이스 (YAML atomic_tests 1개 = 1행)
CREATE TABLE IF NOT EXISTS technique_atomics (
    id                 SERIAL PRIMARY KEY,
    technique_id       TEXT    NOT NULL REFERENCES mitre_techniques(id),
    atomic_guid        UUID,
    atomic_name        TEXT    NOT NULL,
    description        TEXT,
    platforms          TEXT[],
    executor_type      TEXT,               -- bash / powershell / command_prompt / sh 등
    elevation_required BOOLEAN DEFAULT FALSE,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_technique_atomics_technique_id
    ON technique_atomics(technique_id);

-- 3. 실행 단계 시퀀스 (pre / execute / cleanup)
CREATE TABLE IF NOT EXISTS atomic_steps (
    id          SERIAL PRIMARY KEY,
    atomic_id   INTEGER NOT NULL REFERENCES technique_atomics(id) ON DELETE CASCADE,
    phase       TEXT    NOT NULL CHECK (phase IN ('pre', 'execute', 'cleanup')),
    step_order  INTEGER NOT NULL,
    command     TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_atomic_steps_atomic_id
    ON atomic_steps(atomic_id);

-- 4. 인풋 파라미터
CREATE TABLE IF NOT EXISTS atomic_inputs (
    id          SERIAL PRIMARY KEY,
    atomic_id   INTEGER NOT NULL REFERENCES technique_atomics(id) ON DELETE CASCADE,
    param_name  TEXT    NOT NULL,
    param_type  TEXT,                      -- string / url / path / integer / float
    description TEXT,
    default_val TEXT
);

-- 5. 사전 의존성 (prereq)
CREATE TABLE IF NOT EXISTS atomic_dependencies (
    id                 SERIAL PRIMARY KEY,
    atomic_id          INTEGER NOT NULL REFERENCES technique_atomics(id) ON DELETE CASCADE,
    dep_order          INTEGER NOT NULL DEFAULT 0,
    description        TEXT,
    prereq_command     TEXT,               -- 조건 확인 명령어
    get_prereq_command TEXT                -- 조건 충족 명령어
);

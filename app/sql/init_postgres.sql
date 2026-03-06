-- Attack Simulator app DB schema bootstrap
-- Safe to re-run (IF NOT EXISTS, upsert-friendly)

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS mitre_techniques (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS scenarios (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    objective TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    severity TEXT NOT NULL DEFAULT 'medium',
    scenario_type TEXT NOT NULL DEFAULT 'linear',
    environment TEXT NOT NULL DEFAULT 'docker',
    sandbox_only BOOLEAN NOT NULL DEFAULT TRUE,
    safety_default TEXT NOT NULL DEFAULT 'risky',
    dsl_version TEXT NOT NULL DEFAULT 'scenario-dsl/1.1',
    raw_json JSONB NOT NULL DEFAULT '{}'::JSONB,
    raw_dsl_yaml TEXT NOT NULL DEFAULT '',
    validation_status TEXT NOT NULL DEFAULT 'valid',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS scenario_steps (
    id TEXT NOT NULL,
    scenario_id TEXT NOT NULL REFERENCES scenarios(id) ON DELETE CASCADE,
    step_number INTEGER NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    tactic_id TEXT NULL,
    technique_id TEXT NULL REFERENCES mitre_techniques(id),
    description TEXT NOT NULL DEFAULT '',
    target TEXT NOT NULL DEFAULT 'victim',
    inputs JSONB NOT NULL DEFAULT '{}'::JSONB,
    safety TEXT NOT NULL DEFAULT 'risky',
    on_fail TEXT NOT NULL DEFAULT 'continue',
    timeout_sec INTEGER NOT NULL DEFAULT 30,
    PRIMARY KEY (id, scenario_id)
);

CREATE TABLE IF NOT EXISTS playbooks (
    id BIGSERIAL PRIMARY KEY,
    scenario_id TEXT NOT NULL REFERENCES scenarios(id) ON DELETE CASCADE,
    dsl_version TEXT NOT NULL DEFAULT 'scenario-dsl/1.1',
    raw_yaml TEXT NOT NULL,
    raw_ir_json JSONB NOT NULL DEFAULT '{}'::JSONB,
    version INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE playbooks
    ADD COLUMN IF NOT EXISTS raw_ir_json JSONB NOT NULL DEFAULT '{}'::JSONB;

CREATE TABLE IF NOT EXISTS playbook_steps (
    id BIGSERIAL PRIMARY KEY,
    playbook_id BIGINT NOT NULL REFERENCES playbooks(id) ON DELETE CASCADE,
    step_ref TEXT NOT NULL,
    technique_id TEXT NULL REFERENCES mitre_techniques(id),
    command TEXT NOT NULL DEFAULT '',
    executor TEXT NOT NULL DEFAULT 'bash',
    target TEXT NOT NULL DEFAULT 'victim',
    execution_mode TEXT NOT NULL DEFAULT 'docker',
    safety TEXT NOT NULL DEFAULT 'risky',
    on_fail TEXT NOT NULL DEFAULT 'continue',
    timeout_sec INTEGER NOT NULL DEFAULT 30,
    depends_on JSONB NOT NULL DEFAULT '[]'::JSONB
);

CREATE TABLE IF NOT EXISTS simulation_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    scenario_id TEXT NULL REFERENCES scenarios(id) ON DELETE SET NULL,
    playbook_id BIGINT NULL REFERENCES playbooks(id) ON DELETE SET NULL,
    status TEXT NOT NULL DEFAULT 'running',
    environment JSONB NOT NULL DEFAULT '{}'::JSONB,
    triggered_by TEXT NOT NULL DEFAULT 'dashboard',
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ NULL,
    summary JSONB NOT NULL DEFAULT '{}'::JSONB,
    error_message TEXT NULL
);

ALTER TABLE simulation_runs
    ADD COLUMN IF NOT EXISTS error_message TEXT NULL;

CREATE TABLE IF NOT EXISTS simulation_step_results (
    id BIGSERIAL PRIMARY KEY,
    run_id UUID NOT NULL REFERENCES simulation_runs(id) ON DELETE CASCADE,
    step_ref TEXT NOT NULL,
    technique_id TEXT NULL REFERENCES mitre_techniques(id),
    command TEXT NOT NULL DEFAULT '',
    executor TEXT NOT NULL DEFAULT 'bash',
    status TEXT NOT NULL DEFAULT 'failure',
    exit_code INTEGER NULL,
    stdout TEXT NOT NULL DEFAULT '',
    stderr TEXT NOT NULL DEFAULT '',
    safety TEXT NOT NULL DEFAULT 'risky',
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    duration_ms INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_scenarios_created_at
    ON scenarios (created_at DESC);

CREATE INDEX IF NOT EXISTS idx_scenario_steps_lookup
    ON scenario_steps (scenario_id, step_number);

CREATE INDEX IF NOT EXISTS idx_playbooks_scenario_created
    ON playbooks (scenario_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_playbook_steps_playbook
    ON playbook_steps (playbook_id, id);

CREATE INDEX IF NOT EXISTS idx_sim_runs_started
    ON simulation_runs (started_at DESC);

CREATE INDEX IF NOT EXISTS idx_sim_step_results_run
    ON simulation_step_results (run_id, id);

-- Grain: one row per stage execution. `run all` shares one run_id across its stages.
-- A row left as 'running' means the process was killed before it could record an outcome.
CREATE TABLE IF NOT EXISTS meta.pipeline_runs (
    run_id      VARCHAR NOT NULL,
    stage       VARCHAR NOT NULL,
    started_at  TIMESTAMPTZ NOT NULL,
    finished_at TIMESTAMPTZ,
    status      VARCHAR NOT NULL CHECK (status IN ('running', 'succeeded', 'failed')),
    error       VARCHAR,
    PRIMARY KEY (run_id, stage)
);

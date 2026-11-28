-- Written by: jobs. One row per piece of work: start a run, or continue it after its
-- answers arrived (M18). Workers claim with FOR UPDATE SKIP LOCKED and hold a lease (S2, M14).
CREATE TABLE jobs (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id           uuid NOT NULL REFERENCES runs (id),
    event_id         uuid UNIQUE REFERENCES events (id),
    team             text NOT NULL,
    requester        text,
    kind             text NOT NULL CHECK (kind IN ('start', 'continue')),
    status           text NOT NULL DEFAULT 'queued'
                     CHECK (status IN ('queued', 'running', 'done', 'failed')),
    attempts         integer NOT NULL DEFAULT 0,
    available_at     timestamptz NOT NULL DEFAULT now(),
    lease_owner      text,
    lease_expires_at timestamptz,
    last_error       text,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX jobs_queued ON jobs (available_at, id) WHERE status = 'queued';
CREATE INDEX jobs_leases ON jobs (lease_expires_at) WHERE status = 'running';
CREATE INDEX jobs_run ON jobs (run_id);

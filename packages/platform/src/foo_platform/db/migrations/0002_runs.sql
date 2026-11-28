-- Written by: runs. One row per run, overwritten at each save (M14). Its history is the
-- audit log, not older copies of this row (S3).
CREATE TABLE runs (
    id             uuid PRIMARY KEY,
    event_id       uuid NOT NULL REFERENCES events (id),
    team           text NOT NULL,
    requester      text,
    agent          text NOT NULL,
    spec_version   text NOT NULL,
    status         text NOT NULL DEFAULT 'queued'
                   CHECK (status IN ('queued', 'running', 'waiting', 'done', 'failed')),
    -- Pydantic AI's Conversation as JSON: messages, usage so far, the calls it waits on.
    conversation   jsonb,
    -- Answers to the calls it waits on, keyed by tool call ID, until all have one.
    answers        jsonb NOT NULL DEFAULT '{}',
    -- Time spent running, summed over continuations, for the time limit (M17).
    active_seconds double precision NOT NULL DEFAULT 0,
    reply_to       jsonb,
    error          jsonb,
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX runs_requester ON runs (requester, created_at);

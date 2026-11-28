-- Written by: audit (tool_gateway writes its tool-call entries through audit's writer).
-- Append-only, one row per thing that happened (S3). The body follows a versioned schema.
CREATE TABLE audit_log (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id         uuid NOT NULL REFERENCES runs (id),
    team           text NOT NULL,
    requester      text,
    agent          text NOT NULL,
    kind           text NOT NULL,
    schema_version smallint NOT NULL,
    step           integer,
    tool           text,
    tool_call_id   text,
    -- Set only on the tool-call entry of a write that succeeded (M15).
    write_key      text,
    trace_id       text,
    body           jsonb NOT NULL DEFAULT '{}',
    created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX audit_log_run ON audit_log (run_id, id);
-- The repeat check: a write already made in this run is found by its key (M15).
CREATE UNIQUE INDEX audit_log_write_key ON audit_log (run_id, write_key)
    WHERE write_key IS NOT NULL;

CREATE FUNCTION audit_log_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only';
END
$$;
CREATE TRIGGER audit_log_append_only BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_log_append_only();

-- Written by: events. One row per accepted event, the v1 envelope (ARCHITECTURE.md#events).
-- The unique dedup_key drops a second copy of the same source event (M15, M19).
CREATE TABLE events (
    id          uuid PRIMARY KEY,
    version     smallint NOT NULL CHECK (version = 1),
    source      text NOT NULL CHECK (source IN ('mattermost', 'schedule')),
    kind        text NOT NULL CHECK (kind IN ('message', 'approval')),
    dedup_key   text NOT NULL UNIQUE,
    occurred_at timestamptz NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    agent       text NOT NULL,
    team        text NOT NULL,
    requester   text,
    reply_to    jsonb,
    payload     jsonb NOT NULL DEFAULT '{}'
);

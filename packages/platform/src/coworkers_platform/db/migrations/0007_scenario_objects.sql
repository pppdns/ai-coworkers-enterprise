-- D19 (MS4): the scenario seed's ledger, its marker. One row per object it wrote or adopted:
-- which scenario and key, the system, and the object's ref there (a ticket number, a post or
-- page ID). Written only by the bootstrap's scenarios part; eval tooling reads it.
CREATE TABLE scenario_objects (
    scenario   text NOT NULL,
    key        text NOT NULL,
    system     text NOT NULL CHECK (system IN ('redmine', 'gitea', 'bookstack', 'mattermost')),
    ref        text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (scenario, key)
);

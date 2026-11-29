-- M44 (MS4): each run also records the requester's own team, which differs from the run's
-- team (the agent's owner) when someone outside it asks, as company-wide agents expect.
-- NULL when there's no requester or they're in no team. Existing rows keep NULL.
ALTER TABLE runs ADD COLUMN requester_team text;

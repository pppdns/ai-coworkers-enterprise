-- Written by: events. R10: an event's source is the chat connector's name (or `schedule`), so a
-- new chat connector needs no migration. Rows already there (`mattermost`) pass the new check.
ALTER TABLE events DROP CONSTRAINT events_source_check;
ALTER TABLE events ADD CONSTRAINT events_source_check CHECK (source ~ '^[a-z][a-z0-9_]*$');

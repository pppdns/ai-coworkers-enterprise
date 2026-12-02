-- Written by: connectors (the bootstrap's bot accounts, D40).
-- The bots whose own accounts the platform made in each connector's tool (BOT_GROUPS). A bot
-- dropped from the setting is still here, so the next start can take its groups away and
-- disable it; nothing else the tool holds is ever touched.
CREATE TABLE bot_accounts (
    connector  text NOT NULL,
    bot        text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (connector, bot)
);

-- Written by: connectors (the bootstrap's bot accounts, D40).
-- The bots whose own accounts the platform made in each connector's tool (BOT_GROUPS), with the
-- account's id there. A run nobody asked for acts only as this account, and the bootstrap
-- touches no other: one someone else made, even with the bot's login or email, is never the
-- bot's. A bot dropped from the setting stays here, so the next start can take its groups away
-- and disable it.
CREATE TABLE bot_accounts (
    connector  text NOT NULL,
    bot        text NOT NULL,
    account    text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (connector, bot)
);

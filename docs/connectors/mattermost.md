# Mattermost (chat)

The chat connector: people reach the agents here, each agent has its own bot ([H3](../ASSUMPTIONS.md#high-confidence)), and approvals are buttons on its posts ([M10](../ASSUMPTIONS.md#identity-and-policy)). Platform admins sign in to the web console through it ([D41](../ASSUMPTIONS.md#decided)). At most one chat connector is on ([D30](../ASSUMPTIONS.md#decided)). Code: `connectors/mattermost/` in the core package.

## Accounts

- **The tool's admin** (`ADMIN_LOGIN`, `ADMIN_PASSWORD`): a system admin who signs in with a password (no SSO-only or MFA account). Only the bootstrap uses it.
- **The reader bot** (`ACCOUNT_LOGIN`, default `coworkers`): a bot with the system admin role. The Mattermost MCP server reads with it:
  - it checks the requester's channel membership;
  - for a search, it makes a short-lived access token of the requester's and revokes it after;
  - it looks up people's emails, to find their accounts in the other tools.
- **One bot per agent that's on,** named by the agent's spec (`help-bot`, `triage-bot`, `deal-bot`). The api listens as each bot and the worker posts as it.

## What the bootstrap creates or changes

As the tool's admin, on a start that needs it:
1. **Mattermost's settings,** in System Console → Environment, through the API:
   - turns on `EnableBotAccountCreation` and `EnableUserAccessTokens`;
   - adds the host of `ACTIONS_URL` (not its port) to `AllowedUntrustedInternalConnections`, keeping the hosts already there;
   - with the web console on (`COWORKERS_CONSOLE_URL`), turns on `EnableOAuthServiceProvider` (System Console → Integrations → Integration Management).

   If your config is read-only or set by environment variables, set these yourself first.
2. **The reader bot:** found (re-enabled if deactivated) or created, given the system admin role, and a new token. It's refused if `ACCOUNT_LOGIN` is a person's account.
3. **Each agent's bot:** found or created, with a new token.
   - A **new** bot joins the team in `TEAM`, then the channel `team-<owning team>` if it exists. A company-wide agent's bot joins no channel.
   - An existing bot is never added back to `team-<owning team>`, so removing it from there is how a team opts out ([H3](../ASSUMPTIONS.md#high-confidence)).
   - Every start with the admin login set, each bot that's on joins the channels `BOT_CHANNELS` names for it and isn't in yet, and the team first if it was taken out. A channel that doesn't exist, or a bot no enabled agent has, is skipped with a warning. To take a bot out of one of these channels, take the channel out of the setting first. A private channel here is the operator's choice to let the bot in ([D25](../ASSUMPTIONS.md#decided)): its answers there are private ones.
4. **The key that signs approval buttons,** made once and kept in the secrets store.
5. **With the web console on:** the OAuth app *Coworkers console*, registered once as trusted (Mattermost asks no consent on a server-side sign-in; its web app may still show *Allow* once right after a person logs in to Mattermost), with the callback `<COWORKERS_CONSOLE_URL>/console/auth/callback`. Its ID and secret go to the secrets store. A later start adds the callback if the console's URL changed, and registers the app again if it was deleted. Another platform database (a test run, a second checkout) registers an app of its own; delete those you don't use in Integrations → OAuth 2.0 Applications.

   Registering it needs the `manage_oauth` permission, which the system admin role lacks in some 11.x releases before 11.5.2: upgrade, or run `mmctl permissions add system_admin manage_oauth`. The bootstrap's log says so.

Later starts keep every token that works. Admin login is needed again only for a new agent's bot, a token that stopped working, or the console's OAuth app.

## Settings

| Setting | |
|---|---|
| `COWORKERS_MATTERMOST__ENABLED` | `true` to turn it on |
| `__URL` | where the platform reaches Mattermost; its WebSocket is `ws(s)://` on the same host |
| `__PUBLIC_URL` | where people do, for permalinks |
| `__TEAM` | **required:** the team bots join; it must exist |
| `__ACTIONS_URL` | the API's approval callback as Mattermost's server reaches it, `…/mattermost/actions`; without it, approvals can't be asked |
| `__ACCOUNT_LOGIN` | the reader bot (default `coworkers`) |
| `__BOT_CHANNELS` | more channels each bot is kept in, as JSON from bot to channel names, such as `{"help-bot": ["help-it"]}`; default none |
| `__ADMIN_LOGIN`, `__ADMIN_PASSWORD` | in `.env`; the bootstrap's only |

The web console's own setting, `COWORKERS_CONSOLE_URL` ([deploy](../../deploy/README.md#reach-it)), also turns on step 5. Its sign-in goes to `__PUBLIC_URL` (else `__URL`) in the browser, and exchanges the code at `__URL`.

## Known limits

- **Emails are trusted as Mattermost holds them.** A person's Mattermost email finds their account in the other tools, so anyone who can change their own Mattermost email could point it at someone else's account. Refusing unverified emails is open ([D38](../ASSUMPTIONS.md#decided), [R11](../MILESTONES.md#r11-identity-mapping-and-the-directory)).
- **Channel names come from the development seed.** Team channels are named `team-<team id>`, with the built-in agents' team ids.
- **No plugins.** The Mattermost Agents plugin isn't used ([D15](../ASSUMPTIONS.md#decided)).

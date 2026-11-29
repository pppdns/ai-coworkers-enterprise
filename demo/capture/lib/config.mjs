// Where the stack's systems are and how the seeded people sign in (README.md, "Systems and logins").
// These are the seed's published test logins for the local stack, not secrets.

export const URLS = {
  mattermost: process.env.DEMO_MATTERMOST_URL ?? "http://localhost:8065",
  redmine: process.env.DEMO_REDMINE_URL ?? "http://localhost:3080",
  gitea: process.env.DEMO_GITEA_URL ?? "http://localhost:3000",
  phoenix: process.env.DEMO_PHOENIX_URL ?? "http://localhost:6006",
  bookstack: process.env.DEMO_BOOKSTACK_URL ?? "http://localhost:6875",
};

export const USER_PASSWORD = process.env.DEMO_USER_PASSWORD ?? "Foo-User-2026!";
export const ADMIN_PASSWORD = process.env.DEMO_ADMIN_PASSWORD ?? "Foo-Admin-2026!";

export const TEAM = "foo";

// The browser: a 1440x900 viewport drawn at 2x, so the film can push in without blur.
export const VIEWPORT = { width: 1440, height: 900 };
export const SCALE = 2;

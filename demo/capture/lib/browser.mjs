// A headless browser per person, signed in through the real sign-in forms once and
// remembered in .build/auth/<system>-<login>.json.

import { chromium } from "playwright";
import { existsSync, mkdirSync } from "node:fs";
import { join } from "node:path";
import { URLS, USER_PASSWORD, ADMIN_PASSWORD, VIEWPORT, SCALE } from "./config.mjs";
import { BUILD } from "./paths.mjs";

let browser;

export async function launch() {
  // Without this flag the screencast sends CSS-pixel frames even at deviceScaleFactor 2.
  browser ??= await chromium.launch({ headless: true, args: [`--force-device-scale-factor=${SCALE}`] });
  return browser;
}

export async function close() {
  await browser?.close();
  browser = undefined;
}

const SIGN_IN = {
  async mattermost(page, login) {
    await page.goto(`${URLS.mattermost}/login`);
    // First visit: "Where would you like to view this?" (desktop app or browser).
    const inBrowser = page.getByText("View in Browser");
    await inBrowser.or(page.locator("#input_loginId")).first().waitFor({ timeout: 60_000 });
    if (await inBrowser.isVisible()) await inBrowser.click();
    await page.locator("#input_loginId").fill(login);
    await page.locator("#input_password-input").fill(login === "admin" ? ADMIN_PASSWORD : USER_PASSWORD);
    await page.locator("#saveSetting").click();
    await page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 30_000 });
  },
  async redmine(page, login) {
    await page.goto(`${URLS.redmine}/login`);
    await page.locator("#username").fill(login);
    await page.locator("#password").fill(login === "admin" ? ADMIN_PASSWORD : USER_PASSWORD);
    await page.locator("#login-submit").click();
    await page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 30_000 });
  },
  async gitea(page, login) {
    await page.goto(`${URLS.gitea}/user/login`);
    await page.locator("#user_name").fill(login);
    await page.locator("#password").fill(login === "foo-admin" ? ADMIN_PASSWORD : USER_PASSWORD);
    await page.locator("form.ui.form button.primary, form button[type=submit]").first().click();
    await page.waitForURL((u) => !u.pathname.startsWith("/user/login"), { timeout: 30_000 });
  },
  async bookstack(page, login) {
    await page.goto(`${URLS.bookstack}/login`);
    await page.locator("#email").fill(login.includes("@") ? login : `${login}@foo.example`);
    await page.locator("#password").fill(login.startsWith("admin") ? ADMIN_PASSWORD : USER_PASSWORD);
    await page.locator("form button[type=submit], form .button").first().click();
    await page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 30_000 });
  },
  async phoenix(page, login) {
    await page.goto(`${URLS.phoenix}/login`);
    await page.locator('input[name="email"]').fill(login);
    await page.locator('input[name="password"]').fill(ADMIN_PASSWORD);
    await page.locator('button[type="submit"]').click();
    await page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 30_000 });
  },
};

// Is a saved sign-in still accepted? One cheap request per system, made with its cookies.
const STILL_SIGNED_IN = {
  mattermost: async (req) => (await req.get(`${URLS.mattermost}/api/v4/users/me`)).ok(),
  redmine: async (req) => !(await req.get(`${URLS.redmine}/my/account`, { maxRedirects: 0 })).headers().location,
  gitea: async (req) => (await req.get(`${URLS.gitea}/user/settings`, { maxRedirects: 0 })).status() === 200,
  bookstack: async (req) => !(await req.get(`${URLS.bookstack}/`, { maxRedirects: 0 })).headers().location?.includes("/login"),
  phoenix: async (req) => {
    const r = await req.post(`${URLS.phoenix}/graphql`, { data: { query: "{ viewer { id } }" } });
    return r.ok() && Boolean((await r.json()).data?.viewer);
  },
};

// A fresh context signed in to the given systems as `login` (per system, e.g. { mattermost: "ada.tanaka" }).
export async function contextFor(logins) {
  const b = await launch();
  const dir = join(BUILD, "auth");
  mkdirSync(dir, { recursive: true });
  // Sign in to each system in its own throwaway context, keeping the cookies.
  const states = [];
  for (const [system, login] of Object.entries(logins)) {
    const file = join(dir, `${system}-${login}.json`);
    // Sign in again when the saved session is gone: services restart and drop their sessions.
    let ok = false;
    if (existsSync(file)) {
      const probe = await b.newContext({ storageState: file });
      ok = await STILL_SIGNED_IN[system](probe.request).catch(() => false);
      await probe.close();
    }
    if (!ok) {
      const ctx = await b.newContext({ viewport: VIEWPORT });
      const page = await ctx.newPage();
      await SIGN_IN[system](page, login);
      await ctx.storageState({ path: file });
      await ctx.close();
    }
    states.push(file);
  }
  const merged = { cookies: [], origins: [] };
  const { readFileSync } = await import("node:fs");
  for (const f of states) {
    const s = JSON.parse(readFileSync(f, "utf8"));
    merged.cookies.push(...s.cookies);
    merged.origins.push(...s.origins);
  }
  return b.newContext({
    viewport: VIEWPORT,
    deviceScaleFactor: SCALE,
    storageState: merged,
    colorScheme: "dark",
    reducedMotion: "no-preference",
    permissions: ["notifications"],
  });
}

// Small helpers shared by the shots: boxes to point the camera at, waiting, Mattermost bits.

import { api, login } from "./mattermost.mjs";

export async function box(locator) {
  const b = await locator.boundingBox();
  if (!b) return null;
  return { x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width), h: Math.round(b.height) };
}

export async function waitFor(what, fn, { timeout = 120_000, every = 250 } = {}) {
  const end = Date.now() + timeout;
  for (;;) {
    const v = await fn();
    if (v) return v;
    if (Date.now() > end) throw new Error(`timed out waiting for ${what}`);
    await new Promise((r) => setTimeout(r, every));
  }
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
export { sleep };

// Mattermost's web UI on camera: the admin's "Preview Mode" bar closed.
export async function calmMattermost(page) {
  const bar = page.locator(".announcement-bar__close, .announcement-bar button[aria-label*='lose']");
  for (let i = 0; i < 3 && (await bar.count()) > 0; i++) {
    await bar.first().click().catch(() => {});
    await page.waitForTimeout(300);
  }
}

export async function botId(username) {
  const u = await api("admin", "GET", `/users/username/${username}`);
  return u.id;
}

// Follows one run in a thread through the API: the request post's reactions, the bot's
// progress post and its reply. Calls onEvent(kind, post) as each appears.
export async function followRun({ rootId, requestPostId, botUserId, onEvent, timeout = 180_000 }) {
  const seen = new Set();
  let progress = null;
  let progressText = "";
  let reply = null;
  await waitFor(
    "the agent's reply",
    async () => {
      const t = await api("admin", "GET", `/posts/${rootId}/thread`);
      const posts = Object.values(t.posts).sort((a, b) => a.create_at - b.create_at);
      const req = t.posts[requestPostId];
      for (const r of req?.metadata?.reactions ?? []) {
        if (!seen.has(r.emoji_name)) {
          seen.add(r.emoji_name);
          onEvent?.(`reaction:${r.emoji_name}`, req);
        }
      }
      for (const p of posts) {
        if (p.user_id !== botUserId || p.create_at < req.create_at) continue;
        if (p.message.startsWith("Working on it")) {
          if (!progress) {
            progress = p;
            onEvent?.("progress", p);
          }
          if (p.message !== progressText) {
            progressText = p.message;
            onEvent?.("progress-step", p);
          }
        } else if (!reply && (p.message || p.props?.attachments)) {
          reply = p;
          onEvent?.("reply", p);
        }
      }
      // Done when the reply is in and the run has settled (✅, ❌ or ⏳ for an approval).
      const settled = ["white_check_mark", "x", "hourglass"].some((e) => seen.has(e));
      return (reply || seen.has("hourglass")) && settled ? { reply, progress } : null;
    },
    { timeout, every: 200 },
  );
  return { reply, progress };
}

export async function me(loginId) {
  return login(loginId);
}

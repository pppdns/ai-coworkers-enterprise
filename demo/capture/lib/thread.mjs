// A Mattermost thread on camera: open it wide, ask an agent in it, follow the run.

import { join } from "node:path";
import { api } from "./mattermost.mjs";
import { ledger } from "./ledger.mjs";
import { box, calmMattermost, followRun, sleep } from "./ui.mjs";
import { URLS, VIEWPORT } from "./config.mjs";

// Opens the channel, then the root post's thread, widened over the channel.
export async function openThread(page, channel, rootId) {
  await page.goto(`${URLS.mattermost}/foo/channels/${channel}`);
  await page.locator(`#post_${rootId}`).waitFor({ timeout: 60_000 });
  await calmMattermost(page);
  await page.locator(`#post_${rootId}`).hover();
  await page.locator(`#CENTER_commentIcon_${rootId}`).click();
  await page.locator("#reply_textbox").waitFor();
  const expand = page.locator("#rhsContainer button.sidebar--right__expand, #rhsContainer button[aria-label*='xpand']");
  if (await expand.count()) await expand.first().click();
  await page.mouse.move(VIEWPORT.width / 2, VIEWPORT.height - 4);
  await sleep(1200);
}

// Types `text` in the thread's reply box as the signed-in person, sends it, and follows the
// agent's run until it settles. Marks every step on `rec` under `label`.
export async function ask(page, rec, { rootId, text, label, botUserId, dir, onRequest, onStep, timeout }) {
  const replyBox = page.locator("#reply_textbox");
  rec.mark(`${label}:rhs`, { box: await box(page.locator("#rhsContainer")) });
  await sleep(900);
  await page.keyboard.press("Escape").catch(() => {});
  rec.mark(`${label}:click`, { box: await box(replyBox) });
  try {
    await replyBox.click({ timeout: 10_000 });
  } catch (e) {
    await page.screenshot({ path: join(dir, `${label}-failed.png`) });
    throw e;
  }
  await sleep(250);
  rec.mark(`${label}:type`, { box: await box(replyBox), text });
  await page.keyboard.type(text, { delay: 48 });
  await sleep(350);
  const sentAt = Date.now();
  await page.keyboard.press("Enter");
  rec.mark(`${label}:send`);
  let requestPostId;
  for (let i = 0; i < 50 && !requestPostId; i++) {
    const t = await api("admin", "GET", `/posts/${rootId}/thread`);
    requestPostId = Object.values(t.posts).find((p) => p.message === text && p.create_at >= sentAt - 2000)?.id;
    if (!requestPostId) await sleep(100);
  }
  if (!requestPostId) throw new Error("couldn't find the request post");
  ledger.add("posts", requestPostId);
  rec.mark(`${label}:request`, { post: requestPostId, box: await box(page.locator(`#rhsPost_${requestPostId}`)) });
  if (onRequest) await onRequest(requestPostId);
  const run = await followRun({
    timeout,
    rootId,
    requestPostId,
    botUserId,
    onEvent: async (kind, p) => {
      const target = kind.startsWith("reaction") ? requestPostId : p.id;
      const loc = page.locator(`#rhsPost_${target}`);
      await loc.waitFor({ timeout: 10_000 }).catch(() => {});
      rec.mark(`${label}:${kind}`, { post: p.id, box: await box(loc) });
      if (onStep) await onStep(kind, p, { requestPostId, rec });
    },
  });
  await sleep(600);
  const last = run.reply ?? run.progress;
  const replyLoc = page.locator(`#rhsPost_${last.id}`);
  await replyLoc.scrollIntoViewIfNeeded().catch(() => {});
  rec.mark(`${label}:settled`, { post: last.id, box: await box(replyLoc) });
  return { requestPostId, run, replyLoc };
}

// After a run that waits for approval: the card post in the thread (the bot's post with an attachment).
export async function findCard(rootId, botUserId, after) {
  const t = await api("admin", "GET", `/posts/${rootId}/thread`);
  return Object.values(t.posts)
    .filter((p) => p.user_id === botUserId && p.create_at >= after && p.props?.attachments?.length)
    .sort((a, b) => a.create_at - b.create_at)
    .at(-1);
}

// A direct message with an agent's bot: every post there starts a run, and the bot answers in
// that post's thread. Opens the DM and waits for its message box.
export async function openDm(page, bot) {
  await page.goto(`${URLS.mattermost}/foo/messages/@${bot}`);
  await page.locator("#post_textbox").waitFor({ timeout: 60_000 });
  await calmMattermost(page);
  await page.mouse.move(VIEWPORT.width / 2, VIEWPORT.height - 4);
  await sleep(1200);
}

// Types `text` into the DM as the signed-in person and sends it, then opens the request's
// thread (widened) and follows the run there, as ask() does in a channel thread.
export async function askDm(page, rec, { channelId, text, label, botUserId, dir, onRequest }) {
  const box_ = page.locator("#post_textbox");
  rec.mark(`${label}:click`, { box: await box(box_) });
  await box_.click();
  await sleep(250);
  rec.mark(`${label}:type`, { box: await box(box_), text });
  await page.keyboard.type(text, { delay: 48 });
  await sleep(350);
  const sentAt = Date.now();
  await page.keyboard.press("Enter");
  rec.mark(`${label}:send`);
  let requestPostId;
  for (let i = 0; i < 50 && !requestPostId; i++) {
    const r = await api("admin", "GET", `/channels/${channelId}/posts?since=${sentAt - 2000}`);
    requestPostId = Object.values(r.posts).find((p) => p.message === text && !p.root_id)?.id;
    if (!requestPostId) await sleep(100);
  }
  if (!requestPostId) throw new Error("couldn't find the request post in the DM");
  ledger.add("posts", requestPostId);
  rec.mark(`${label}:request`, { post: requestPostId, box: await box(page.locator(`#post_${requestPostId}`)) });
  // The bot's progress and reply land in this post's thread: open it beside the DM.
  await page.locator(`#post_${requestPostId}`).hover();
  await page.locator(`#CENTER_commentIcon_${requestPostId}`).click();
  await page.locator("#reply_textbox").waitFor();
  const expand = page.locator("#rhsContainer button.sidebar--right__expand, #rhsContainer button[aria-label*='xpand']");
  if (await expand.count()) await expand.first().click();
  await page.mouse.move(VIEWPORT.width / 2, VIEWPORT.height - 4);
  rec.mark(`${label}:rhs`, { box: await box(page.locator("#rhsContainer")) });
  if (onRequest) await onRequest(requestPostId);
  const run = await followRun({
    rootId: requestPostId,
    requestPostId,
    botUserId,
    onEvent: async (kind, p) => {
      const target = kind.startsWith("reaction") ? requestPostId : p.id;
      const loc = page.locator(`#rhsPost_${target}`);
      await loc.waitFor({ timeout: 10_000 }).catch(() => {});
      rec.mark(`${label}:${kind}`, { post: p.id, box: await box(loc) });
    },
  });
  await sleep(600);
  const last = run.reply ?? run.progress;
  const replyLoc = page.locator(`#rhsPost_${last.id}`);
  await replyLoc.scrollIntoViewIfNeeded().catch(() => {});
  rec.mark(`${label}:settled`, { post: last.id, box: await box(replyLoc) });
  return { requestPostId, run, replyLoc };
}

// The DM channel between a person and a bot (made if it doesn't exist yet).
export async function dmChannel(login, botUserId) {
  const { userId } = await (await import("./mattermost.mjs")).login(login);
  return api(login, "POST", "/channels/direct", [userId, botUserId]);
}

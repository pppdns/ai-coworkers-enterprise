// The common shot: post a fresh thread as seeded people, then record one person asking an
// agent in it, until the run settles. Leaves the browser context open for further clips.

import { join } from "node:path";
import { mkdirSync } from "node:fs";
import { contextFor } from "./browser.mjs";
import { Recorder } from "./record.mjs";
import { channelByName, post } from "./mattermost.mjs";
import { ledger } from "./ledger.mjs";
import { botId, sleep } from "./ui.mjs";
import { openThread, ask } from "./thread.mjs";
import { VIEWPORT, SCALE } from "./config.mjs";

export const FRAME = { width: VIEWPORT.width * SCALE, height: VIEWPORT.height * SCALE };

export async function threadAsk({ dir, clip, channel, root, replies = [], requester, bot, text, logins = {}, hold = 3000, onRequest, onStep, timeout }) {
  const ch = await channelByName(channel);
  const botUserId = await botId(bot);
  const rootPost = await post(root.by, ch.id, root.text);
  ledger.add("posts", rootPost.id);
  for (const r of replies) ledger.add("posts", (await post(r.by, ch.id, r.text, rootPost.id)).id);

  const ctx = await contextFor({ mattermost: requester, ...logins });
  const page = await ctx.newPage();
  await openThread(page, channel, rootPost.id);
  mkdirSync(join(dir, clip), { recursive: true });
  const rec = new Recorder(page, join(dir, clip), FRAME);
  await rec.start();
  await sleep(1000);
  const r = await ask(page, rec, { rootId: rootPost.id, text, label: clip, botUserId, dir, onRequest, onStep, timeout });
  await sleep(hold);
  await rec.stop();
  return { ctx, page, rootId: rootPost.id, botUserId, run: r.run, requestPostId: r.requestPostId, reply: r.run.reply?.message ?? "" };
}

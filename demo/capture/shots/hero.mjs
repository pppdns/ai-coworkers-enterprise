// The hero: a support escalation, Ada asks @helpdesk to file it, follows the link to the
// ticket in Redmine, then asks again in the same thread and gets the existing ticket back.

import { join } from "node:path";
import { mkdirSync, writeFileSync } from "node:fs";
import { contextFor } from "../lib/browser.mjs";
import { Recorder } from "../lib/record.mjs";
import { channelByName, post } from "../lib/mattermost.mjs";
import { ledger } from "../lib/ledger.mjs";
import { box, botId, sleep } from "../lib/ui.mjs";
import { openThread, ask } from "../lib/thread.mjs";
import { VIEWPORT, SCALE } from "../lib/config.mjs";
import { runsSince } from "../lib/db.mjs";
import { madeByTake } from "../lib/redmine.mjs";

const FRAME = { width: VIEWPORT.width * SCALE, height: VIEWPORT.height * SCALE };

export const SCRIPT = {
  channel: "support-escalations",
  root: {
    by: "taylor.kaya",
    text:
      "Customer escalation: Brightwave Media says they were charged twice for their November " +
      "renewal (two identical $18,400 charges on Nov 27, invoice INV-20431). They're upset and " +
      "want someone from Support to get back to them today.",
  },
  replies: [{ by: "ada.tanaka", text: "They're one of my renewals and they're not happy about it." }],
  requester: "ada.tanaka",
  ask: "@helpdesk can you file a ticket for this?",
  askAgain: "@helpdesk can you file a ticket for this?",
};

// Redmine's issue page: what the film points at.
const REDMINE_MARKS = {
  project: "#header h1",
  subject: ".subject h3",
  author: ".author",
  description: ".description .wiki",
  footer: ".description .wiki p:last-child",
};

export default async function hero({ dir }) {
  const started = Date.now();
  const ch = await channelByName(SCRIPT.channel);
  const helpdesk = await botId("helpdesk");
  const root = await post(SCRIPT.root.by, ch.id, SCRIPT.root.text);
  ledger.add("posts", root.id);
  for (const r of SCRIPT.replies) ledger.add("posts", (await post(r.by, ch.id, r.text, root.id)).id);

  const ctx = await contextFor({ mattermost: SCRIPT.requester, redmine: SCRIPT.requester });
  const page = await ctx.newPage();
  await openThread(page, SCRIPT.channel, root.id);
  const take = { root: root.id, runs: [] };
  const opts = (label, text) => ({ rootId: root.id, text, label, botUserId: helpdesk, dir });

  // Clip 1: the first ask, then a click on the ticket link.
  mkdirSync(join(dir, "ask1"), { recursive: true });
  let rec = new Recorder(page, join(dir, "ask1"), FRAME);
  await rec.start();
  await sleep(1200);
  const first = await ask(page, rec, opts("ask1", SCRIPT.ask));
  take.runs.push({ label: "ask1", request: first.requestPostId, reply: first.run.reply?.message });
  const issue = first.run.reply?.message.match(/\/issues\/(\d+)/)?.[1];
  // Only a ticket this take filed goes in the ledger: the reply may link an existing one.
  if (issue && (await madeByTake(Number(issue), SCRIPT.requester, started))) ledger.add("issues", Number(issue));
  take.issue = issue ? Number(issue) : null;
  await sleep(2500);
  const link = first.replyLoc.locator('a[href*="/issues/"]').first();
  let popup = null;
  if (issue && (await link.count())) {
    rec.mark("ask1:link", { box: await box(link) });
    await link.hover();
    await sleep(600);
    rec.mark("ask1:click-link", { box: await box(link) });
    [popup] = await Promise.all([ctx.waitForEvent("page"), link.click()]);
  }
  await rec.stop();

  // Clip 2: the ticket in Redmine, as Ada sees it.
  if (popup) {
    await popup.setViewportSize(VIEWPORT);
    await popup.waitForLoadState("networkidle").catch(() => {});
    mkdirSync(join(dir, "redmine"), { recursive: true });
    rec = new Recorder(popup, join(dir, "redmine"), FRAME);
    await rec.start();
    for (const [k, sel] of Object.entries(REDMINE_MARKS)) {
      rec.mark(`redmine:${k}`, { box: await box(popup.locator(sel).first()) });
    }
    await sleep(7000);
    await rec.stop();
    await popup.close();
  }

  // Clip 3: the same ask again; the agent finds the ticket it filed.
  await page.bringToFront();
  mkdirSync(join(dir, "ask2"), { recursive: true });
  rec = new Recorder(page, join(dir, "ask2"), FRAME);
  await rec.start();
  await sleep(1000);
  const second = await ask(page, rec, opts("ask2", SCRIPT.askAgain));
  take.runs.push({ label: "ask2", request: second.requestPostId, reply: second.run.reply?.message });
  const again = second.run.reply?.message.match(/\/issues\/(\d+)/)?.[1];
  take.secondIssue = again ? Number(again) : null;
  if (again && (await madeByTake(Number(again), SCRIPT.requester, started))) ledger.add("issues", Number(again));
  await sleep(3000);
  await rec.stop();

  await ctx.close();
  // The runs behind the two asks, for the Phoenix and audit-log shots.
  take.platformRuns = runsSince(SCRIPT.requester, started).filter((r) => r.agent === "helpdesk");
  writeFileSync(join(dir, "take.json"), JSON.stringify(take, null, 2) + "\n");
  return take;
}

// A hard-to-undo action: Lena asks @gateway-triage to close a ticket, the agent asks first
// with a card only she can answer, she approves, and Redmine shows it closed by her.

import { join } from "node:path";
import { mkdirSync, writeFileSync } from "node:fs";
import { contextFor } from "../lib/browser.mjs";
import { Recorder } from "../lib/record.mjs";
import { api, channelByName, post } from "../lib/mattermost.mjs";
import { ledger } from "../lib/ledger.mjs";
import { box, botId, sleep, waitFor } from "../lib/ui.mjs";
import { openThread, ask, findCard } from "../lib/thread.mjs";
import { URLS, VIEWPORT, SCALE, ADMIN_PASSWORD } from "../lib/config.mjs";

const FRAME = { width: VIEWPORT.width * SCALE, height: VIEWPORT.height * SCALE };

export const SCRIPT = {
  channel: "team-eng-api-gateway",
  requester: "lena.rossi",
  // Filed as Lena before the take, in Engineering, where she's a developer.
  ticket: {
    project: "eng",
    subject: "api-gateway: 502s on /v2/orders after the 3.4 deploy",
    description:
      "Since the 3.4 deploy about 2% of POST /v2/orders requests return 502 from the gateway. " +
      "Upstream timeouts look too short for the new retry path.",
  },
  root: { by: "lena.rossi", text: "The fix for the /v2/orders 502s is deployed and error rates are back to normal." },
  ask: (n) => `@gateway-triage please close #${n}, the fix is out.`,
};

async function fileTicketAsLena() {
  const auth = "Basic " + Buffer.from(`admin:${ADMIN_PASSWORD}`).toString("base64");
  const res = await fetch(`${URLS.redmine}/issues.json`, {
    method: "POST",
    headers: { authorization: auth, "content-type": "application/json", "X-Redmine-Switch-User": SCRIPT.requester },
    body: JSON.stringify({
      issue: { project_id: SCRIPT.ticket.project, subject: SCRIPT.ticket.subject, description: SCRIPT.ticket.description },
    }),
  });
  if (!res.ok) throw new Error(`filing the ticket as ${SCRIPT.requester}: HTTP ${res.status} ${await res.text()}`);
  return (await res.json()).issue.id;
}

export default async function approval({ dir }) {
  const issue = await fileTicketAsLena();
  ledger.add("issues", issue);
  const ch = await channelByName(SCRIPT.channel);
  const bot = await botId("gateway-triage");
  const root = await post(SCRIPT.root.by, ch.id, SCRIPT.root.text);
  ledger.add("posts", root.id);

  const ctx = await contextFor({ mattermost: SCRIPT.requester, redmine: SCRIPT.requester });
  const page = await ctx.newPage();
  await openThread(page, SCRIPT.channel, root.id);
  const take = { root: root.id, issue };

  mkdirSync(join(dir, "close"), { recursive: true });
  let rec = new Recorder(page, join(dir, "close"), FRAME);
  await rec.start();
  await sleep(1200);
  const asked = Date.now();
  const r = await ask(page, rec, { rootId: root.id, text: SCRIPT.ask(issue), label: "close", botUserId: bot, dir });
  const card = await waitFor("the approval card", () => findCard(root.id, bot, asked - 1000), { timeout: 60_000 });
  const cardLoc = page.locator(`#rhsPost_${card.id}`);
  await cardLoc.scrollIntoViewIfNeeded();
  await sleep(500);
  rec.mark("close:card", { post: card.id, box: await box(cardLoc) });

  // Someone else tries first: Harper is in the channel and sees the card, but it isn't his.
  const ctxH = await contextFor({ mattermost: "harper.petrov" });
  const pageH = await ctxH.newPage();
  await openThread(pageH, SCRIPT.channel, root.id);
  const cardH = pageH.locator(`#rhsPost_${card.id}`);
  await cardH.scrollIntoViewIfNeeded();
  mkdirSync(join(dir, "other"), { recursive: true });
  const recH = new Recorder(pageH, join(dir, "other"), FRAME);
  await recH.start();
  await sleep(900);
  recH.mark("other:card", { box: await box(cardH) });
  const approveH = cardH.getByRole("button", { name: "Approve" });
  await approveH.hover();
  await sleep(600);
  recH.mark("other:approve", { box: await box(approveH) });
  await approveH.click();
  const refusal = pageH.getByText("Only the person who asked can answer this, and only once.").last();
  await refusal.waitFor({ timeout: 20_000 });
  await refusal.scrollIntoViewIfNeeded().catch(() => {});
  await sleep(300);
  // The ephemeral post that holds the refusal (only Harper sees it).
  const refusedPost = refusal.locator("xpath=ancestor::div[starts-with(@id, 'rhsPost_') or starts-with(@id, 'post_')][1]");
  recH.mark("other:refused", { box: (await refusedPost.count()) ? await box(refusedPost) : await box(refusal) });
  await sleep(3000);
  await recH.stop();
  await ctxH.close();
  const after = await api("admin", "GET", `/posts/${card.id}`);
  take.cardKeptButtons = Boolean(after.props?.attachments?.[0]?.actions?.length);
  if (!take.cardKeptButtons) throw new Error("the card lost its buttons after Harper's click");
  await sleep(1500);
  const approve = cardLoc.getByRole("button", { name: "Approve" });
  rec.mark("close:approve-hover", { box: await box(approve) });
  await approve.hover();
  await sleep(700);
  const clicked = Date.now();
  rec.mark("close:approve", { box: await box(approve) });
  await approve.click();

  // The run resumes: the card turns into "Approved by", the reply lands, then ✅.
  const done = await waitFor(
    "the reply after approval",
    async () => {
      const t = await api("admin", "GET", `/posts/${root.id}/thread`);
      const req = t.posts[r.requestPostId];
      const ok = (req.metadata?.reactions ?? []).some((x) => x.emoji_name === "white_check_mark");
      const reply = Object.values(t.posts).find(
        (p) => p.user_id === bot && p.create_at >= clicked && !p.props?.attachments?.length && !p.message.startsWith("Working on it"),
      );
      return ok && reply ? reply : null;
    },
    { timeout: 120_000 },
  );
  await sleep(400);
  rec.mark("close:approved", { box: await box(cardLoc) });
  const replyLoc = page.locator(`#rhsPost_${done.id}`);
  await replyLoc.waitFor().catch(() => {});
  await replyLoc.scrollIntoViewIfNeeded().catch(() => {});
  rec.mark("close:reply", { post: done.id, box: await box(replyLoc) });
  take.card = card.props.attachments[0];
  take.reply = done.message;
  await sleep(3500);
  await rec.stop();

  // Redmine: the ticket closed, by Lena, with the agent's note.
  const rm = await ctx.newPage();
  await rm.goto(`${URLS.redmine}/issues/${issue}`);
  await rm.waitForLoadState("networkidle").catch(() => {});
  mkdirSync(join(dir, "redmine"), { recursive: true });
  rec = new Recorder(rm, join(dir, "redmine"), FRAME);
  await rec.start();
  await sleep(1000);
  rec.mark("redmine:status", { box: await box(rm.locator(".status.attribute .value, td.status").first()) });
  rec.mark("redmine:subject", { box: await box(rm.locator(".subject h3").first()) });
  const journal = rm.locator(".journal").last();
  await journal.scrollIntoViewIfNeeded().catch(() => {});
  await sleep(600);
  rec.mark("redmine:journal", { box: await box(journal) });
  await sleep(5000);
  await rec.stop();

  await ctx.close();
  writeFileSync(join(dir, "take.json"), JSON.stringify(take, null, 2) + "\n");
  return take;
}

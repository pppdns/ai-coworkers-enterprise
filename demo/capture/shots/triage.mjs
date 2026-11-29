// The team agent: Harper asks @gateway-triage to chase a stale PR review, then opens the PR
// in Gitea, where the review requests show as his own.

import { join } from "node:path";
import { mkdirSync, writeFileSync } from "node:fs";
import { contextFor } from "../lib/browser.mjs";
import { Recorder } from "../lib/record.mjs";
import { channelByName, post } from "../lib/mattermost.mjs";
import { ledger } from "../lib/ledger.mjs";
import { box, botId, sleep } from "../lib/ui.mjs";
import { openThread, ask } from "../lib/thread.mjs";
import { URLS, VIEWPORT, SCALE } from "../lib/config.mjs";

const FRAME = { width: VIEWPORT.width * SCALE, height: VIEWPORT.height * SCALE };

export const SCRIPT = {
  channel: "team-eng-api-gateway",
  pr: { repo: "foo/api-gateway", number: 1 },
  // The PR as seeded: only the CODEOWNERS team was asked (scenario UC4-01).
  seeded: { reviewers: [], teams: ["team-eng-api-gateway"] },
  root: {
    by: "harper.petrov",
    text:
      "PR for api-gateway has been waiting on review for 12 days, can someone take a look? " +
      "http://localhost:3000/foo/api-gateway/pulls/1",
  },
  requester: "harper.petrov",
  ask: "@gateway-triage can you chase this?",
};

export default async function triage({ dir }) {
  const { repo, number } = SCRIPT.pr;
  if (!ledger.read().prs.some((p) => p.repo === repo && p.number === number)) {
    ledger.add("prs", { repo, number, ...SCRIPT.seeded });
  }
  const ch = await channelByName(SCRIPT.channel);
  const bot = await botId("gateway-triage");
  const root = await post(SCRIPT.root.by, ch.id, SCRIPT.root.text);
  ledger.add("posts", root.id);

  const ctx = await contextFor({ mattermost: SCRIPT.requester, gitea: SCRIPT.requester });
  const page = await ctx.newPage();
  await openThread(page, SCRIPT.channel, root.id);
  const take = { root: root.id };

  mkdirSync(join(dir, "chase"), { recursive: true });
  let rec = new Recorder(page, join(dir, "chase"), FRAME);
  await rec.start();
  await sleep(1200);
  const r = await ask(page, rec, { rootId: root.id, text: SCRIPT.ask, label: "chase", botUserId: bot, dir });
  take.reply = r.run.reply?.message;
  take.progress = r.run.progress?.message;
  await sleep(4000);
  await rec.stop();

  // Gitea: the PR's reviewers and the timeline entries the request made.
  const gitea = await ctx.newPage();
  await gitea.goto(`${URLS.gitea}/${repo}/pulls/${number}`);
  await gitea.waitForLoadState("networkidle").catch(() => {});
  mkdirSync(join(dir, "gitea"), { recursive: true });
  rec = new Recorder(gitea, join(dir, "gitea"), FRAME);
  await rec.start();
  await sleep(1500);
  rec.mark("gitea:title", { box: await box(gitea.locator(".issue-title-header, #issue-title-display").first()) });
  rec.mark("gitea:reviewers", { box: await box(gitea.locator(".issue-content-right .ui.list, .issue-content-right").first()) });
  await sleep(1500);
  const requests = gitea.locator(".timeline-item", { hasText: "requested review" });
  const n = await requests.count();
  // Scroll smoothly until this run's two requests sit near the top, so the timeline's older
  // history (earlier takes, the seed) stays above the frame.
  await requests.nth(Math.max(0, n - 2)).evaluate((el) => {
    window.scrollTo({ top: window.scrollY + el.getBoundingClientRect().top - 140, behavior: "smooth" });
  });
  await sleep(1400);
  const requested = requests.last();
  rec.mark("gitea:requested", { box: await box(requested) });
  const recent = [];
  for (let i = Math.max(0, n - 3); i < n; i++) recent.push(await box(requests.nth(i)));
  rec.mark("gitea:requests", { boxes: recent });
  await sleep(5000);
  await rec.stop();

  await ctx.close();
  writeFileSync(join(dir, "take.json"), JSON.stringify(take, null, 2) + "\n");
  return take;
}

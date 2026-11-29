// Policy says no: Ada isn't on the API Gateway team, so its agent may not close tickets for
// her. The run's audit shows the team layer's deny.

import { join } from "node:path";
import { mkdirSync, writeFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { contextFor } from "../lib/browser.mjs";
import { Recorder } from "../lib/record.mjs";
import { ledger } from "../lib/ledger.mjs";
import { botId, sleep } from "../lib/ui.mjs";
import { openDm, askDm, dmChannel } from "../lib/thread.mjs";
import { fileTicketAs, redmine } from "../lib/redmine.mjs";
import { runForPost } from "../lib/db.mjs";
import { REPO } from "../lib/paths.mjs";
import { FRAME } from "../lib/shotkit.mjs";

export default async function deny({ dir }) {
  const started = Date.now();
  const ticket = await fileTicketAs("ada.tanaka", {
    project_id: "it",
    subject: "Laptop dock flickers on the external monitor",
    description: "The USB-C dock at desk 4.12 makes the external monitor flicker every few minutes.",
  });
  ledger.add("issues", ticket);
  const triage = await botId("gateway-triage");
  const dm = await dmChannel("ada.tanaka", triage);
  const ctx = await contextFor({ mattermost: "ada.tanaka" });
  const page = await ctx.newPage();
  await openDm(page, "gateway-triage");
  mkdirSync(join(dir, "ask"), { recursive: true });
  const rec = new Recorder(page, join(dir, "ask"), FRAME);
  await rec.start();
  await sleep(1000);
  const r = await askDm(page, rec, { channelId: dm.id, text: `Please close #${ticket}, the dock works again.`, label: "deny", botUserId: triage, dir });
  await sleep(3000);
  await rec.stop();
  await ctx.close();

  const run = runForPost(r.requestPostId);
  if (!run) throw new Error("no @gateway-triage run for Ada's request post; was the worker running?");
  const show = spawnSync("docker", ["compose", "-p", "takehome", "exec", "-T", "platform-api", "foo-platform", "runs", "show", run.id, "--as", "ada.tanaka"], { cwd: REPO, encoding: "utf8" });
  writeFileSync(join(dir, "audit.txt"), show.stdout);
  const status = (await redmine("GET", `/issues/${ticket}.json`))?.issue?.status?.name;
  const take = { ticket, run: run.id, reply: r.run.reply?.message ?? "", denied: /deny \(team; risk hard_write\)/.test(show.stdout), status };
  writeFileSync(join(dir, "take.json"), JSON.stringify(take, null, 2) + "\n");
  if (!take.denied) throw new Error("no team-layer deny in the run's audit: the model may not have tried to close it; retake");
  if (status === "Closed") throw new Error(`#${ticket} was closed: policy should have denied it, investigate`);
  return take;
}

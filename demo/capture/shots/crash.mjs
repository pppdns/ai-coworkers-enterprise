// Crash and resume: while @helpdesk files a ticket, the shared worker is restarted. A new
// worker takes the run over when its lease runs out, carries on from the last saved step,
// and the ticket is filed once. Refuses to restart while another session's run holds a job.

import { join } from "node:path";
import { mkdirSync, writeFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { Recorder } from "../lib/record.mjs";
import { sleep, textBoxes } from "../lib/ui.mjs";
import { threadAsk, FRAME } from "../lib/shotkit.mjs";
import { runForPost } from "../lib/db.mjs";
import { otherActiveJobs, restartWorker, workerLog } from "../lib/worker.mjs";
import { issuesSince, madeByTake } from "../lib/redmine.mjs";
import { ledger } from "../lib/ledger.mjs";
import { REPO } from "../lib/paths.mjs";
import { URLS } from "../lib/config.mjs";

export default async function crash({ dir }) {
  const started = Date.now();
  let restart = null;
  let refused = null;
  const r = await threadAsk({
    dir, clip: "ask", channel: "support-escalations", requester: "ada.tanaka", bot: "helpdesk", logins: { redmine: "ada.tanaka" },
    timeout: 240_000,
    root: {
      by: "taylor.kaya",
      text: "Customer escalation: Cyberdyne Analytics can't download their October usage report, the export button spins forever. Their CFO needs it for a board meeting on Thursday.",
    },
    text: "@helpdesk can you file a ticket for this?",
    onStep: async (kind, p, { requestPostId, rec }) => {
      if (restart && !restart.resumedMarked && kind !== "progress-step") {
        restart.resumedMarked = true;
        rec.mark("ask:resumed"); // the first sign of the run after the restart
      }
      if (restart || refused || kind !== "progress-step" || !p.message.includes("redmine.create_issue")) return;
      await sleep(600);
      // This take's own run, found by its request post (not by requester: other sessions ask as
      // the same seeded people). Checked twice: once now, once just before the restart.
      const mine = runForPost(requestPostId);
      for (const check of [1, 2]) {
        const others = otherActiveJobs(mine?.id);
        if (others.length) {
          refused = `other sessions' runs hold jobs: ${others.map((o) => o[1]).join(", ")}`;
          return;
        }
        if (check === 1) await sleep(200);
      }
      rec.mark("ask:restart");
      restart = { at: new Date() };
      restart.done = (await restartWorker()) && new Date();
    },
  });
  const run = runForPost(r.requestPostId);

  // Redmine: the one ticket the run filed.
  let filed = await issuesSince("ada.tanaka", started, ledger.read().posts);
  // A ticket whose text doesn't link the thread is still the take's if Ada filed it during the
  // take and the reply links it.
  const linked = Number(r.reply.match(/\/issues\/(\d+)/)?.[1]);
  if (linked && !filed.includes(linked) && (await madeByTake(linked, "ada.tanaka", started))) filed = [...filed, linked];
  for (const id of filed) ledger.add("issues", id);
  if (filed.length) {
    const page = await r.ctx.newPage();
    await page.goto(`${URLS.redmine}/issues?set_filter=1&f[]=subject&op[subject]=~&v[subject][]=Cyberdyne%20Analytics&f[]=status_id&op[status_id]=*`);
    await page.waitForLoadState("networkidle").catch(() => {});
    mkdirSync(join(dir, "redmine"), { recursive: true });
    const rec = new Recorder(page, join(dir, "redmine"), FRAME);
    await rec.start();
    await sleep(800);
    rec.mark("redmine:list", { box: (await textBoxes(page, /Cyberdyne[^\n]*/))[0] ?? null });
    await sleep(4000);
    await rec.stop();
  }
  await r.ctx.close();

  const show = spawnSync("docker", ["compose", "-p", "takehome", "exec", "-T", "platform-api", "foo-platform", "runs", "show", run.id, "--as", "ada.tanaka"], { cwd: REPO, encoding: "utf8" });
  writeFileSync(join(dir, "audit.txt"), show.stdout);
  if (restart) writeFileSync(join(dir, "worker.log"), workerLog(new Date(restart.at.getTime() - 2000)).join("\n") + "\n");
  const take = {
    run: run?.id,
    restart: restart && { at: restart.at.toISOString(), done: restart.done.toISOString(), seconds: (restart.done - restart.at) / 1000 },
    refused,
    filed,
    repeated: /tool_call_repeated/.test(show.stdout),
    reply: r.reply,
  };
  writeFileSync(join(dir, "take.json"), JSON.stringify(take, null, 2) + "\n");
  if (refused) throw new Error(`didn't restart the worker: ${refused}`);
  if (!restart) throw new Error("the run never showed redmine.create_issue, so the worker wasn't restarted; retake");
  if (filed.length !== 1) throw new Error(`expected exactly one ticket from the thread, found ${filed.length}: ${filed.join(", ")}`);
  return take;
}

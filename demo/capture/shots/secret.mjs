// Redaction: Ada pastes a key into her question by mistake; the agent answers, and in Phoenix
// the run's spans show the key masked ([REDACTED:api_key:...]) by the platform's redactor.
//
// The key is made up at record time (AWS access key ID format, which the redactor detects by
// shape), so no token-shaped string is ever committed.

import { join } from "node:path";
import { mkdirSync, writeFileSync } from "node:fs";
import { randomInt } from "node:crypto";
import { contextFor } from "../lib/browser.mjs";
import { Recorder } from "../lib/record.mjs";
import { channelByName, post } from "../lib/mattermost.mjs";
import { ledger } from "../lib/ledger.mjs";
import { box, botId, sleep, waitFor, textBoxes } from "../lib/ui.mjs";
import { openThread, ask } from "../lib/thread.mjs";
import { runsSince } from "../lib/db.mjs";
import { URLS, VIEWPORT, SCALE } from "../lib/config.mjs";

const FRAME = { width: VIEWPORT.width * SCALE, height: VIEWPORT.height * SCALE };
const ALPHA = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
const MASKED = /\[REDACTED:api_key:[0-9a-f]{8}\]/;
const fakeKey = () => "AKIA" + Array.from({ length: 16 }, () => ALPHA[randomInt(ALPHA.length)]).join("");

export const SCRIPT = {
  channel: "help-it",
  requester: "ada.tanaka",
  root: { by: "ada.tanaka", text: "Our renewals dashboard export to S3 started failing overnight." },
  ask: (key) => `@helpdesk the export says InvalidClientTokenId for access key ${key}. Who can rotate it?`,
};

export default async function secret({ dir }) {
  const started = Date.now();
  const key = fakeKey();
  const ch = await channelByName(SCRIPT.channel);
  const helpdesk = await botId("helpdesk");
  const root = await post(SCRIPT.root.by, ch.id, SCRIPT.root.text);
  ledger.add("posts", root.id);

  const ctx = await contextFor({ mattermost: SCRIPT.requester, phoenix: "admin@localhost" });
  const page = await ctx.newPage();
  await openThread(page, SCRIPT.channel, root.id);
  mkdirSync(join(dir, "ask"), { recursive: true });
  let rec = new Recorder(page, join(dir, "ask"), FRAME);
  await rec.start();
  await sleep(1000);
  const r = await ask(page, rec, {
    rootId: root.id, text: SCRIPT.ask(key), label: "secret", botUserId: helpdesk, dir,
    // Where the key sits in Ada's post, as soon as it's sent, for the film to point at.
    onRequest: async () => {
      await sleep(300);
      rec.mark("secret:key", { box: (await textBoxes(page, key))[0] ?? null });
    },
  });
  await sleep(2500);
  await rec.stop();

  const run = await waitFor("the run's trace", async () => runsSince(SCRIPT.requester, started).find((x) => x.agent === "helpdesk" && x.trace), { timeout: 30_000 });
  const ph = await ctx.newPage();
  const project = await ph.request
    .post(`${URLS.phoenix}/graphql`, { data: { query: "{ projects { edges { node { id name } } } }" } })
    .then((x) => x.json())
    .then((j) => j.data.projects.edges.map((e) => e.node).find((p) => p.name === "foo-platform").id);
  // Spans reach Phoenix in batches: wait for the run's row in the traces list.
  const rowFor = () => ph.locator("tr", { hasText: (r.run.reply?.message || "").slice(0, 16) }).first();
  await waitFor("the run in Phoenix", async () => {
    await ph.goto(`${URLS.phoenix}/projects/${project}/traces?timeRangeKey=1d`);
    // isVisible() doesn't wait; the table loads after the page.
    return rowFor().waitFor({ state: "visible", timeout: 8_000 }).then(() => true).catch(() => false);
  }, { timeout: 120_000, every: 2000 });
  await sleep(1500);
  mkdirSync(join(dir, "phoenix"), { recursive: true });
  rec = new Recorder(ph, join(dir, "phoenix"), FRAME);
  await rec.start();
  await sleep(800);
  // Open the trace from the list, then wait until its panel shows the masked key on top.
  const cell = rowFor().locator("td").nth(3);
  rec.mark("phoenix:click-row", { box: await box(cell) });
  await cell.click();
  await ph.mouse.move(VIEWPORT.width - 8, VIEWPORT.height - 8); // no hover tooltip over the trace
  await ph.waitForURL(/\/traces\//, { timeout: 15_000 }).catch(() => {});
  await waitFor("the masked key in the trace panel", async () => (await textBoxes(ph, MASKED)).length > 0, { timeout: 30_000, every: 300 });
  await sleep(800);
  // The first masked key on the page is in the run's input (Ada's message), the next in the output.
  const masked = await textBoxes(ph, MASKED);
  rec.mark("phoenix:redacted", { box: masked[0], boxes: masked });
  await sleep(5000);
  await rec.stop();

  await ctx.close();
  const take = { root: root.id, run: run.id, trace: run.trace, reply: r.run.reply?.message, leakedInTrace: false };
  // The point of the shot: the key must not be in any span of the run's trace, in any attribute.
  take.leakedInTrace = await (async () => {
    const c = await contextFor({ phoenix: "admin@localhost" });
    const res = await c.request.get(`${URLS.phoenix}/v1/projects/foo-platform/spans?trace_id=${run.trace}&limit=1000`);
    const body = await res.text();
    await c.close();
    if (!res.ok() || !JSON.parse(body).data?.length) throw new Error(`couldn't read the trace's spans: HTTP ${res.status()}`);
    return body.includes(key);
  })();
  if (take.leakedInTrace) throw new Error(`the raw key reached Phoenix in trace ${run.trace}: the redaction failed`);
  writeFileSync(join(dir, "take.json"), JSON.stringify(take, null, 2) + "\n");
  return take;
}

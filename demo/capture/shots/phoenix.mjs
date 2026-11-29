// Under the hood: the hero's first run in Arize Phoenix. Opens its trace from the list,
// searches the trace for the Redmine calls and the model calls, then the thread's session.
//
//   node capture/run.mjs phoenix [--hero-take N]   (default: the latest hero take)

import { join } from "node:path";
import { mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { contextFor } from "../lib/browser.mjs";
import { Recorder } from "../lib/record.mjs";
import { box, sleep } from "../lib/ui.mjs";
import { URLS, VIEWPORT, SCALE } from "../lib/config.mjs";

// Park the pointer off the content after a click, so no hover tooltip covers the trace.
const park = (page) => page.mouse.move(VIEWPORT.width - 8, VIEWPORT.height - 8);
import { BUILD } from "../lib/paths.mjs";

const FRAME = { width: VIEWPORT.width * SCALE, height: VIEWPORT.height * SCALE };

function heroTake() {
  const arg = process.argv.indexOf("--hero-take");
  const base = join(BUILD, "takes", "hero");
  const n = arg > 0 ? process.argv[arg + 1] : readdirSync(base).filter((d) => /^\d+$/.test(d)).sort((a, b) => b - a)[0];
  return JSON.parse(readFileSync(join(base, String(n), "take.json"), "utf8"));
}

export default async function phoenix({ dir }) {
  const hero = heroTake();
  const runs = hero.platformRuns;
  if (!runs?.length) throw new Error("the hero take has no platform runs recorded; record a new hero take");
  const run = runs[0];

  const ctx = await contextFor({ phoenix: "admin@localhost" });
  const page = await ctx.newPage();
  const project = await page.request
    .post(`${URLS.phoenix}/graphql`, { data: { query: '{ projects { edges { node { id name } } } }' } })
    .then((r) => r.json())
    .then((j) => j.data.projects.edges.map((e) => e.node).find((p) => p.name === "foo-platform").id);

  await page.goto(`${URLS.phoenix}/projects/${project}/traces?timeRangeKey=1d`);
  await page.waitForLoadState("networkidle").catch(() => {});
  await sleep(1500);
  mkdirSync(join(dir, "trace"), { recursive: true });
  const rec = new Recorder(page, join(dir, "trace"), FRAME);
  await rec.start();
  await sleep(1500);

  // Open the trace from the list: the row whose output starts like the hero's reply.
  const replyStart = (hero.runs[0].reply || "").slice(0, 16); // Phoenix cuts the cell text short
  const row = page.locator("tr", { hasText: replyStart }).first();
  rec.mark("phoenix:row", { box: await box(row) });
  await row.hover();
  await sleep(500);
  const nameCell = row.locator("td").nth(3);
  rec.mark("phoenix:click-row", { box: await box(nameCell) });
  await nameCell.click();
  await park(page);
  await page.waitForURL(/\/traces\//, { timeout: 15_000 }).catch(() => {});
  await sleep(1800);
  rec.mark("phoenix:trace", { box: await box(page.locator("main").first()) });
  await sleep(2500);

  // Search the trace for the Redmine tool calls, and open the one that filed the ticket.
  const search = page.getByPlaceholder("Search trace");
  rec.mark("phoenix:click-search", { box: await box(search) });
  await search.click();
  await sleep(300);
  rec.mark("phoenix:type-redmine", { box: await box(search) });
  await page.keyboard.type("redmine_create", { delay: 70 });
  await sleep(1200);
  const tool = page.getByText(/execute_tool redmine_create_issue/).first();
  rec.mark("phoenix:click-tool", { box: await box(tool) });
  await tool.click();
  await park(page);
  await sleep(1500);
  rec.mark("phoenix:tool", { box: await box(page.getByText(/^Input$/).first()) });
  await sleep(3000);

  // The model calls: one of them, with its messages and token counts.
  await search.click();
  await page.keyboard.press(process.platform === "darwin" ? "Meta+A" : "Control+A");
  rec.mark("phoenix:type-chat", { box: await box(search) });
  await page.keyboard.type("chat", { delay: 80 });
  await sleep(1200);
  const chat = page.getByText(/^chat claude/).first();
  rec.mark("phoenix:click-chat", { box: await box(chat) });
  await chat.click();
  await park(page);
  await sleep(3500);
  rec.mark("phoenix:chat", {});

  // The session: the thread's runs together (needs session.id per thread on the spans).
  const sessionBtn = page.getByText("View Session", { exact: true }).first(); // a link, not a button
  if (await sessionBtn.count()) {
    rec.mark("phoenix:click-session", { box: await box(sessionBtn) });
    await sessionBtn.click();
    await park(page);
    await sleep(3500);
    rec.mark("phoenix:session", {});
    await sleep(2500);
  }
  await rec.stop();
  await ctx.close();
  const take = { run: run.id, trace: run.trace };
  writeFileSync(join(dir, "take.json"), JSON.stringify(take, null, 2) + "\n");
  return take;
}

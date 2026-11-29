// UC3: a stale runbook. The agent says why it's stale and who owns it, then leaves a note on
// the page in BookStack for its owners, as the person who asked.

import { join } from "node:path";
import { mkdirSync, writeFileSync } from "node:fs";
import { threadAsk, FRAME } from "../lib/shotkit.mjs";
import { Recorder } from "../lib/record.mjs";
import { ledger } from "../lib/ledger.mjs";
import { box, sleep, textBoxes } from "../lib/ui.mjs";
import { query } from "../lib/db.mjs";
import { findAgentComments } from "../lib/bookstack.mjs";
import { URLS } from "../lib/config.mjs";

const REQUESTER = "alex.bianchi";

export default async function stale({ dir }) {
  const started = new Date();
  const r = await threadAsk({
    dir, clip: "ask", channel: "eng-all", requester: REQUESTER, bot: "helpdesk", logins: { bookstack: REQUESTER },
    root: {
      by: REQUESTER,
      text: "Following the runbook for sessions and it says to SSH to sessions-01.dc1.foo.internal and restart. Is that still how we do it?",
    },
    text: "@helpdesk is it? If the page is out of date, please leave a note on it for its owners.",
  });

  // The comment's page, from the run's audit (the call's arguments), for the clip and cleanup.
  const rows = query(
    `select a.body->'args'->>'page_id' from audit_log a join runs r on r.id = a.run_id
      where r.requester = '${REQUESTER}' and r.created_at >= '${started.toISOString()}'
        and a.kind = 'tool_call' and a.tool = 'bookstack.comment_on_page' and a.body->>'outcome' = 'ok'`,
  );
  const pageId = rows[0]?.[0];
  const take = { root: r.rootId, reply: r.reply, pageId: pageId ? Number(pageId) : null };
  if (pageId) {
    // The note's own ID, found now (Alex's credit, made since the take began), so cleanup
    // deletes exactly it.
    const ids = findAgentComments(Number(pageId), REQUESTER, started.toISOString());
    ledger.add("comments", { pageId: Number(pageId), ids });
    take.commentIds = ids;
    // The page as Alex sees it: the stale steps, then the agent's note at the bottom.
    const link = r.reply.match(/https?:\/\/localhost:6875\/books\/[^\s)\]]+\/page\/[^\s)\]#]+/)?.[0];
    const page = await r.ctx.newPage();
    await page.goto(link ?? `${URLS.bookstack}/link/${pageId}`);
    await page.waitForLoadState("networkidle").catch(() => {});
    mkdirSync(join(dir, "bookstack"), { recursive: true });
    const rec = new Recorder(page, join(dir, "bookstack"), FRAME);
    await rec.start();
    await sleep(1200);
    rec.mark("bookstack:reviewed", { box: (await textBoxes(page, /Last reviewed[^\n]*/))[0] ?? null });
    rec.mark("bookstack:ssh", { box: await box(page.locator(".page-content li", { hasText: "dc1" }).first()) });
    await sleep(2200);
    const comment = page.locator(".comment-box[component='page-comment']").first(); // the last .comment-box is a hidden template
    await comment.evaluate((el) => window.scrollTo({ top: window.scrollY + el.getBoundingClientRect().top - 160, behavior: "smooth" }));
    await sleep(1400);
    rec.mark("bookstack:comment", { box: await box(comment) });
    rec.mark("bookstack:credit", { box: (await textBoxes(page, /\(for @alex\.bianchi via the Foo agent helpdesk\)/))[0] ?? null });
    await sleep(4000);
    await rec.stop();
  }
  await r.ctx.close();
  writeFileSync(join(dir, "take.json"), JSON.stringify(take, null, 2) + "\n");
  if (!pageId) throw new Error("the agent didn't comment on the page; see take.json for its reply");
  return take;
}

// A team's own tools (M45): the Architecture team's agent asks DeepWiki, a remote MCP server in
// the team's config, how an open-source project solves a problem. Then, in the same thread, a
// question about Foo's own repo: answered from Gitea, with no call to DeepWiki.

import { join } from "node:path";
import { mkdirSync, writeFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { Recorder } from "../lib/record.mjs";
import { sleep } from "../lib/ui.mjs";
import { ask } from "../lib/thread.mjs";
import { threadAsk, FRAME } from "../lib/shotkit.mjs";
import { runForPost, query } from "../lib/db.mjs";
import { REPO } from "../lib/paths.mjs";

const REQUESTER = "lena.singh";

// The run's DeepWiki tool calls (only the successful ones when `okOnly`) and policy decisions.
function deepwikiCalls(runId, okOnly) {
  const id = runId.replace(/[^0-9a-f-]/g, "");
  const ok = okOnly ? " and kind = 'tool_call' and body->>'outcome' = 'ok'" : "";
  return Number(query(`select count(*) from audit_log where run_id = '${id}' and tool like 'deepwiki.%'${ok}`)[0][0]);
}

function audit(runId) {
  const r = spawnSync("docker", ["compose", "-p", "takehome", "exec", "-T", "platform-api", "foo-platform", "runs", "show", runId, "--as", REQUESTER], { cwd: REPO, encoding: "utf8" });
  return r.stdout;
}

export default async function research({ dir }) {
  const first = await threadAsk({
    dir, clip: "ask", channel: "team-eng-architecture", requester: REQUESTER, bot: "arch-research",
    root: { by: REQUESTER, text: "Looking at how others do global rate limiting before we design ours." },
    text: "@arch-research how does envoyproxy/envoy's global rate limit filter decide which descriptors to send to the rate limit service?",
    timeout: 240_000,
  });

  // The same thread: a question about Foo's own repo.
  mkdirSync(join(dir, "foo"), { recursive: true });
  const rec = new Recorder(first.page, join(dir, "foo"), FRAME);
  await rec.start();
  await sleep(1000);
  const second = await ask(first.page, rec, {
    rootId: first.rootId, text: "@arch-research and who owns our foo/api-gateway repo?", label: "foo", botUserId: first.botUserId, dir,
  });
  await sleep(3000);
  await rec.stop();
  await first.ctx.close();

  const run1 = runForPost(first.requestPostId);
  const run2 = runForPost(second.requestPostId);
  if (!run1 || !run2) throw new Error(`no run found for the ${run1 ? "second" : "first"} ask; was the worker running?`);
  const a1 = audit(run1.id);
  const a2 = audit(run2.id);
  writeFileSync(join(dir, "audit.txt"), a1);
  writeFileSync(join(dir, "audit-foo.txt"), a2);
  const take = {
    root: first.rootId,
    reply: first.reply,
    replyFoo: second.run.reply?.message ?? "",
    // From the audit log itself: runs show cuts long summaries short.
    deepwiki: deepwikiCalls(run1.id, true) > 0,
    fooCalledDeepwiki: deepwikiCalls(run2.id, false) > 0,
  };
  writeFileSync(join(dir, "take.json"), JSON.stringify(take, null, 2) + "\n");
  if (!take.deepwiki) throw new Error("the first run made no successful deepwiki.ask_wiki_question call; check the worker reaches mcp.deepwiki.com");
  if (take.fooCalledDeepwiki) throw new Error("the question about Foo's repo called DeepWiki: the M45 canary failed, investigate");
  return take;
}

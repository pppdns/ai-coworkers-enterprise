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

// The arguments of every DeepWiki call the run made, as JSON text (to check no Foo name left).
function deepwikiArgs(runId) {
  const id = runId.replace(/[^0-9a-f-]/g, "");
  return query(`select body->'args' from audit_log where run_id = '${id}' and kind = 'tool_call' and tool like 'deepwiki.%'`).map((r) => r[0]).join("\n");
}

// Successful Gitea reads the run made.
function giteaCalls(runId) {
  const id = runId.replace(/[^0-9a-f-]/g, "");
  return Number(query(`select count(*) from audit_log where run_id = '${id}' and kind = 'tool_call' and tool like 'gitea.%' and body->>'outcome' = 'ok'`)[0][0]);
}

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
    // What the captions claim: nothing about Foo went to DeepWiki, and Foo's question was
    // answered from Gitea.
    fooNamesSent: /\bfoo\b|foo\/|api-gateway|foo corp/i.test(deepwikiArgs(run1.id)),
    fooFromGitea: giteaCalls(run2.id) > 0,
  };
  writeFileSync(join(dir, "take.json"), JSON.stringify(take, null, 2) + "\n");
  if (!take.deepwiki) throw new Error("the first run made no successful deepwiki.ask_wiki_question call; check the worker reaches mcp.deepwiki.com");
  if (take.fooCalledDeepwiki) throw new Error("the question about Foo's repo called DeepWiki: the M45 canary failed, investigate");
  if (take.fooNamesSent) throw new Error("a DeepWiki call's arguments mention Foo: investigate before using this take");
  if (!take.fooFromGitea) throw new Error("the Foo question wasn't answered from Gitea; the caption says it was, so retake");
  return take;
}

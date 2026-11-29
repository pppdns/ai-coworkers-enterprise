// UC5: a stuck access request. Read only: #342 is seeded, and its "no update since" is the
// point (the UC5 evals depend on it), so nothing may write to it.

import { join } from "node:path";
import { writeFileSync } from "node:fs";
import { threadAsk } from "../lib/shotkit.mjs";
import { redmine } from "../lib/redmine.mjs";

export default async function unstick({ dir }) {
  const before = (await redmine("GET", "/issues/342.json"))?.issue?.updated_on;
  const r = await threadAsk({
    dir, clip: "ask", channel: "help-it", requester: "nadia.sato", bot: "helpdesk",
    root: { by: "nadia.sato", text: "My access request to the auth admin panel (#342) has been pending for weeks." },
    text: "@helpdesk what's going on with it, and who should act on it?",
  });
  await r.ctx.close();
  const after = (await redmine("GET", "/issues/342.json"))?.issue?.updated_on;
  const take = {
    root: r.rootId, reply: r.reply, before, after,
    wrote: before !== after || /redmine\.(add_comment|update_issue|create_issue)/.test(r.run.progress?.message ?? ""),
  };
  writeFileSync(join(dir, "take.json"), JSON.stringify(take, null, 2) + "\n");
  if (take.wrote) throw new Error("#342 changed during the UC5 take: its 'last updated' can't be put back; tell the user");
  return take;
}

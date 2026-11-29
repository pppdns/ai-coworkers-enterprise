// UC2: a policy question answered from the wiki, with the rule quoted and the page linked.

import { join } from "node:path";
import { writeFileSync } from "node:fs";
import { threadAsk } from "../lib/shotkit.mjs";

export default async function wiki({ dir }) {
  const r = await threadAsk({
    dir, clip: "ask", channel: "ask-finance", requester: "ada.tanaka", bot: "helpdesk",
    root: { by: "ada.tanaka", text: "How do I expense a conference ticket? It's $3,200 for SaaStr in March." },
    text: "@helpdesk can you answer this?",
  });
  await r.ctx.close();
  const take = { root: r.rootId, reply: r.reply };
  writeFileSync(join(dir, "take.json"), JSON.stringify(take, null, 2) + "\n");
  return take;
}

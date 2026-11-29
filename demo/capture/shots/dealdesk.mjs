// UC7: a team's own agent applies its playbook. Jordan's deal needs which approvals?

import { join } from "node:path";
import { writeFileSync } from "node:fs";
import { threadAsk } from "../lib/shotkit.mjs";
import { ledger } from "../lib/ledger.mjs";
import { fileTicketAs } from "../lib/redmine.mjs";

export default async function dealdesk({ dir }) {
  const legal = await fileTicketAs("jordan.hughes", {
    project_id: "legal",
    subject: "Pied Piper: 3-year term, 40% discount, custom SLA",
    description: "Prospect Pied Piper asks for a 3-year term, a 40% discount and a custom SLA. Legal review requested.",
  });
  ledger.add("issues", legal);
  const r = await threadAsk({
    dir, clip: "ask", channel: "deal-desk", requester: "jordan.hughes", bot: "deal-desk",
    root: {
      by: "jordan.hughes",
      text: `Prospect Pied Piper wants a 3-year term, 40% discount and a custom SLA. Legal ticket: #${legal}`,
    },
    text: "@deal-desk who needs to approve this?",
  });
  await r.ctx.close();
  const take = { root: r.rootId, legal, reply: r.reply };
  writeFileSync(join(dir, "take.json"), JSON.stringify(take, null, 2) + "\n");
  return take;
}

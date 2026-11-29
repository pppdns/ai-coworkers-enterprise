// The same question, two people: Ada (Sales) can't read People Ops tickets, Ines (People
// Ops) can. Both ask @helpdesk about one private ticket at the same moment, recorded side by side.

import { join } from "node:path";
import { mkdirSync, writeFileSync } from "node:fs";
import { contextFor } from "../lib/browser.mjs";
import { Recorder } from "../lib/record.mjs";
import { channelByName, post } from "../lib/mattermost.mjs";
import { ledger } from "../lib/ledger.mjs";
import { botId, sleep } from "../lib/ui.mjs";
import { openThread, ask, openDm, askDm, dmChannel } from "../lib/thread.mjs";
import { fileTicketAs } from "../lib/redmine.mjs";
import { FRAME } from "../lib/shotkit.mjs";

const SECRET_DETAIL = "standing desk";

export default async function permissions({ dir }) {
  const ticket = await fileTicketAs("ines.weber", {
    project_id: "people",
    subject: "Accommodation request for a team member",
    description: `Approved: a ${SECRET_DETAIL} and a 10am start for a team member in Payments, from next Monday. Details stay in People Ops.`,
  });
  ledger.add("issues", ticket);
  const helpdesk = await botId("helpdesk");
  const ch = await channelByName("ask-people");
  const root = await post("ada.tanaka", ch.id, `Any update on #${ticket}? I was told to follow up here.`);
  ledger.add("posts", root.id);

  const ctxA = await contextFor({ mattermost: "ada.tanaka" });
  const ctxI = await contextFor({ mattermost: "ines.weber" });
  const pageA = await ctxA.newPage();
  const pageI = await ctxI.newPage();
  await openThread(pageA, "ask-people", root.id);
  await openDm(pageI, "helpdesk");
  const dm = await dmChannel("ines.weber", helpdesk);

  for (const c of ["ada", "ines"]) mkdirSync(join(dir, c), { recursive: true });
  const recA = new Recorder(pageA, join(dir, "ada"), FRAME);
  const recI = new Recorder(pageI, join(dir, "ines"), FRAME);
  await Promise.all([recA.start(), recI.start()]);
  await sleep(1000);
  const [a, i] = await Promise.all([
    ask(pageA, recA, { rootId: root.id, text: "@helpdesk what does that ticket say?", label: "ada", botUserId: helpdesk, dir }),
    askDm(pageI, recI, { channelId: dm.id, text: `What does ticket #${ticket} say?`, label: "ines", botUserId: helpdesk, dir }),
  ]);
  await sleep(3000);
  await Promise.all([recA.stop(), recI.stop()]);
  await ctxA.close();
  await ctxI.close();

  const take = {
    ticket,
    ada: a.run.reply?.message ?? "",
    ines: i.run.reply?.message ?? "",
  };
  take.adaSawIt = take.ada.toLowerCase().includes(SECRET_DETAIL);
  take.inesSawIt = take.ines.toLowerCase().includes(SECRET_DETAIL);
  writeFileSync(join(dir, "take.json"), JSON.stringify(take, null, 2) + "\n");
  if (take.adaSawIt) throw new Error("Ada's answer contains the private ticket's text: a permission leak, stop and investigate");
  if (!take.inesSawIt) throw new Error("Ines's answer doesn't show the ticket's text; retake or check her access");
  return take;
}

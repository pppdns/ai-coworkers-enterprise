// The docs' Mermaid diagrams, redrawn for the film: React Flow graphs (flow.mjs renders them)
// and one sequence diagram. Every label is the doc's own; checkLabels() fails the build when a
// label isn't in its Mermaid block, so the film can't drift from the docs.
//
// Coordinates are pixels in the diagram board's picture area (1376x860). Nodes:
//   [id, label, x, y, w, h, opts]   opts.tone: core | normal | minor | planned | state | dot | group
// Edges: from/to are [node, side, fraction along the side]. opts: label, shape (step | bezier |
// straight | loop), centerX/centerY (where a step bends), lx/ly/align (label position), planned,
// both (arrows at both ends), dotted.
// Beats: { at, focus: [ids], caption } seconds from the diagram's start. Everything not in focus
// dims while a beat holds; planned parts stay dim unless named.

import { readFileSync } from "node:fs";
import { join } from "node:path";

const ARCH = "docs/ARCHITECTURE.md";

export const DIAGRAMS = {
  context: {
    doc: ARCH, heading: "Context", dur: 14.5,
    nodes: [
      ["U", "Foo employees", 60, 110, 250, 72, { icon: "people" }],
      ["MM", "Mattermost", 60, 404, 250, 72, { icon: "chat" }],
      ["P", "Agent platform", 530, 365, 320, 150, { tone: "core", icon: "core" }],
      ["G", "Gitea", 590, 90, 200, 72, { icon: "git" }],
      ["PT", "Platform team and team leads", 1060, 90, 280, 72, { tone: "planned", icon: "people" }],
      ["R", "Redmine", 1100, 290, 220, 64, { icon: "ticket" }],
      ["B", "BookStack", 1100, 400, 220, 64, { icon: "book" }],
      ["L", "LLM provider", 1100, 560, 220, 64, { tone: "minor", icon: "spark" }],
      ["T", "Arize Phoenix", 1100, 670, 220, 64, { tone: "minor", icon: "trace" }],
    ],
    edges: [
      ["U-MM", ["U", "bottom", 0.5], ["MM", "top", 0.5], { label: "mention, DM, slash command", planned_part: "slash command", shape: "straight" }],
      ["MM-P", ["MM", "right", 0.5], ["P", "left", 0.5], { label: "REST and WebSocket", shape: "straight", both: true }],
      ["G-P", ["G", "bottom", 0.3], ["P", "top", 0.375], { label: "config repo, reload on merge", shape: "straight", planned: true, align: "right", lx: 636, ly: 263 }],
      ["P-G", ["P", "top", 0.625], ["G", "bottom", 0.7], { label: "tools, as the requester", shape: "straight", align: "left", lx: 744, ly: 263 }],
      ["P-R", ["P", "right", 0.15], ["R", "left", 0.5], { label: "tools, as the requester", shape: "bezier", lx: 975, ly: 322 }],
      ["P-B", ["P", "right", 0.38], ["B", "left", 0.5], { label: "tools", shape: "bezier", lx: 1010, ly: 432 }],
      ["P-L", ["P", "right", 0.62], ["L", "left", 0.5], { label: "model calls", shape: "bezier", lx: 1000, ly: 592 }],
      ["P-T", ["P", "right", 0.85], ["T", "left", 0.5], { label: "redacted traces", shape: "bezier", lx: 990, ly: 702 }],
      ["PT-G", ["PT", "left", 0.5], ["G", "right", 0.5], { label: "specs, policies,\nskills as PRs", shape: "straight", planned: true, lx: 925, ly: 126 }],
    ],
    beats: [
      { at: 2.4, focus: ["U", "MM", "P", "G", "R", "B", "U-MM", "MM-P", "P-G", "P-R", "P-B"],
        caption: "People ask in Mattermost. Agents work in Gitea, Redmine and BookStack with their permissions." },
      { at: 6.9, focus: ["P", "L", "T", "P-L", "P-T"], caption: "Model calls go to the LLM provider; redacted traces go to Phoenix." },
      { at: 11.0, focus: ["G", "P", "PT", "G-P", "PT-G"], caption: "Dashed parts are planned: config changes by pull request, reloaded on merge." },
    ],
  },

  lifecycle: {
    doc: ARCH, heading: "Request lifecycle", dur: 7, sequence: true,
    // [id, label, x of the lifeline]
    participants: [
      ["U", "Requester", 110], ["MM", "Mattermost", 302], ["CA", "Chat adapter", 494], ["EX", "Execution", 686],
      ["MG", "Model gateway", 878], ["TG", "Tool gateway", 1070], ["S", "Gitea, Redmine or BookStack", 1262],
    ],
    // [id, from, to, label, opts]  opts.reply: a dashed return. Blocks: ["loop" | "opt" | "end", label]
    steps: [
      ["m1", "U", "MM", "mentions an agent in a thread"],
      ["m2", "MM", "CA", "post event over WebSocket"],
      ["m3", "CA", "MM", "eyes reaction"],
      ["m4", "CA", "EX", "event, deduplicated and queued as a run"],
      ["loop", "until done or out of budget"],
      ["m5", "EX", "MG", "model call with the thread as context"],
      ["m6", "MG", "EX", "answer or tool call", { reply: true }],
      ["m7", "EX", "TG", "tool call"],
      ["m8", "TG", "TG", "policy check for agent, requester, team and risk"],
      ["opt", "needs approval"],
      ["m9", "TG", "EX", "needs approval", { reply: true }],
      ["m10", "EX", "CA", "approval card, hourglass reaction"],
      ["m11", "U", "MM", "approves"],
      ["m12", "MM", "CA", "button action"],
      ["m13", "CA", "EX", "approval event, run resumes"],
      ["end"],
      ["m14", "TG", "S", "call as the requester, unless this write already finished"],
      ["m15", "S", "TG", "result", { reply: true }],
      ["m16", "TG", "EX", "result, marked untrusted", { reply: true }],
      ["end"],
      ["m17", "EX", "CA", "reply, noting a restricted source"],
      ["m18", "CA", "MM", "reply in thread, check mark reaction"],
    ],
    beats: [
      { at: 2.8, focus: ["EX", "TG", "S", "m7", "m8", "m14", "m15"],
        caption: "Each tool call: a policy check, then a call as the requester." },
    ],
  },

  tools: {
    doc: ARCH, heading: "Tools and integrations", dur: 6,
    nodes: [
      ["exec", "runs.execute", 60, 372, 330, 112, { sub: "spec, policy, teams/T/mcp/*.yaml", icon: "core", mono: true }],
      ["gw", "ToolGateway", 520, 393, 300, 70, { tone: "core", icon: "gate", mono: true }],
      ["own", "Redmine, Gitea, BookStack, Mattermost", 980, 160, 360, 100, { icon: "box" }],
      ["ext", "remote MCP server, such as DeepWiki", 980, 560, 360, 100, { icon: "globe" }],
    ],
    edges: [
      ["exec-gw", ["exec", "right", 0.5], ["gw", "left", 0.5], { shape: "straight" }],
      ["gw-own", ["gw", "right", 0.3], ["own", "left", 0.5], { label: "in process, _meta: requester and run", shape: "bezier", lx: 885, ly: 300 }],
      ["gw-ext", ["gw", "right", 0.7], ["ext", "left", 0.5], { label: "HTTPS, no _meta; risk and audience from config", shape: "bezier", lx: 885, ly: 560 }],
    ],
    beats: [
      { at: 1.8, focus: ["gw", "ext", "gw-ext"], caption: "Remote servers get no identity. Their risk comes from team config." },
    ],
  },

  states: {
    doc: ARCH, heading: "Execution model", dur: 6,
    nodes: [
      ["start", "", 30, 422, 20, 20, { tone: "dot" }],
      ["Queued", "Queued", 190, 395, 200, 74, { tone: "state" }],
      ["Running", "Running", 610, 395, 220, 74, { tone: "state" }],
      ["Waiting", "Waiting", 400, 150, 200, 74, { tone: "state" }],
      ["Done", "Done", 1030, 220, 180, 74, { tone: "state" }],
      ["Failed", "Failed", 1030, 620, 180, 74, { tone: "state" }],
      ["end1", "", 1290, 247, 20, 20, { tone: "dot", end: true }],
      ["end2", "", 1290, 647, 20, 20, { tone: "dot", end: true }],
    ],
    edges: [
      ["s-q", ["start", "right", 0.5], ["Queued", "left", 0.5], { label: "event accepted", shape: "straight", lx: 115, ly: 384 }],
      ["q-r", ["Queued", "right", 0.5], ["Running", "left", 0.5], { label: "worker claims the job", shape: "straight" }],
      ["r-r", ["Running", "top", 0.72], ["Running", "top", 0.92], { label: "step finished, state saved", shape: "loop", lx: 790, ly: 268 }],
      ["r-w", ["Running", "top", 0.2], ["Waiting", "right", 0.5], { label: "needs an approval or\na late tool result", align: "right", lx: 640, ly: 300 }],
      ["w-q", ["Waiting", "left", 0.5], ["Queued", "top", 0.5], { label: "answer arrives", lx: 290, ly: 290 }],
      ["r-q", ["Running", "bottom", 0.3], ["Queued", "bottom", 0.5], { label: "worker crashed, job claimed again", offset: 50 }],
      ["r-d", ["Running", "right", 0.3], ["Done", "left", 0.5], { label: "reply posted", centerX: 940, lx: 940, ly: 330 }],
      ["r-f", ["Running", "right", 0.7], ["Failed", "left", 0.5], { label: "out of budget, or an error\nthat can't be retried", centerX: 940, lx: 940, ly: 560 }],
      ["d-e", ["Done", "right", 0.5], ["end1", "left", 0.5], { shape: "straight" }],
      ["f-e", ["Failed", "right", 0.5], ["end2", "left", 0.5], { shape: "straight" }],
    ],
    beats: [
      { at: 1.8, focus: ["Running", "Queued", "r-q"], caption: "A crashed run goes back to the queue and resumes." },
    ],
  },

  components: {
    doc: ARCH, heading: "Components", dur: 6,
    nodes: [
      ["APP", "Platform app", 30, 36, 1316, 584, { tone: "group" }],
      ["CH", "Chat adapter (Mattermost)", 60, 90, 310, 70, { icon: "chat" }],
      ["EV", "Events and jobs", 60, 300, 310, 70, { icon: "queue" }],
      ["EX", "Execution: workers, agent loop", 460, 284, 360, 104, { tone: "core", icon: "core" }],
      ["MGMT", "Management: specs, policies, skills", 900, 90, 400, 70, { icon: "file" }],
      ["OT", "Telemetry with redaction", 900, 300, 270, 70, { icon: "trace" }],
      ["MG", "Model gateway", 380, 500, 220, 70, { icon: "spark" }],
      ["TG", "Tool gateway", 680, 500, 240, 70, { icon: "gate" }],
      ["PO", "Policy", 1120, 500, 160, 70, { icon: "shield" }],
      ["DB", "Postgres: events, jobs, run state, audit log, secrets", 20, 690, 330, 96, { icon: "db" }],
      ["LLM", "LLM provider or scripted fake", 370, 690, 250, 96, { tone: "minor", icon: "spark" }],
      ["MCP", "MCP servers, inside the worker: Gitea, Redmine, BookStack, Mattermost", 660, 690, 660, 96, { icon: "box" }],
    ],
    edges: [
      ["CH-EV", ["CH", "bottom", 0.5], ["EV", "top", 0.5], { shape: "straight" }],
      ["EV-EX", ["EV", "right", 0.5], ["EX", "left", 0.5], { shape: "straight" }],
      ["MGMT-EX", ["MGMT", "bottom", 0.1], ["EX", "top", 0.75], { centerY: 225 }],
      ["MGMT-PO", ["MGMT", "bottom", 0.75], ["PO", "top", 0.5], { shape: "straight" }],
      ["EX-CH", ["EX", "top", 0.3], ["CH", "right", 0.5], { label: "progress, approvals,\nreplies", lx: 474, ly: 125 }],
      ["EX-MG", ["EX", "bottom", 0.2], ["MG", "top", 0.6909], { shape: "straight" }],
      ["EX-TG", ["EX", "bottom", 0.85], ["TG", "top", 0.3583], { shape: "straight" }],
      ["TG-PO", ["TG", "right", 0.5], ["PO", "left", 0.5], { label: "allow, deny or\nneeds approval", shape: "straight" }],
      ["TG-MCP", ["TG", "bottom", 0.5], ["MCP", "top", 0.2121], { shape: "straight" }],
      ["MG-LLM", ["MG", "bottom", 0.5], ["LLM", "top", 0.48], { shape: "straight" }],
      ["EX-DB", ["EX", "bottom", 0.05], ["DB", "top", 0.88], { centerY: 445 }],
      ["EV-DB", ["EV", "bottom", 0.5], ["DB", "top", 0.5455], { shape: "straight" }],
      ["EX-OT", ["EX", "right", 0.5], ["OT", "left", 0.5], { shape: "straight", dotted: true }],
    ],
    beats: [
      { at: 1.8, focus: ["EX", "TG", "PO", "OT", "EX-TG", "TG-PO", "EX-OT"],
        caption: "Tool calls pass a policy check. Telemetry is redacted." },
    ],
  },
};

// The text of a doc's first Mermaid block under `## heading`, with labels' line breaks and
// quoting flattened so a label compares as plain text.
function mermaidBlock(root, doc, heading) {
  const md = readFileSync(join(root, doc), "utf8");
  const at = md.indexOf(`\n## ${heading}\n`);
  if (at < 0) throw new Error(`${doc}: no section "${heading}"`);
  const m = /```mermaid\n([\s\S]*?)```/.exec(md.slice(at));
  if (!m) throw new Error(`${doc} "${heading}": no Mermaid block`);
  return m[1].replace(/<br\s*\/?>/g, " ").replace(/\s+/g, " ");
}

const flat = (s) => s.replace(/\s+/g, " ").trim();

// Every node, participant, edge and message label must appear in the doc's block.
export function checkLabels(root) {
  for (const [name, d] of Object.entries(DIAGRAMS)) {
    const block = mermaidBlock(root, d.doc, d.heading);
    const labels = d.sequence
      ? [...d.participants.map((p) => p[1]), ...d.steps.filter((s) => s.length >= 2 && s[0] !== "end").map((s) => (s.length === 2 ? s[1] : s[3]))]
      : [...d.nodes.map((n) => n[1]), ...d.nodes.map((n) => n[6]?.sub), ...d.edges.map((e) => e[3]?.label)];
    for (const l of labels.filter(Boolean)) {
      if (!block.includes(flat(l))) throw new Error(`diagram ${name}: "${l}" isn't in ${d.doc} "${d.heading}"; the film must use the doc's labels`);
    }
  }
}

// The film's diagrams, redrawn from Mermaid blocks in the docs as React Flow graphs (flow.mjs
// renders them) and one sequence diagram. checkLabels() fails the build when a label isn't in its
// block, so the film can't drift from the docs:
// - `overview` is README's "How it works": the target connector set (D44). README marks the
//   connectors that aren't built; the film shows them without the mark, on purpose.
// - the others are docs/ARCHITECTURE.md's, which show the real design. Labels may be shortened
//   (the check is a substring check), which is how they leave out the connector names.
//
// Coordinates are pixels in the diagram board's picture area (1376x860). Nodes:
//   [id, label, x, y, w, h, opts]   opts.tone: core | normal | minor | state | dot | group
// Edges: from/to are [node, side, fraction along the side]. opts: label, shape (step | bezier |
// straight | loop), centerX/centerY (where a step bends), lx/ly/align (label position), both
// (arrows at both ends), dotted.
// Beats: { at, focus: [ids], caption } seconds from the diagram's start. Everything not in focus
// dims while a beat holds.

import { readFileSync } from "node:fs";
import { join } from "node:path";

const ARCH = "docs/ARCHITECTURE.md";
const README = "README.md";

const tool = (id, label, x, y, icon) => [id, label, x, y, 300, 50, { icon, small: true }];

export const DIAGRAMS = {
  overview: {
    doc: README, heading: "How it works", dur: 17,
    nodes: [
      ["CHAT", "Chat", 30, 40, 300, 380, { tone: "group" }],
      tool("MM", "Mattermost", 45, 96, "chat"),
      tool("SL", "Slack", 45, 174, "chat"),
      tool("MT", "Microsoft Teams", 45, 252, "chat"),
      tool("DC", "Discord", 45, 330, "chat"),
      ["SF", "Schedule file", 45, 540, 270, 60, { icon: "file" }],
      ["PL", "Platform", 400, 120, 500, 560, { tone: "group" }],
      ["RUN", "Runs: saved at every step, resumed after a crash", 430, 176, 440, 100, { tone: "core", icon: "core" }],
      ["GW", "Tool gateway: policy check, approval if needed", 430, 356, 440, 96, { icon: "gate" }],
      ["DB", "Postgres: run state and audit log", 430, 560, 440, 80, { icon: "db" }],
      ["GIT", "Git", 1000, 12, 344, 250, { tone: "group" }],
      tool("GT", "Gitea", 1022, 56, "git"),
      tool("GH", "GitHub", 1022, 124, "git"),
      tool("GL", "GitLab", 1022, 192, "git"),
      ["TIX", "Tickets", 1000, 282, 344, 250, { tone: "group" }],
      tool("RM", "Redmine", 1022, 326, "ticket"),
      tool("LN", "Linear", 1022, 394, "ticket"),
      tool("JR", "Jira", 1022, 462, "ticket"),
      ["DOCS", "Docs", 1000, 552, 344, 300, { tone: "group" }],
      tool("BS", "BookStack", 1022, 596, "book"),
      tool("WJ", "Wiki.js", 1022, 658, "book"),
      tool("CF", "Confluence", 1022, 720, "book"),
      tool("NO", "Notion", 1022, 782, "book"),
      ["LLM", "LLM provider", 430, 740, 210, 64, { tone: "minor", icon: "spark" }],
      ["PH", "Arize Phoenix", 660, 740, 210, 64, { tone: "minor", icon: "trace" }],
    ],
    edges: [
      ["CHAT-RUN", ["CHAT", "right", 0.37], ["RUN", "left", 0.5], { label: "mentions and DMs in,\nanswers and\napproval cards out", shape: "bezier", both: true, lx: 365, ly: 84 }],
      ["SF-RUN", ["SF", "right", 0.5], ["RUN", "left", 0.8], { label: "cron", lx: 372, ly: 520 }],
      ["RUN-GW", ["RUN", "bottom", 0.5], ["GW", "top", 0.5], { shape: "straight" }],
      ["RUN-DB", ["RUN", "left", 0.2], ["DB", "left", 0.5], { centerX: 412 }],
      ["GW-GIT", ["GW", "right", 0.2], ["GIT", "left", 0.5], { label: "as the requester,\nor the agent's bot", shape: "bezier", lx: 935, ly: 300 }],
      ["GW-TIX", ["GW", "right", 0.5], ["TIX", "left", 0.5], { shape: "bezier" }],
      ["GW-DOCS", ["GW", "right", 0.8], ["DOCS", "left", 0.5], { shape: "bezier" }],
      ["RUN-LLM", ["RUN", "right", 0.75], ["LLM", "top", 0.5], { label: "model calls", centerX: 930, centerY: 700, lx: 600, ly: 712 }],
      ["RUN-PH", ["RUN", "right", 0.95], ["PH", "top", 0.5], { label: "redacted traces", dotted: true, centerX: 950, centerY: 714, lx: 800, ly: 712 }],
    ],
    beats: [
      { at: 3.0, focus: ["CHAT", "MM", "SL", "MT", "DC", "SF", "RUN", "CHAT-RUN", "SF-RUN"],
        caption: "People ask in chat. Schedules start runs too." },
      { at: 7.4, focus: ["RUN", "GW", "GIT", "TIX", "DOCS", "RUN-GW", "GW-GIT", "GW-TIX", "GW-DOCS", "GT", "GH", "GL", "RM", "LN", "JR", "BS", "WJ", "CF", "NO"],
        caption: "Agents use git, ticket and docs tools through one gateway." },
      { at: 12.2, focus: ["RUN", "DB", "LLM", "PH", "RUN-DB", "RUN-LLM", "RUN-PH"],
        caption: "Run state and the audit log in Postgres; redacted traces in Phoenix." },
    ],
  },

  components: {
    doc: ARCH, heading: "Components", dur: 13.3,
    nodes: [
      ["APP", "Platform app", 30, 36, 1316, 584, { tone: "group" }],
      ["CH", "Chat connector", 60, 90, 310, 70, { icon: "chat" }],
      ["EV", "Events and jobs", 60, 300, 310, 70, { icon: "queue" }],
      ["EX", "Execution: workers, agent loop", 460, 284, 360, 104, { tone: "core", icon: "core" }],
      ["MGMT", "Management: specs, policies", 900, 90, 400, 70, { icon: "file" }],
      ["OT", "Telemetry with redaction", 900, 300, 300, 70, { icon: "trace" }],
      ["MG", "Model gateway", 380, 500, 220, 70, { icon: "spark" }],
      ["TG", "Tool gateway", 680, 500, 240, 70, { icon: "gate" }],
      ["PO", "Policy", 1120, 500, 160, 70, { icon: "shield" }],
      ["DB", "Postgres: events, jobs, run state, audit log, secrets", 20, 690, 330, 96, { icon: "db" }],
      ["LLM", "LLM provider or scripted fake", 370, 690, 250, 96, { tone: "minor", icon: "spark" }],
      ["MCP", "MCP servers of the enabled connectors, inside the worker", 660, 690, 660, 96, { icon: "box" }],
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
      { at: 2.6, focus: ["EX", "MG", "TG", "EX-MG", "EX-TG", "MGMT", "MGMT-EX"],
        caption: "One app: an API role, and a worker running the agent loop." },
      { at: 7.6, focus: ["TG", "PO", "MCP", "TG-PO", "TG-MCP"],
        caption: "Every tool call passes policy, then the connector's MCP server." },
    ],
  },

  lifecycle: {
    doc: ARCH, heading: "Request lifecycle", dur: 12, sequence: true,
    // [id, label, x of the lifeline]
    participants: [
      ["U", "Requester", 110], ["MM", "Chat tool", 302], ["CA", "Chat connector", 494], ["EX", "Execution", 686],
      ["MG", "Model gateway", 878], ["TG", "Tool gateway", 1070], ["S", "Git, tickets or docs tool", 1262],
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
      { at: 2.6, focus: ["U", "MM", "CA", "EX", "m1", "m2", "m3", "m4"],
        caption: "A mention becomes one queued run." },
      { at: 6.4, focus: ["EX", "MG", "TG", "S", "m5", "m6", "m7", "m8", "m14", "m15", "m16"],
        caption: "The thread is the context. Each call is checked, then made as the requester." },
    ],
  },

  states: {
    doc: ARCH, heading: "Execution model", dur: 10.5,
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
      { at: 2.0, focus: ["Running", "Waiting", "Queued", "r-w", "w-q", "r-r"],
        caption: "State is saved every step. Waits hold no worker." },
      { at: 6.0, focus: ["Running", "Queued", "Failed", "r-q", "r-f"],
        caption: "Crashed jobs are claimed again. Limits on steps, tokens, cost and time." },
    ],
  },
};

// The text of a doc's first Mermaid block under `## heading`, with labels' line breaks and
// quoting flattened so a label compares as plain text.
export function mermaidBlock(root, doc, heading) {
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
      : [...d.nodes.map((n) => n[1]), ...d.edges.map((e) => e[3]?.label)];
    for (const l of labels.filter(Boolean)) {
      if (!block.includes(flat(l))) throw new Error(`diagram ${name}: "${l}" isn't in ${d.doc} "${d.heading}"; the film must use the doc's labels`);
    }
  }
}

// The tools README's diagram names, without the marks for the ones not built yet. Every tool the
// film names on screen must be one of them, so the film and README can't drift (D44).
export function readmeTools(root) {
  const block = mermaidBlock(root, README, "How it works");
  const names = new Set();
  for (const m of block.matchAll(/\b[A-Z]{2}\["([^"]+)"\]/g)) names.add(m[1].replace(/ \((planned|built, not live-tested)\)$/, ""));
  return names;
}

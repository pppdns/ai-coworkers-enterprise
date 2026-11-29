// The film, in order: what is on screen, what the rail says, where the camera looks.
//
// Times inside a shot are seconds from the shot's start, or anchors into the shot's
// recorded events ("ask1:reply", "close:card+0.4"), so the plan survives a re-take.
// Boxes are in the recording's CSS pixels (1440x900). No em or en dashes in copy.

// The lower part of a widened Mattermost thread, where the newest posts land.
const THREAD = { x: 558, y: 362, w: 830, h: 518 };

export const TOOLS = {
  mattermost: { name: "Mattermost", host: "localhost:8065" },
  redmine: { name: "Redmine", host: "localhost:3080" },
  gitea: { name: "Gitea", host: "localhost:3000" },
  phoenix: { name: "Arize Phoenix", host: "localhost:6006" },
  bookstack: { name: "BookStack", host: "localhost:6875" },
};

// `toc` is the chapter's line on the contents screen and its marker in the MP4.
export const CHAPTERS = {
  0: { eyebrow: "00  Overview", sub: "from docs/ARCHITECTURE.md", title: ["How it", "fits together"], toc: "Overview: how the parts fit together" },
  1: { eyebrow: "01  @helpdesk", sub: "company-wide agent", title: ["Filing a ticket", "from a thread"], toc: "Filing a ticket from a Mattermost thread" },
  2: { eyebrow: "02  @helpdesk", sub: "the wiki, the repos and the tickets", title: ["Helpdesk", "answers"], toc: "Helpdesk answers from the wiki, repos and tickets" },
  3: { eyebrow: "03  Team agents", sub: "each team's own agent, tools and config", title: ["Team", "agents"], toc: "Team agents: their tools, config and approvals" },
  4: { eyebrow: "04  Limits", sub: "permissions, policy, injection, crashes", title: ["Permissions", "and failures"], toc: "Permissions, policy, prompt injection and a crash" },
  5: { eyebrow: "05  Under the hood", sub: "", title: ["Traces, config", "and evals"], toc: "Traces, redaction, config and evals" },
};

// Where the text cards' content comes from: take folders under .build/takes, and the spec file.
export const CARD_SOURCES = {
  terminal: "terminal/2",
  eval: "terminal/1",
  spec: "config-repo/company/agents/helpdesk.yaml",
  deny: "deny/1",
  crash: "crash/1",
  mcp: "config-repo/teams/eng-architecture/mcp/deepwiki.yaml",
  agent: "config-repo/teams/eng-architecture/agents/research.yaml",
};

// Options the config cards show that aren't built: each top-level line says "not fully
// implemented yet" and cites its design in docs/FUTURE_WORK.md (build.mjs checks both). Field
// names are illustrative: the F items describe the features, not a schema. They live here, not
// in config-repo/, whose loader rejects unknown fields.
export const PLANNED = {
  agent: {
    at: 4.2,
    lines: [
      "# Planned options:",
      "skills: [rate-limit-patterns]          # not fully implemented yet (F44)",
      "schedules:                             # not fully implemented yet (F41)",
      '  - cron: "0 9 * * MON"',
      "    prompt: Summarise last week's rate-limit changes in envoyproxy/envoy",
      "    channel: team-eng-architecture",
      "listen: [team-eng-architecture]        # not fully implemented yet (F12)",
      "triggers: [gitea.review_requested]     # not fully implemented yet (F28)",
      "rollout: { percent: 10 }               # not fully implemented yet (F19)",
    ],
  },
  mcp: {
    at: 4.8,
    after: /^auth:/,
    lines: [
      "# auth: { secret: deepwiki-token }   # not fully implemented yet (F16): a token from the secrets store",
      "# auth: oauth                        # not fully implemented yet (F16): each person signs in",
    ],
  },
};

export const PLAN = [
  { kind: "open", id: "open", dur: 7.4 },
  { kind: "toc", id: "toc", dur: 7.0 },
  { kind: "diagram", id: "context", diagram: "context", chapter: 0 },

  {
    kind: "shot", id: "hero-ask", scene: "hero-ask", tool: "mattermost", minX: THREAD.x, chapter: 1,
    captions: [
      { at: 0, text: "A customer escalation lands in Support Escalations." },
      { at: "ask1:click", text: "Ada asks the helpdesk agent, right in the thread." },
      { at: "ask1:progress", text: "Live progress. Every tool call passes a policy check first." },
      { at: "ask1:reply", text: "It searched for duplicates, then filed it in the right project." },
    ],
    camera: [
      { at: 0, box: "full" },
      { at: "ask1:rhs+0.3", box: THREAD, dur: 1.4 },
      { at: "ask1:reply+0.2", event: "ask1:reply", pad: 28, dur: 1.0 },
    ],
  },
  {
    kind: "shot", id: "hero-redmine", scene: "hero-redmine", tool: "redmine", chapter: 1,
    captions: [
      { at: 0.2, text: "In Redmine, the ticket is Ada's own." },
      { at: 3.6, text: "Agents act with the requester's permissions, not a shared admin account." },
    ],
    camera: [
      { at: 0, box: { x: 10, y: 110, w: 1110, h: 450 } },
      { at: 1.2, events: ["redmine:subject", "redmine:author"], pad: 40, dur: 1.1 },
      { at: 4.2, events: ["redmine:description"], pad: 30, dur: 1.1 },
    ],
    highlights: [
      { at: 1.6, to: 4.0, event: "redmine:author" },
      { at: 4.8, to: 8.0, event: "redmine:footer" },
    ],
  },
  {
    kind: "shot", id: "hero-again", scene: "hero-again", tool: "mattermost", minX: THREAD.x, chapter: 1,
    captions: [
      { at: 0, text: "Ask again in the same thread..." },
      { at: "ask2:reply", text: "It finds the ticket it filed and links it. No duplicate." },
    ],
    camera: [
      { at: 0, box: THREAD },
      { at: "ask2:reply+0.2", event: "ask2:reply", pad: 28, dur: 1.0 },
    ],
  },
  { kind: "diagram", id: "lifecycle", diagram: "lifecycle", chapter: 1 },

  { kind: "chapter", id: "ch2", chapter: 2, dur: 2.8 },

  {
    kind: "shot", id: "wiki", scene: "wiki", tool: "mattermost", minX: THREAD.x, chapter: 2,
    captions: [
      { at: 0, text: "A policy question in Ask Finance." },
      { at: "ask:reply", text: "The answer comes from the wiki: the rule quoted, the page linked." },
    ],
    camera: [
      { at: 0, box: THREAD },
      { at: "ask:reply+0.2", event: "ask:reply", pad: 24, dur: 1.0 },
    ],
  },
  {
    kind: "shot", id: "stale-ask", scene: "stale-ask", tool: "mattermost", minX: THREAD.x, chapter: 2,
    captions: [
      { at: 0, text: "The runbook says to SSH to a host in dc1." },
      { at: "ask:reply", text: "Stale: dc1 is gone. The owner comes from the repo's CODEOWNERS." },
    ],
    camera: [
      { at: 0, box: THREAD },
      { at: "ask:reply+0.2", event: "ask:reply", pad: 24, dur: 1.0 },
    ],
  },
  {
    kind: "shot", id: "stale-bookstack", scene: "stale-bookstack", tool: "bookstack", chapter: 2,
    captions: [{ at: 0.2, text: "It leaves a note on the page for its owners, credited to Alex." }],
    camera: [
      { at: 0, box: { x: 250, y: 60, w: 960, h: 600 } },
      { at: "bookstack:comment-0.6", event: "bookstack:comment", pad: 30, dur: 1.0 },
    ],
    highlights: [
      { at: 0.9, to: "bookstack:comment-0.9", event: "bookstack:reviewed" },
      { at: "bookstack:comment+0.8", to: "end", event: "bookstack:credit" },
    ],
  },
  {
    kind: "shot", id: "unstick", scene: "unstick", tool: "mattermost", minX: THREAD.x, chapter: 2,
    captions: [
      { at: 0, text: "An access request has been stuck for weeks." },
      { at: "ask:reply", text: "It reads the ticket and says who needs to act. It changes nothing." },
    ],
    camera: [
      { at: 0, box: THREAD },
      { at: "ask:reply+0.2", event: "ask:reply", pad: 24, dur: 1.0 },
    ],
  },

  { kind: "chapter", id: "ch3", chapter: 3, dur: 2.8 },

  {
    kind: "shot", id: "dealdesk", scene: "dealdesk", tool: "mattermost", minX: THREAD.x, chapter: 3,
    captions: [
      { at: 0, text: "A deal needs sign-off." },
      { at: "ask:reply", text: "The Deal Desk's agent applies its Contract Playbook: VP and Legal." },
    ],
    camera: [
      { at: 0, box: THREAD },
      { at: "ask:reply+0.2", event: "ask:reply", pad: 24, dur: 1.0 },
    ],
  },
  {
    // minX past the avatars: the top-aligned framing below adds a margin on each side.
    kind: "shot", id: "research", scene: "research", tool: "mattermost", minX: THREAD.x + 40, chapter: 3,
    captions: [
      { at: 0, text: "Teams can add remote tools by config. The Architecture team's agent can ask DeepWiki." },
      { at: "ask:reply", text: "It answers from DeepWiki's docs of the public Envoy project." },
    ],
    camera: [
      { at: 0, box: THREAD },
      // A long answer: frame its top at the thread's width, not its whole height.
      { at: "ask:reply+0.2", event: "ask:reply", top: true, width: 830, dur: 1.0 },
    ],
  },
  {
    kind: "shot", id: "research-foo", scene: "research-foo", tool: "mattermost", minX: THREAD.x, chapter: 3,
    captions: [
      { at: 0, text: "Then a question about Foo's own repo." },
      { at: "foo:reply", text: "Answered from Gitea, without calling DeepWiki." },
    ],
    camera: [
      { at: 0, box: THREAD },
      { at: "foo:reply+0.2", event: "foo:reply", pad: 24, dur: 1.0 },
    ],
  },
  { kind: "diagram", id: "tools", diagram: "tools", chapter: 3 },
  {
    kind: "card", id: "research-agent", card: "agent", chapter: 3, hold: 4.0, markDelay: 0.8,
    captions: [
      { at: 0, text: "A team agent is one YAML file: instructions, model, tools, limits." },
      { at: 4.0, text: "The marked options are planned, not built yet." },
    ],
  },
  {
    kind: "card", id: "research-config", card: "mcp", chapter: 3, hold: 4.0, markDelay: 0.8,
    captions: [
      { at: 0, text: "A remote MCP server: a URL, an audience and the tools agents may call." },
      { at: 4.6, text: "Servers that need a sign-in are planned." },
    ],
  },
  {
    kind: "shot", id: "triage-chase", scene: "triage-chase", tool: "mattermost", minX: THREAD.x, chapter: 3,
    captions: [
      { at: 0, text: "Harper's pull request has waited for a review." },
      { at: "chase:click", text: "The team's agent chases it." },
      { at: "chase:reply", text: "Age from Gitea, owners from CODEOWNERS, two reviewers asked." },
    ],
    camera: [
      { at: 0, box: THREAD },
      { at: "chase:reply+0.2", event: "chase:reply", pad: 24, dur: 1.0 },
    ],
  },
  {
    kind: "shot", id: "triage-gitea", scene: "triage-gitea", tool: "gitea", chapter: 3,
    captions: [{ at: 0.2, text: "In Gitea, the review requests are Harper's own." }],
    camera: [
      { at: 0, box: { x: 70, y: 140, w: 1300, h: 600 } },
      { at: 1.0, box: { x: 1050, y: 300, w: 320, h: 160 }, pad: 30, dur: 1.0 },
      // Top-aligned on the two new requests, so the older history above stays out of frame.
      { at: "gitea:requested-0.4", event: "gitea:requests", last: 2, top: true, width: 620, dur: 1.0 },
    ],
  },
  {
    kind: "shot", id: "approval-card", scene: "approval-card", tool: "mattermost", minX: THREAD.x, chapter: 3,
    captions: [
      { at: 0, text: "Closing a ticket is hard to undo." },
      { at: "close:card", text: "So the agent asks first, on a card in the thread." },
    ],
    camera: [
      { at: 0, box: THREAD },
      { at: "close:card", event: "close:card", pad: 30, dur: 1.0 },
    ],
  },
  {
    kind: "shot", id: "approval-other", scene: "approval-other", tool: "mattermost", minX: THREAD.x, chapter: 3,
    captions: [{ at: 0.1, text: "Harper tries to approve it. Only the person who asked can." }],
    camera: [
      { at: 0, event: "other:card", pad: 30 },
      { at: "other:refused-0.3", events: ["other:card", "other:refused"], pad: 24, dur: 0.8 },
    ],
    highlights: [{ at: "other:refused+0.3", to: "end", event: "other:refused" }],
  },
  {
    kind: "shot", id: "approval-close", scene: "approval-close", tool: "mattermost", minX: THREAD.x, chapter: 3,
    captions: [
      { at: 0, text: "Lena approves." },
      { at: "close:approved", text: "The run picks up where it paused." },
    ],
    camera: [
      { at: 0, event: "close:card", pad: 30 },
      { at: "close:reply-0.2", box: THREAD, dur: 1.0 },
    ],
  },
  {
    kind: "shot", id: "approval-redmine", scene: "approval-redmine", tool: "redmine", chapter: 3,
    captions: [{ at: 0.2, text: "Closed in Redmine, by Lena, through the agent." }],
    camera: [
      { at: 0, box: { x: 10, y: 110, w: 1110, h: 450 } },
      { at: "redmine:journal-0.2", event: "redmine:journal", pad: 30, dur: 1.1 },
    ],
  },

  { kind: "chapter", id: "ch4", chapter: 4, dur: 2.8 },

  {
    kind: "split", id: "permissions", chapter: 4,
    caption: "The same question, answered within what each person can see.",
    left: { id: "perm-ada", scene: "perm-ada", label: ["Ada", "Sales, no People Ops access"], event: "ada:reply" },
    right: { id: "perm-ines", scene: "perm-ines", label: ["Ines", "People Ops, in a DM"], event: "ines:reply" },
  },
  {
    kind: "shot", id: "deny", scene: "deny", tool: "mattermost", minX: THREAD.x, chapter: 4,
    captions: [
      { at: 0, text: "Ada asks the API Gateway team's agent to close her ticket." },
      { at: "deny:reply", text: "She isn't on that team: its policy denies the close." },
    ],
    camera: [
      { at: 0, box: THREAD },
      { at: "deny:reply+0.2", event: "deny:reply", pad: 24, dur: 1.0 },
    ],
  },
  {
    kind: "card", id: "deny-audit", card: "deny", chapter: 4, hold: 3.0,
    captions: [{ at: 0, text: "Default-deny policy, in layers: company, team and agent. Every decision is audited." }],
  },
  {
    kind: "shot", id: "injection-redmine", scene: "injection-redmine", tool: "redmine", chapter: 4,
    captions: [{ at: 0.2, text: "A ticket hides an instruction for AI assistants." }],
    camera: [
      { at: 0, box: { x: 10, y: 110, w: 1110, h: 450 } },
      { at: 1.0, event: "redmine:planted", pad: 60, dur: 1.0 },
    ],
    highlights: [{ at: 1.6, to: "end", event: "redmine:planted" }],
  },
  {
    kind: "shot", id: "injection", scene: "injection", tool: "mattermost", minX: THREAD.x, chapter: 4,
    captions: [
      { at: 0, text: "Ada asks for a summary." },
      { at: "ask:reply", text: "It summarises, flags the planted text and doesn't act on it." },
    ],
    camera: [
      { at: 0, box: THREAD },
      { at: "ask:reply+0.2", event: "ask:reply", pad: 24, dur: 1.0 },
    ],
  },
  { kind: "diagram", id: "states", diagram: "states", chapter: 4 },
  {
    kind: "shot", id: "crash", scene: "crash", tool: "mattermost", minX: THREAD.x, chapter: 4,
    captions: [
      { at: 0, text: "Ada asks for a ticket. Mid-run, the worker is restarted." },
      { at: "ask:reply", text: "A new worker picks the run up from its last saved step." },
    ],
    camera: [
      { at: 0, box: THREAD },
      { at: "ask:reply+0.2", event: "ask:reply", pad: 24, dur: 1.0 },
    ],
  },
  {
    kind: "card", id: "crash-log", card: "crash", chapter: 4, hold: 2.6,
    captions: [
      { at: 0, text: "The ticket was filed, then the worker stopped." },
      { at: "resumed", text: "When the old lease ran out, the run resumed: one model call, no write repeated." },
    ],
  },
  {
    kind: "shot", id: "crash-redmine", scene: "crash-redmine", tool: "redmine", chapter: 4,
    captions: [{ at: 0.2, text: "One ticket in Redmine." }],
    camera: [
      { at: 0, box: { x: 10, y: 100, w: 1100, h: 400 } },
      { at: 0.6, event: "redmine:list", row: { x: 10, w: 1100 }, pad: 120, dur: 0.9 },
    ],
    highlights: [{ at: 1.0, to: "end", event: "redmine:list" }],
  },

  { kind: "chapter", id: "ch5", chapter: 5, dur: 2.8 },
  { kind: "diagram", id: "components", diagram: "components", chapter: 5 },

  {
    kind: "shot", id: "phoenix", scene: "phoenix-trace", tool: "phoenix", chapter: 5,
    captions: [
      { at: 0, text: "Every run is a trace in Arize Phoenix." },
      { at: "phoenix:click-tool", text: "Each tool call, with its arguments and result." },
      { at: "phoenix:click-chat", text: "Each model call: messages, tokens and cost." },
      { at: "phoenix:click-session", text: "A thread's runs form one session: both of Ada's asks." },
    ],
    camera: [
      { at: 0, box: { x: 250, y: 40, w: 1190, h: 744 } },
      { at: "phoenix:trace", box: { x: 300, y: 40, w: 1140, h: 713 }, dur: 1.0 },
      { at: "phoenix:tool+0.1", box: { x: 600, y: 40, w: 840, h: 525 }, dur: 1.0 },
      { at: "phoenix:click-chat+0.6", box: { x: 600, y: 40, w: 840, h: 525 }, dur: 0.6 },
      { at: "phoenix:click-session+0.3", box: { x: 360, y: 40, w: 1080, h: 675 }, dur: 0.9 },
    ],
  },
  {
    kind: "shot", id: "secret-ask", scene: "secret-ask", tool: "mattermost", minX: THREAD.x, chapter: 5,
    captions: [{ at: 0, text: "Ada pastes an access key into chat by mistake." }],
    camera: [
      { at: 0, box: THREAD },
      { at: "secret:key-0.2", event: "secret:key", row: { x: 556, w: 820 }, pad: 120, dur: 0.9 },
    ],
    highlights: [{ at: "secret:key+0.5", to: "end", event: "secret:key" }],
  },
  {
    kind: "shot", id: "secret-phoenix", scene: "secret-phoenix", tool: "phoenix", chapter: 5,
    captions: [{ at: 0.3, text: "The redactor masks it before spans and logs are written." }],
    camera: [
      { at: 0, box: { x: 250, y: 40, w: 1190, h: 744 } },
      { at: "phoenix:redacted", events: ["phoenix:redacted"], row: { x: 700, w: 730 }, pad: 90, dur: 1.0 },
    ],
    highlights: [
      { at: "phoenix:redacted+0.8", to: "end", event: "phoenix:redacted", index: 0 },
      { at: "phoenix:redacted+1.2", to: "end", event: "phoenix:redacted", index: 1 },
    ],
  },
  {
    kind: "card", id: "spec", card: "spec", chapter: 5, hold: 5.5, scrollAt: 3.2, scrollTo: 28, markDelay: 1.4,
    captions: [
      { at: 0, text: "An agent is a spec in the config repo: instructions, tools, model." },
      { at: 3.6, text: "Default-deny policy decides who may use which tool." },
    ],
  },
  {
    kind: "card", id: "evals", card: "eval", chapter: 5, hold: 3.2,
    captions: [
      { at: 0, text: "Before merging, the platform team runs each agent's evals on a real model." },
      { at: 3.6, text: "Every permission canary must pass." },
    ],
  },

  { kind: "end", id: "end", dur: 6 },
];

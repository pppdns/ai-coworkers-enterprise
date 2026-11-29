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
};

export const CHAPTERS = {
  1: { eyebrow: "01  @helpdesk", sub: "company-wide agent", title: ["A ticket,", "from the thread"] },
  2: { eyebrow: "02  @gateway-triage", sub: "the API Gateway team's agent", title: ["Team agents", "act in your tools"] },
  3: { eyebrow: "03  Under the hood", sub: "", title: ["Traced, audited", "and tested"] },
};

// Where the text cards' content comes from: take folders under .build/takes, and the spec file.
export const CARD_SOURCES = { terminal: "terminal/2", eval: "terminal/1", spec: "config-repo/company/agents/helpdesk.yaml" };

export const PLAN = [
  { kind: "open", id: "open", dur: 7.4 },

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
      { at: 3.6, text: "Agents act with the requester's permissions. No super-user bot." },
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

  { kind: "chapter", id: "ch2", chapter: 2, dur: 2.8 },

  {
    kind: "shot", id: "triage-chase", scene: "triage-chase", tool: "mattermost", minX: THREAD.x, chapter: 2,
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
    kind: "shot", id: "triage-gitea", scene: "triage-gitea", tool: "gitea", chapter: 2,
    captions: [{ at: 0.2, text: "In Gitea, the review requests are Harper's own." }],
    camera: [
      { at: 0, box: { x: 70, y: 140, w: 1300, h: 600 } },
      { at: 1.0, box: { x: 1050, y: 300, w: 320, h: 160 }, pad: 30, dur: 1.0 },
      // Top-aligned on the two new requests, so the older history above stays out of frame.
      { at: "gitea:requested-0.4", event: "gitea:requests", last: 2, top: true, width: 620, dur: 1.0 },
    ],
  },
  {
    kind: "shot", id: "approval-close", scene: "approval-close", tool: "mattermost", minX: THREAD.x, chapter: 2,
    captions: [
      { at: 0, text: "Closing a ticket is hard to undo." },
      { at: "close:card", text: "So the agent asks first. Only Lena can answer." },
      { at: "close:approved", text: "Approved: the run picks up where it paused." },
    ],
    camera: [
      { at: 0, box: THREAD },
      { at: "close:card", event: "close:card", pad: 30, dur: 1.0 },
      { at: "close:reply-0.2", box: THREAD, dur: 1.0 },
    ],
  },
  {
    kind: "shot", id: "approval-redmine", scene: "approval-redmine", tool: "redmine", chapter: 2,
    captions: [{ at: 0.2, text: "Closed in Redmine, by Lena, through the agent." }],
    camera: [
      { at: 0, box: { x: 10, y: 110, w: 1110, h: 450 } },
      { at: "redmine:journal-0.2", event: "redmine:journal", pad: 30, dur: 1.1 },
    ],
  },

  { kind: "chapter", id: "ch3", chapter: 3, dur: 2.8 },

  {
    kind: "shot", id: "phoenix", scene: "phoenix-trace", tool: "phoenix", chapter: 3,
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
    kind: "shot", id: "secret-ask", scene: "secret-ask", tool: "mattermost", minX: THREAD.x, chapter: 3,
    captions: [{ at: 0, text: "Ada pastes an access key into chat by mistake." }],
    camera: [
      { at: 0, box: THREAD },
      { at: "secret:key-0.2", event: "secret:key", row: { x: 556, w: 820 }, pad: 120, dur: 0.9 },
    ],
    highlights: [{ at: "secret:key+0.5", to: "end", event: "secret:key" }],
  },
  {
    kind: "shot", id: "secret-phoenix", scene: "secret-phoenix", tool: "phoenix", chapter: 3,
    captions: [{ at: 0.3, text: "Before anything leaves the platform, the redactor masks it in traces and logs." }],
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
    kind: "card", id: "audit", card: "audit", chapter: 3, hold: 2.6,
    captions: [
      { at: 0, text: "Every step and every policy decision is in the audit log." },
      { at: "denied", text: "Only Ada and the platform admins can read her run." },
    ],
  },
  {
    kind: "card", id: "spec", card: "spec", chapter: 3, hold: 5.5, scrollAt: 3.2, scrollTo: 28, markDelay: 1.4,
    captions: [
      { at: 0, text: "An agent is a spec in the config repo: instructions, tools, model." },
      { at: 3.6, text: "Default-deny policy decides who may use which tool." },
    ],
  },
  {
    kind: "card", id: "evals", card: "eval", chapter: 3, hold: 3.2,
    captions: [
      { at: 0, text: "Evals with a real model gate every change." },
      { at: 2.5, text: "Every permission canary must pass." },
    ],
  },

  { kind: "end", id: "end", dur: 6 },
];

#!/usr/bin/env node
// Writes film/index.html, the HyperFrames composition, from plan.mjs and the cut scenes
// (film/media/scenes.json, from edit/cut.mjs). Run it after every change to the plan or the cut.

import { readFileSync, writeFileSync, mkdirSync, copyFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { PLAN, CHAPTERS, TOOLS, CARD_SOURCES, PLANNED } from "./plan.mjs";
import { auditCard, evalCard, specCard, denyCard, crashCard, mcpCard, agentCard, checkPlanned } from "./cards.mjs";
import { DIAGRAMS, checkLabels } from "./diagrams.mjs";
import { renderDiagram } from "./flow.mjs";

const FILM = dirname(fileURLToPath(import.meta.url));
const DEMO = dirname(FILM);
const SCENES = JSON.parse(readFileSync(join(FILM, "media", "scenes.json"), "utf8"));
const TAKES = join(DEMO, ".build", "takes");
const CARDS = {
  audit: () => auditCard(join(TAKES, CARD_SOURCES.terminal)),
  eval: () => evalCard(join(TAKES, CARD_SOURCES.eval)),
  spec: () => specCard(join(DEMO, "..", CARD_SOURCES.spec)),
  deny: () => denyCard(join(TAKES, CARD_SOURCES.deny)),
  crash: () => crashCard(join(TAKES, CARD_SOURCES.crash)),
  mcp: () => mcpCard(join(DEMO, "..", CARD_SOURCES.mcp), CARD_SOURCES.mcp.replace(/^config-repo\//, ""), PLANNED.mcp),
  agent: () => agentCard(join(DEMO, "..", CARD_SOURCES.agent), CARD_SOURCES.agent.replace(/^config-repo\//, ""), PLANNED.agent),
};
// The film shows the docs' own diagrams and only planned features the docs describe.
checkLabels(join(DEMO, ".."));
checkPlanned(join(DEMO, "..", "docs", "FUTURE_WORK.md"), PLANNED);
const ROW_H = 31; // px per row in a card (film.css .card .body line-height)
const VISIBLE = 26; // rows that fit the card's body

mkdirSync(join(FILM, "vendor"), { recursive: true });
copyFileSync(join(DEMO, "node_modules", "gsap", "dist", "gsap.min.js"), join(FILM, "vendor", "gsap.min.js"));
copyFileSync(join(DEMO, "node_modules", "@xyflow", "react", "dist", "base.css"), join(FILM, "vendor", "xyflow-base.css"));

const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
// Words as spans, so they can enter one by one. Keeps <span class=...> markup in copy.
const wordy = (s) => esc(s).split(/(\s+)/).map((w) => (/^\s+$/.test(w) ? w : `<span class="w" style="display:inline-block">${w}</span>`)).join("");
const t3 = (n) => Math.round(n * 1000) / 1000;

if (/[–—]/.test(JSON.stringify([PLAN, CHAPTERS, DIAGRAMS, PLANNED]))) throw new Error("no em or en dashes in on-screen copy");

// Lay the plan end to end.
let t = 0;
const items = PLAN.map((p) => {
  const card = p.kind === "card" ? CARDS[p.card]() : null;
  if (p.kind === "diagram") p = { ...p, captions: DIAGRAMS[p.diagram].beats.map((b) => ({ at: b.at, text: b.caption })) };
  const dur =
    p.kind === "shot" ? SCENES[p.scene].duration
    : p.kind === "diagram" ? DIAGRAMS[p.diagram].dur
    : p.kind === "split" ? Math.max(SCENES[p.left.scene].duration, SCENES[p.right.scene].duration)
    : card ? card.end + p.hold : p.dur;
  const it = { ...p, start: t3(t), dur: t3(dur), card };
  t += dur + (p.gap ?? 0.1);
  return it;
});
const total = t3(t + 0.4);

// The chapters, as the contents screen, the MP4's chapter markers and the README list them.
const fmt = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const span = (s) => {
  const whole = Math.round(s); // round first, so 119.6 s reads "2 min 0 s", not "1 min 60 s"
  return whole >= 60 ? `${Math.floor(whole / 60)} min ${whole % 60} s` : `${whole} s`;
};
const endItem = items.find((i) => i.kind === "end");
const chapters = Object.entries(CHAPTERS).map(([n, c]) => {
  const first = items.find((i) => String(i.chapter) === n);
  if (!first) throw new Error(`chapter ${n} has nothing in the plan`);
  return { n, name: c.toc, start: first.start };
});
chapters.forEach((c, i) => (c.dur = (chapters[i + 1]?.start ?? endItem.start) - c.start));

const html = [];
const cursorSvg = `<svg class="cursor" viewBox="0 0 26 32"><path d="M2 2 L2 26 L8.5 20 L13 30 L17.5 28 L13 18.5 L22 18.5 Z" fill="#fff" stroke="#111" stroke-width="1.6" stroke-linejoin="round"/></svg>`;

for (const it of items) {
  if (it.kind === "open") {
    html.push(`<section id="open" class="clip card-scene" data-start="${it.start}" data-duration="${it.dur}">
  <div class="line kicker" data-in="0.15">${wordy("Take-home demo")}</div>
  <div class="line display big" data-in="0.45">${wordy("An agent platform")}</div>
  <div class="line display big2" data-in="0.9">${wordy("for")} <span class="w accent" style="display:inline-block">Foo&nbsp;Corp.</span></div>
  <div class="line chips" data-in="2.0">
    <span class="chip"><span class="dot">H</span>@helpdesk <span class="who">company-wide</span></span>
    <span class="chip"><span class="dot">T</span>@gateway-triage <span class="who">a team's own</span></span>
    <span class="chip"><span class="dot">D</span>@deal-desk <span class="who">a team's own</span></span>
  </div>
  <div class="line tools" data-in="3.6">${wordy("They work across Gitea, Redmine and BookStack, with the permissions of the person who asked.")}</div>
</section>`);
  } else if (it.kind === "chapter" || it.kind === "end") {
    if (it.kind === "chapter") {
      const c = CHAPTERS[it.chapter];
      html.push(`<section id="${it.id}" class="clip card-scene chapter" data-start="${it.start}" data-duration="${it.dur}">
  <div class="line eyebrow" data-in="0.1">${wordy(c.eyebrow)}</div>
  <div class="line display t1" data-in="0.3">${wordy(c.title[0])}</div>
  <div class="line display t2 accent" data-in="0.55">${wordy(c.title[1])}</div>
  ${c.sub ? `<div class="line sub" data-in="0.9">${wordy(c.sub)}</div>` : ""}
</section>`);
    } else {
      html.push(`<section id="end" class="clip card-scene" data-start="${it.start}" data-duration="${it.dur}">
  <div class="line kicker" data-in="0.2" data-keep="1">${wordy("Foo Corp agent platform")}</div>
  <div class="line display big" data-in="0.4" data-keep="1">${wordy("Thanks for watching.")}</div>
  <div class="line stack" data-in="1.2" data-keep="1">${wordy("Pydantic AI  ·  MCP  ·  Postgres  ·  Arize Phoenix")}</div>
  <div class="line docs" data-in="1.8" data-keep="1">${wordy("Design and decisions: docs/ARCHITECTURE.md and docs/ASSUMPTIONS.md")}</div>
</section>`);
    }
  } else if (it.kind === "toc") {
    const rows = chapters.map((c, i) => `<div class="trow" data-in="${t3(0.9 + i * 0.22)}"><span class="tn">${c.n.padStart(2, "0")}</span><span class="tname">${esc(c.name)}</span><span class="tat">${fmt(c.start)}</span><span class="tlen">${span(c.dur)}</span></div>`).join("");
    html.push(`<section id="toc" class="clip card-scene toc" data-start="${it.start}" data-duration="${it.dur}">
  <div class="line eyebrow" data-in="0.15">${wordy("In this video")}</div>
  <div class="line trows" data-in="0.9">${rows}</div>
</section>`);
  } else if (it.kind === "diagram") {
    const d = DIAGRAMS[it.diagram];
    html.push(`<section id="dia-${it.id}" class="clip dia" data-start="${it.start}" data-duration="${it.dur}">
  <div class="board"><div class="titlebar"><i></i><i></i><i></i><span class="name">${esc(d.doc)}</span><span class="host">${esc(d.heading)}</span></div>
  <div class="dview">${renderDiagram(it.id, d)}</div><div class="sweep"></div></div>
</section>`);
    it.beats = d.beats;
  } else if (it.kind === "card") {
    const c = it.card;
    // Scroll so the newest row stays in view, or to the row the plan names.
    const scroll = [];
    if (it.scrollTo != null) scroll.push({ at: it.scrollAt, y: -it.scrollTo * ROW_H, dur: 1.6 });
    else c.rows.forEach((r, i) => { if (i >= VISIBLE) scroll.push({ at: r.at, y: -(i - VISIBLE + 1) * ROW_H, dur: 0.12 }); });
    const rows = c.rows.map((r) => `<div class="row${r.planned ? " planned" : ""}" data-at="${t3(r.at)}"${r.mark ? ' data-mark="1"' : ""}${r.type ? ` data-type="${t3(r.type.from)},${t3(r.type.dur)}"` : ""}><span class="rowbg"></span>${r.html || "&nbsp;"}</div>`).join(""); // no whitespace between rows: the body is white-space: pre
    html.push(`<section id="card-${it.id}" class="clip term" data-start="${it.start}" data-duration="${it.dur}" data-scroll='${JSON.stringify(scroll)}'>
  <div class="card"><div class="titlebar"><i></i><i></i><i></i><span class="name">${esc(c.name)}</span><span class="host">${esc(c.host)}</span></div>
  <div class="body"><div class="rows">${rows}</div></div><div class="sweep"></div></div>
</section>`);
    // Cues a caption can be timed on ("denied"): the row's time.
    it.cues = Object.fromEntries(c.rows.filter((r) => r.cue).map((r) => [r.cue, t3(r.at)]));
    delete it.card;
  } else if (it.kind === "split") {
    // Two windows side by side, full frame (no rail): each half is a shot of its own, framed
    // first on the thread, then on its reply.
    const SPLIT = { w: 908, h: 568 };
    it.halves = ["left", "right"].map((side) => {
      const h = it[side];
      return {
        id: h.id, scene: h.scene, tool: "mattermost", start: it.start, minX: 596, // past the avatars
        camera: [
          { at: 0, box: { x: 558, y: 362, w: 830, h: 518 } },
          { at: `${h.event}+0.2`, event: h.event, pad: 12, dur: 1.0 },
        ],
      };
    });
    for (const [i, half] of it.halves.entries()) {
      const sc = SCENES[half.scene];
      html.push(`<div id="win-${half.id}" class="win split-${i ? "r" : "l"}" data-vw="${SPLIT.w}" data-vh="${SPLIT.h}">
  <div class="titlebar"><i></i><i></i><i></i><span class="name">Mattermost</span><span class="host">localhost:8065</span></div>
  <div class="view"><div class="cam">
    <video id="v-${half.id}" class="clip" data-start="${it.start}" data-duration="${sc.duration}" src="${sc.src}" muted playsinline></video>
    <div class="ring"></div>${cursorSvg}
  </div></div>
  <div class="speed"></div><div class="sweep"></div>
</div>`);
    }
    html.push(`<section id="split-${it.id}" class="clip card-scene split-text" data-start="${it.start}" data-duration="${it.dur}">
  <div class="line who l" data-in="0.2"><b>${wordy(it.left.label[0])}</b> ${wordy(it.left.label[1])}</div>
  <div class="line who r" data-in="0.35"><b>${wordy(it.right.label[0])}</b> ${wordy(it.right.label[1])}</div>
  <div class="line split-cap" data-in="1.0">${wordy(it.caption)}</div>
</section>`);
  } else if (it.kind === "shot") {
    const sc = SCENES[it.scene];
    const tool = TOOLS[it.tool];
    const hls = (it.highlights || []).map((_, i) => `<div class="hl" data-i="${i}"></div>`).join("");
    html.push(`<div id="win-${it.id}" class="win">
  <div class="titlebar"><i></i><i></i><i></i><span class="name">${tool.name}</span><span class="host">${tool.host}</span></div>
  <div class="view"><div class="cam">
    <video id="v-${it.id}" class="clip" data-start="${it.start}" data-duration="${sc.duration}" src="${sc.src}" muted playsinline></video>
    ${hls}<div class="ring"></div>${cursorSvg}
  </div></div>
  <div class="speed"></div><div class="sweep"></div>
</div>`);
  }
}

// One rail per chapter, spanning its shots, with each shot's captions stacked in it.
for (const [n, c] of Object.entries(CHAPTERS)) {
  const shots = items.filter((i) => ["shot", "card", "diagram"].includes(i.kind) && String(i.chapter) === n);
  if (!shots.length) continue;
  const start = shots[0].start;
  const end = shots.at(-1).start + shots.at(-1).dur;
  const caps = shots
    .flatMap((s) => (s.captions || []).map((cap, i) => `<div id="cap-${s.id}-${i}" class="cap" style="opacity:0">${wordy(cap.text)}</div>`))
    .join("\n    ");
  html.push(`<section id="rail-${n}" class="clip rail" data-start="${start}" data-duration="${t3(end - start)}">
  <div class="head">
    <div class="eyebrow">${wordy(c.eyebrow)}</div>
    <div class="sub">${wordy(c.sub)}</div>
    <div class="title display">${c.title.map(wordy).join("<br/>")}</div>
  </div>
  <div class="bar"></div>
    ${caps}
</section>`);
}

const page = `<!doctype html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=1920, height=1080" />
<!-- Generated by film/build.mjs from plan.mjs and media/scenes.json. Edit those, not this. -->
<script src="vendor/gsap.min.js"></script>
<link rel="stylesheet" href="vendor/xyflow-base.css" />
<link rel="stylesheet" href="film.css" />
<script>window.SCENES = ${JSON.stringify(Object.fromEntries(Object.entries(SCENES).map(([k, v]) => [k, { duration: v.duration, events: v.events, fast: v.fast }])))};</script>
</head>
<body>
<div id="root" data-composition-id="main" data-start="0" data-duration="${total}" data-width="1920" data-height="1080" data-fps="30">
<audio id="score" data-start="0" data-duration="${total}" data-volume="1" src="assets/score.m4a"></audio>
<div class="ground"><div class="light l1"></div><div class="light l2"></div><div class="vignette"></div></div>
${html.join("\n")}
</div>
<script src="film.js"></script>
<script>
  const PLAN = ${JSON.stringify(items)};
  const tl = gsap.timeline({ paused: true });
  FILM.run(tl, PLAN);
  window.__timelines = window.__timelines || {};
  window.__timelines["main"] = tl;
</script>
</body>
</html>
`;
writeFileSync(join(FILM, "index.html"), page);
// The laid-out plan, for edit/score.mjs to place the music sections and the UI sounds.
writeFileSync(join(FILM, "media", "timeline.json"), JSON.stringify({ total, chapters, items: items.map(({ id, kind, scene, start, dur, chapter, beats }) => ({ id, kind, scene, start, dur, chapter, beats: beats?.map((b) => b.at) })) }, null, 2) + "\n");
// Chapter markers for the encode step (ffmpeg's metadata format), the open as "Intro".
const marks = [{ name: "Intro", start: 0, end: chapters[0].start }, ...chapters.map((c) => ({ name: `${c.n.padStart(2, "0")} ${c.name}`, start: c.start, end: c.start + c.dur }))];
marks.at(-1).end = total;
writeFileSync(join(FILM, "media", "chapters.txt"), ";FFMETADATA1\n" + marks.map((m) => `[CHAPTER]\nTIMEBASE=1/1000\nSTART=${Math.round(m.start * 1000)}\nEND=${Math.round(m.end * 1000)}\ntitle=${m.name.replace(/[=;#\\\n]/g, (c) => `\\${c}`)}\n`).join(""));
console.log(`film/index.html: ${items.length} items, ${total} s`);
for (const it of items) console.log(`  ${String(it.start).padStart(7)}  ${it.dur.toFixed(2).padStart(6)}  ${it.id}`);
console.log("chapters:");
for (const c of chapters) console.log(`  ${fmt(c.start)}  ${span(c.dur).padEnd(10)}  ${c.n.padStart(2, "0")} ${c.name}`);

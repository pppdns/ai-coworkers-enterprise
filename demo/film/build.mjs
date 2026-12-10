#!/usr/bin/env node
// Writes film/index.html, the HyperFrames composition, from plan.mjs, and media/timeline.json and
// media/chapters.txt for the score and the encode. Run it after every change to the plan.
//
// It refuses to build when the film could drift from the docs or the copy breaks its rules:
// - a diagram label that isn't in its doc's Mermaid block (checkLabels);
// - a tool on screen that README's diagram doesn't name (D44);
// - em or en dashes, marketing words, or the working name in the copy.

import { writeFileSync, mkdirSync, copyFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { PLAN, CHAPTERS } from "./plan.mjs";
import { DIAGRAMS, checkLabels, readmeTools } from "./diagrams.mjs";
import { renderDiagram } from "./flow.mjs";
import { esc } from "./panels.mjs";

const FILM = dirname(fileURLToPath(import.meta.url));
const DEMO = dirname(FILM);
const ROOT = dirname(DEMO);
const t3 = (n) => Math.round(n * 1000) / 1000;

// --- Checks -----------------------------------------------------------------------------------

checkLabels(ROOT);

const tools = readmeTools(ROOT);
for (const it of PLAN) {
  for (const w of it.windows || []) {
    if (w.tool && !tools.has(w.tool)) throw new Error(`${it.id}: "${w.tool}" isn't in README's "How it works" diagram; add it there first (D44)`);
  }
}
// Tool calls on screen (`jira.get_issue`, `"github.*"` in policy) name a connector by its prefix:
// "teams" for Microsoft Teams, "wikijs" for Wiki.js. Each prefix must be one of README's tools.
const prefixes = new Set([...tools].flatMap((t) => [t.toLowerCase().replace(/[^a-z]/g, ""), t.toLowerCase().split(" ").at(-1)]));
const VERB = /^(search|get|list|create|add|link|update|close|comment|request|merge|approve|team)\w*$|^\*$/;
for (const [, prefix, name] of JSON.stringify(PLAN).matchAll(/(?:<code>|class=\\"str\\">\\?"?)([a-z]+)\.([a-z_]+|\*)/g)) {
  if (VERB.test(name) && !prefixes.has(prefix)) throw new Error(`a tool call names "${prefix}.${name}", and README's "How it works" diagram has no such tool (D44)`);
}

// The opening and closing cards' text.
const OPEN = { kicker: "An open source platform", title: ["AI coworkers for", "company tools"],
  lines: ["Chat agents that work in a company's git, ticket and docs tools,", "with the permissions of the person who asked."] };
const END = { kicker: "Open source, Apache-2.0", title: "Built in the open.",
  stack: "Python  ·  Pydantic AI  ·  MCP  ·  Postgres  ·  OpenTelemetry  ·  Arize Phoenix",
  docs: "Design and decisions: docs/ARCHITECTURE.md and docs/ASSUMPTIONS.md" };
const TOC = "In this video";

// The copy: captions, titles, the chapter list and the cards. Code on cards may name the project;
// "AI coworkers" is the category, not the working name.
const copy = JSON.stringify([
  OPEN, END, TOC,
  PLAN.map((p) => [p.captions, p.windows?.map((w) => [w.name, w.place])]),
  CHAPTERS,
  Object.values(DIAGRAMS).map((d) => d.beats),
]);
if (/[–—]/.test(JSON.stringify([PLAN, CHAPTERS, DIAGRAMS, OPEN, END]))) throw new Error("no em or en dashes on screen");
const BANNED = /\b(seamless(ly)?|powerful|effortless(ly)?|revolutionary|cutting-edge|game-?chang\w*|supercharge\w*|unlock\w*|magic(al)?|blazing|best-in-class|world-class|next-gen\w*)\b/i;
const banned = BANNED.exec(copy);
if (banned) throw new Error(`plain copy: "${banned[0]}" is a marketing word`);
// Decision IDs stay off screen, in code cards too (panels.mjs drops them from repo comments).
const id = /.{0,30}\b(?:[DHMSRF]|AQ|UC)\d{1,2}[a-z]?\b.{0,20}/.exec(JSON.stringify([PLAN, CHAPTERS, DIAGRAMS, OPEN, END]).replace(/<[^>]+>/g, ""));
if (id) throw new Error(`no decision IDs on screen: "${id[0]}"`);
if (/coworkers/i.test(copy.replaceAll("AI coworkers", ""))) throw new Error("keep the working name out of the copy (D36): it would need a re-render after the rename");

// --- Assets -----------------------------------------------------------------------------------

const vendor = join(FILM, "vendor");
mkdirSync(join(vendor, "fonts"), { recursive: true });
mkdirSync(join(FILM, "media"), { recursive: true });
const nm = join(DEMO, "node_modules");
copyFileSync(join(nm, "gsap", "dist", "gsap.min.js"), join(vendor, "gsap.min.js"));
copyFileSync(join(nm, "@xyflow", "react", "dist", "base.css"), join(vendor, "xyflow-base.css"));
const FONTS = [
  ["Inter", "inter", [400, 500, 600, 700, 800]],
  ["JetBrains Mono", "jetbrains-mono", [400, 500, 600]],
];
const faces = [];
for (const [family, pkg, weights] of FONTS) {
  for (const wt of weights) {
    const f = `${pkg}-latin-${wt}-normal.woff2`;
    copyFileSync(join(nm, "@fontsource", pkg, "files", f), join(vendor, "fonts", f));
    faces.push(`@font-face { font-family: "${family}"; font-weight: ${wt}; font-style: normal; src: url("vendor/fonts/${f}") format("woff2"); }`);
  }
}

// --- Layout -----------------------------------------------------------------------------------

const wordy = (s) => esc(s).split(/(\s+)/).map((w) => (/^\s+$/.test(w) ? w : `<span class="w" style="display:inline-block">${w}</span>`)).join("");

let t = 0;
const items = PLAN.map((p) => {
  const dur =
    p.kind === "diagram" ? DIAGRAMS[p.diagram].dur
    : p.kind === "card" ? Math.max(...p.rows.map((r) => r.at + (r.type?.dur || 0))) + p.hold
    : p.dur;
  const captions = p.kind === "diagram" ? DIAGRAMS[p.diagram].beats.map((b) => ({ at: b.at, text: b.caption })) : p.captions;
  const it = { ...p, captions, start: t3(t), dur: t3(dur) };
  t += dur + 0.1;
  return it;
});
const total = t3(t + 0.4);

// Captions replace each other in the rail: each stays long enough to read, 0.5 s plus 0.3 s a word
// on screen (HyperFrames' line_unread floor), counting the fade in and out.
const unread = items.flatMap((it) =>
  (it.captions || []).flatMap((c, i, cs) => {
    const shown = (cs[i + 1]?.at ?? it.dur) - c.at - (i === 0 ? 0.25 : 0) - 0.4;
    const need = 0.5 + 0.3 * c.text.split(/\s+/).length;
    return shown < need ? [`  ${it.id}: ${shown.toFixed(1)} s, needs ${need.toFixed(1)} s: "${c.text}"`] : [];
  }),
);
if (unread.length) throw new Error(`captions too short to read:\n${unread.join("\n")}`);

const fmt = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const span = (s) => {
  const whole = Math.round(s);
  return whole >= 60 ? `${Math.floor(whole / 60)} min ${whole % 60} s` : `${whole} s`;
};
const endItem = items.find((i) => i.kind === "end");
const chapters = Object.entries(CHAPTERS).map(([n, c]) => {
  const first = items.find((i) => String(i.chapter) === n);
  if (!first) throw new Error(`chapter ${n} has nothing in the plan`);
  return { n, name: c.toc, start: first.start };
});
chapters.forEach((c, i) => (c.dur = (chapters[i + 1]?.start ?? endItem.start) - c.start));

// --- Markup -----------------------------------------------------------------------------------

const html = [];
// UI sounds on visible events, for edit/score.mjs: a window arriving, a diagram's focus, a tool
// call landing, an approval card, a button press, a done reaction (the one that stays).
const sounds = [];
const sound = (type, at, event) => sounds.push({ type, at: t3(at), event });
const titlebar = (name, place) => `<div class="titlebar"><i></i><i></i><i></i><span class="name">${esc(name)}</span><span class="host">${esc(place || "")}</span></div>`;

for (const it of items) {
  const clip = `class="clip %CLS%" data-start="${it.start}" data-duration="${it.dur}"`;
  if (it.kind === "open") {
    html.push(`<section id="open" ${clip.replace("%CLS%", "card-scene")}>
  <div class="line kicker" data-in="0.15">${wordy(OPEN.kicker)}</div>
  <div class="line display big" data-in="0.45">${wordy(OPEN.title[0])}</div>
  <div class="line display big2 accent" data-in="0.8">${wordy(OPEN.title[1])}</div>
  <div class="line tools" data-in="1.8">${wordy(OPEN.lines[0])}</div>
  <div class="line tools t2" data-in="2.4">${wordy(OPEN.lines[1])}</div>
</section>`);
  } else if (it.kind === "chapter") {
    const c = CHAPTERS[it.chapter];
    sound("shimmer", it.start + 0.3, `${it.id} title`);
    html.push(`<section id="${it.id}" ${clip.replace("%CLS%", "card-scene chapter")}>
  <div class="line eyebrow" data-in="0.05">${wordy(c.eyebrow)}</div>
  <div class="line display t1" data-in="0.15">${wordy(c.title[0])}</div>
  <div class="line display t2 accent" data-in="0.3">${wordy(c.title[1])}</div>
</section>`);
  } else if (it.kind === "end") {
    html.push(`<section id="end" ${clip.replace("%CLS%", "card-scene")}>
  <div class="line kicker" data-in="0.2" data-keep="1">${wordy(END.kicker)}</div>
  <div class="line display big" data-in="0.4" data-keep="1">${wordy(END.title)}</div>
  <div class="line stack" data-in="1.2" data-keep="1">${wordy(END.stack)}</div>
  <div class="line docs" data-in="1.8" data-keep="1">${wordy(END.docs)}</div>
</section>`);
  } else if (it.kind === "toc") {
    const rows = chapters.map((c, i) => `<div class="trow" data-in="${t3(0.7 + i * 0.16)}"><span class="tn">${c.n.padStart(2, "0")}</span><span class="tname">${esc(c.name)}</span><span class="tat">${fmt(c.start)}</span><span class="tlen">${span(c.dur)}</span></div>`).join("");
    html.push(`<section id="toc" ${clip.replace("%CLS%", "card-scene toc")}>
  <div class="line eyebrow" data-in="0.15">${wordy(TOC)}</div>
  <div class="line trows" data-in="0.7">${rows}</div>
</section>`);
  } else if (it.kind === "diagram") {
    const d = DIAGRAMS[it.diagram];
    html.push(`<section id="dia-${it.id}" ${clip.replace("%CLS%", "dia")}>
  <div class="board">${titlebar(d.doc, d.heading)}
  <div class="dview">${renderDiagram(it.id, d)}</div><div class="sweep"></div></div>
</section>`);
    it.beats = d.beats;
    sound("whoosh", it.start + 0.05, `${it.id} arrives`);
    for (const b of d.beats) sound("tick", it.start + b.at, `${it.id} focus`);
  } else if (it.kind === "card") {
    const ROW_H = 31, VISIBLE = 26;
    const scroll = [];
    it.rows.forEach((r, i) => { if (i >= VISIBLE) scroll.push({ at: r.at, y: -(i - VISIBLE + 1) * ROW_H, dur: 0.12 }); });
    const rows = it.rows.map((r) => `<div class="row" data-at="${t3(r.at)}"${r.mark ? ' data-mark="1"' : ""}${r.type ? ` data-type="${t3(r.type.from)},${t3(r.type.dur)}"` : ""}><span class="rowbg"></span>${r.html || "&nbsp;"}</div>`).join("");
    html.push(`<section id="card-${it.id}" ${clip.replace("%CLS%", "term")} data-scroll='${JSON.stringify(scroll)}'>
  <div class="card">${titlebar(it.name, it.host)}
  <div class="body"><div class="rows">${rows}</div></div><div class="sweep"></div></div>
</section>`);
    sound("whoosh", it.start + 0.05, `${it.id} arrives`);
    delete it.rows;
  } else if (it.kind === "stage") {
    const wins = it.windows.map((w, i) => `<div class="win ${w.cls || ""}" data-in="${t3(w.at || 0)}" style="left:${w.x}px;top:${w.y}px;width:${w.w}px;height:${w.h}px">
    ${titlebar(w.tool || w.name, w.place)}
    <div class="wbody">${w.html}</div><div class="sweep"></div></div>`);
    html.push(`<section id="stage-${it.id}" ${clip.replace("%CLS%", "stage")}>${wins.join("\n")}</section>`);
    for (const w of it.windows) {
      sound("whoosh", it.start + (w.at || 0) + 0.05, `${it.id}: ${w.tool || w.name} arrives`);
      for (const [, a] of w.html.matchAll(/class="call" data-at="([\d.]+)"/g)) sound("tick", it.start + Number(a), `${it.id}: tool call`);
      for (const [, a] of w.html.matchAll(/class="appr" data-at="([\d.]+)"/g)) sound("pop", it.start + Number(a), `${it.id}: approval card`);
      for (const [, a] of w.html.matchAll(/data-press="([\d.,]+)"/g)) for (const p of a.split(",")) sound("click", it.start + Number(p), `${it.id}: button`);
      for (const [, a] of w.html.matchAll(/class="rx" data-at="([\d.]+)">/g)) sound("pop", it.start + Number(a), `${it.id}: done reaction`);
    }
    delete it.windows;
  }
}

// One rail per chapter, spanning its items, with each item's captions stacked in it.
for (const [n, c] of Object.entries(CHAPTERS)) {
  const shots = items.filter((i) => ["stage", "card", "diagram"].includes(i.kind) && String(i.chapter) === n);
  const start = shots[0].start;
  const end = shots.at(-1).start + shots.at(-1).dur;
  const caps = shots.flatMap((s) => (s.captions || []).map((cap, i) => `<div id="cap-${s.id}-${i}" class="cap" style="opacity:0">${wordy(cap.text)}</div>`)).join("\n    ");
  html.push(`<section id="rail-${n}" class="clip rail" data-start="${start}" data-duration="${t3(end - start)}">
  <div class="head">
    <div class="eyebrow">${wordy(c.eyebrow)}</div>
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
<!-- Generated by film/build.mjs from plan.mjs. Edit that, not this. -->
<style>${faces.join("\n")}</style>
<script src="vendor/gsap.min.js"></script>
<link rel="stylesheet" href="vendor/xyflow-base.css" />
<link rel="stylesheet" href="film.css" />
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
// The laid-out plan, for edit/score.mjs to place the UI sounds.
writeFileSync(join(FILM, "media", "timeline.json"), JSON.stringify({ total, chapters, sounds: sounds.sort((a, b) => a.at - b.at), items: items.map(({ id, kind, start, dur, chapter, beats }) => ({ id, kind, start, dur, chapter, beats: beats?.map((b) => b.at) })) }, null, 2) + "\n");
// Chapter markers for the encode step (ffmpeg's metadata format), the open as "Intro".
const marks = [{ name: "Intro", start: 0, end: chapters[0].start }, ...chapters.map((c) => ({ name: `${c.n.padStart(2, "0")} ${c.name}`, start: c.start, end: c.start + c.dur }))];
marks.at(-1).end = total;
writeFileSync(join(FILM, "media", "chapters.txt"), ";FFMETADATA1\n" + marks.map((m) => `[CHAPTER]\nTIMEBASE=1/1000\nSTART=${Math.round(m.start * 1000)}\nEND=${Math.round(m.end * 1000)}\ntitle=${m.name.replace(/[=;#\\\n]/g, (c) => `\\${c}`)}\n`).join(""));
console.log(`film/index.html: ${items.length} items, ${total} s (${fmt(total)})`);
for (const it of items) console.log(`  ${String(it.start).padStart(7)}  ${it.dur.toFixed(2).padStart(6)}  ${it.id}`);
console.log("chapters:");
for (const c of chapters) console.log(`  ${fmt(c.start)}  ${span(c.dur).padEnd(10)}  ${c.n.padStart(2, "0")} ${c.name}`);

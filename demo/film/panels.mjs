// The film's panels: neutral, house-style views of a chat thread, a ticket, a trace, the web
// console and the tool gateway's log, written as HTML. They name the tool they stand for in the
// window's title bar and copy no vendor's UI or logo (D44).
//
// Timing: an element with data-at appears that many seconds after its stage starts (film.js);
// data-hide makes it go; data-type="from,dur" types the .ch characters inside it; data-press
// presses a button at each listed time; data-hl="from,to" lights a box.

export const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const t3 = (n) => Math.round(n * 1000) / 1000;
const at = (t) => (t == null ? "" : ` data-at="${t3(t)}"`);

// Copy as a tiny markdown: **bold**, `code`, [link](x) (drawn as a link; x is ignored), _italic_,
// lines starting with "- " as bullets, and blank-line paragraphs.
export function md(s) {
  const inline = (l) =>
    esc(l)
      .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")
      .replace(/`(.+?)`/g, "<code>$1</code>")
      .replace(/\[(.+?)\]\((.*?)\)/g, '<span class="lnk">$1</span>')
      .replace(/(^|\s)_(.+?)_(?=\s|$|[.,])/g, "$1<i>$2</i>");
  return s
    .trim()
    .split(/\n{2,}/)
    .map((para) => {
      const lines = para.split("\n");
      if (lines.every((l) => l.startsWith("- "))) return `<ul>${lines.map((l) => `<li>${inline(l.slice(2))}</li>`).join("")}</ul>`;
      return `<p>${lines.map(inline).join("<br/>")}</p>`;
    })
    .join("");
}

// One span per character, so text types.
const chars = (s) => [...s].map((c) => `<span class="ch">${c === " " ? "&nbsp;" : esc(c)}</span>`).join("");

const ICONS = {
  eyes: '<svg viewBox="0 0 20 20"><ellipse cx="6.5" cy="10" rx="4" ry="5.5" fill="#fff"/><ellipse cx="13.5" cy="10" rx="4" ry="5.5" fill="#fff"/><circle cx="7.5" cy="11" r="2" fill="#1b1d24"/><circle cx="14.5" cy="11" r="2" fill="#1b1d24"/></svg>',
  check: '<svg viewBox="0 0 20 20"><rect x="1.5" y="1.5" width="17" height="17" rx="4" fill="#2fb57d"/><path d="M5.5 10.3l3 3 6-6.6" stroke="#fff" stroke-width="2.4" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  hourglass: '<svg viewBox="0 0 20 20"><path d="M5 2.5h10M5 17.5h10M6 2.5c0 4 4 5 4 7.5S6 13.5 6 17.5M14 2.5c0 4-4 5-4 7.5s4 3.5 4 7.5" stroke="#f7c06d" stroke-width="1.8" fill="none" stroke-linecap="round"/></svg>',
  lock: '<svg viewBox="0 0 20 20"><rect x="4" y="9" width="12" height="8.5" rx="2" fill="none" stroke="currentColor" stroke-width="1.7"/><path d="M7 9V6.5a3 3 0 0 1 6 0V9" fill="none" stroke="currentColor" stroke-width="1.7"/></svg>',
};

function avatar(name, bot) {
  const initials = name.split(/[\s.]+/).map((w) => w[0]).join("").slice(0, 2).toUpperCase();
  let h = 0;
  for (const c of name) h = (h * 31 + c.charCodeAt(0)) % 360;
  const bg = bot ? "linear-gradient(135deg,#8ea6ff,#5b6cff)" : `hsl(${h} 40% 32%)`;
  return `<div class="av${bot ? " bot" : ""}" style="background:${bg}">${bot ? "AI" : initials}</div>`;
}

// A chat: posts, reactions, approval cards and the composer, where the next message types.
// post: { who, bot, time, text, at, type: seconds of typing before it's sent, reactions: [{ icon,
// at, hide }], card: { tool, target, at, press: [t...], states: [{ at, text, cls }] },
// note: the restricted-source line, ephemeral: shown to one person only, indent: a thread reply }
export function chat({ place, topic, posts, scroll }) {
  const rows = [];
  let composer = "";
  for (const p of posts) {
    if (p.divider) {
      rows.push(`<div class="divider"${at(p.at)}><span>${esc(p.divider)}</span></div>`);
      continue;
    }
    const rx = (p.reactions || [])
      .map((r) => `<span class="rx"${at(r.at)}${r.hide != null ? ` data-hide="${t3(r.hide)}"` : ""}>${ICONS[r.icon]}<span>1</span></span>`)
      .join("");
    const card = p.card
      ? `<div class="appr"${at(p.card.at ?? p.at)}>
          <div class="ah">${ICONS.hourglass}<b>This needs your approval</b></div>
          <div class="atool"><code>${esc(p.card.tool)}</code> ${esc(p.card.target)}</div>
          <div class="ab"><span class="btn ok" data-press="${(p.card.press || []).map(t3).join(",")}">Approve</span><span class="btn">Decline</span></div>
          ${(p.card.states || []).map((s) => `<div class="astate ${s.cls || ""}"${at(s.at)}>${md(s.text)}</div>`).join("")}
        </div>`
      : "";
    const note = p.note ? `<div class="note"${at(p.note.at ?? p.at)}>${ICONS.lock}<span>${md(p.note.text)}</span></div>` : "";
    rows.push(`<div class="post${p.bot ? " is-bot" : ""}${p.ephemeral ? " eph" : ""}${p.indent ? " reply" : ""}"${at(p.at)}>
      ${avatar(p.who, p.bot)}
      <div class="pb">
        <div class="ph"><b>${esc(p.who)}</b>${p.bot ? '<span class="tag">BOT</span>' : ""}<span class="tm">${esc(p.time || "")}</span>${p.ephemeral ? `<span class="only">only visible to ${p.ephemeral === true ? "you" : esc(p.ephemeral)}</span>` : ""}</div>
        <div class="pt">${md(p.text)}</div>${card}${note}
        <div class="rxs">${rx}</div>
      </div>
    </div>`);
    if (p.type) {
      const from = p.at - p.type;
      composer += `<span class="typed" data-type="${t3(from)},${t3(p.type * 0.85)}" data-hide="${t3(p.at)}">${chars(p.raw ?? p.text)}</span>`;
    }
  }
  return `<div class="chat">
    <div class="chead"><span class="cname">${esc(place)}</span>${topic ? `<span class="ctopic">${esc(topic)}</span>` : ""}</div>
    <div class="msgs"><div class="mscroll"${scroll ? ` data-scroll='${JSON.stringify(scroll)}'` : ""}>${rows.join("")}</div></div>
    <div class="composer"><span class="hint">Write a message</span>${composer}</div>
  </div>`;
}

// The tool gateway's log beside a chat: each call, as whom, and what policy answered.
// call: { at, tool, arg, as, risk, effect: allow | ask | deny | approved | skipped, why }
export function strip({ title = "Tool gateway", sub = "each call, as whom, policy's answer", calls }) {
  const rows = calls.map((c) => `<div class="call"${at(c.at)}>
      <div class="c1"><code>${esc(c.tool)}</code><span class="eff ${c.effect}">${esc(c.label || c.effect)}</span></div>
      <div class="c2">${c.arg ? `<span class="arg">${esc(c.arg)}</span>` : ""}<span>as <b>${esc(c.as)}</b></span>${c.risk ? `<span class="risk">${esc(c.risk)}</span>` : ""}</div>
      ${c.why ? `<div class="c3">${md(c.why)}</div>` : ""}
    </div>`);
  return `<div class="strip"><div class="sh"><b>${esc(title)}</b><span>${esc(sub)}</span></div><div class="calls">${rows.join("")}</div></div>`;
}

// A ticket: key, title, fields, description; `hl` lights a passage: { from, to } around [[...]].
export function ticket({ key, title, status, fields, body, hl }) {
  let desc = md(body);
  if (hl) desc = desc.replace(/\[\[([\s\S]*?)\]\]/, `<span class="hlbox" data-hl="${t3(hl.from)},${t3(hl.to)}">$1</span>`);
  return `<div class="ticket">
    <div class="tkey">${esc(key)}<span class="status">${esc(status)}</span></div>
    <div class="ttitle">${esc(title)}</div>
    <div class="tfields">${fields.map(([k, v]) => `<div><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join("")}</div>
    <div class="tdesc">${desc}</div>
  </div>`;
}

// A trace: spans as an indented tree with timing bars; a detail pane for one span.
// span: [depth, kind, name, start, dur, at, opts]; detail: { at, title, rows: [[k, v html]] }
export function trace({ session, total, spans, detail }) {
  const W = 300;
  const rows = spans.map(([depth, kind, name, s, d, t, o = {}]) => `<div class="span${o.lit ? " lit" : ""}"${at(t)}>
      <span class="sk k-${kind}">${esc(kind)}</span><span class="sn" style="padding-left:${depth * 22}px">${esc(name)}</span>
      <span class="sbar"><i style="left:${(s / total) * W}px;width:${Math.max(3, (d / total) * W)}px"></i></span><span class="sd">${d < 1 ? `${Math.round(d * 1000)} ms` : `${d.toFixed(1)} s`}</span>
    </div>`);
  const det = detail
    ? `<div class="tdet"${at(detail.at)}><div class="dt">${esc(detail.title)}</div>${detail.rows.map(([k, v]) => `<div class="dr"><span>${esc(k)}</span><div>${v}</div></div>`).join("")}</div>`
    : "";
  return `<div class="trace"><div class="tsess">Session <b>${esc(session)}</b></div><div class="spans">${rows.join("")}</div>${det}</div>`;
}

// The web console: a runs table, then one run's page.
export function consoleRuns({ runs, detail }) {
  const head = `<div class="rrow rhead"><span>Run</span><span>Agent</span><span>Requester</span><span>Status</span><span>Started</span></div>`;
  const rows = runs.map((r) => `<div class="rrow${r.lit ? " lit" : ""}"${at(r.at)}><span><code>${esc(r.id)}</code></span><span>${esc(r.agent)}</span><span>${esc(r.who)}</span><span class="st st-${r.status}">${esc(r.status)}</span><span>${esc(r.time)}</span></div>`);
  const det = detail
    ? `<div class="rdet"${at(detail.at)}>
        <div class="rdh"><code>${esc(detail.id)}</code><span>${esc(detail.sub)}</span></div>
        ${detail.rows.map((r) => `<div class="arow"${at(r.at)}><span class="atm">${esc(r.t)}</span><span class="ak">${esc(r.kind)}</span><span class="aw">${md(r.what)}</span></div>`).join("")}
        ${detail.foot ? `<div class="rfoot"${at(detail.foot.at)}>${md(detail.foot.text)}</div>` : ""}
      </div>`
    : "";
  return `<div class="console"><div class="cnav"><b>Runs</b><span>Agents</span><span>Connectors</span><span>Policy</span></div>
    <div class="rtable">${head}${rows.join("")}</div>${det}</div>`;
}

// A two-column table card (identity, threat model): rows appear one by one.
export function table({ cols, rows, first = 0.6, step = 0.55, widths }) {
  const grid = `grid-template-columns:${(widths || cols.map(() => "1fr")).join(" ")}`;
  return `<div class="tbl"><div class="trw thd" style="${grid}">${cols.map((c) => `<span>${esc(c)}</span>`).join("")}</div>
    ${rows.map((r, i) => `<div class="trw" style="${grid}"${at(r.at ?? first + i * step)}>${r.cells.map((c) => `<span>${md(c)}</span>`).join("")}</div>`).join("")}</div>`;
}

// Text cards (the code and terminal look): rows with the time each appears.
export function cmd(text, t, cps = 38) {
  return { html: `<span class="dim">$ </span>${chars(text)}`, at: t, type: { from: t, dur: text.length / cps } };
}
export const line = (html, t, o = {}) => ({ html, at: t, ...o });
// A YAML line with keys, strings and comments coloured.
export function yaml(s) {
  const e = esc(s);
  const m = /^(\s*-?\s*)([A-Za-z_][\w.-]*)(:)(.*)$/.exec(e);
  const rest = (r) => {
    const [, code, raw = ""] = /^(.*?)(#.*)?$/.exec(r);
    // Comments read from the repo cite decision IDs, which stay off screen: drop "(M10)", and a
    // comment still naming one ("picked in R14: see MILESTONES") goes whole.
    let note = raw.replace(/\s*\((?:[A-Z]{1,2}\d+[a-z]?(?:,\s*)?)+\)/g, "");
    if (/\b(?:[DHMSRF]|AQ|UC)\d/.test(note)) note = "";
    return code.replace(/("[^"]*")/g, '<span class="str">$1</span>') + (note && `<span class="dim">${note}</span>`);
  };
  return m ? `${m[1]}<span class="key">${m[2]}</span>${m[3]}${rest(m[4])}` : rest(e);
}
// Lines of a file, appearing fast from t, `mark` lighting the ones that match.
export function file(text, t, { every = 0.09, mark } = {}) {
  return text
    .trimEnd()
    .split("\n")
    .map((l, i) => ({ html: yaml(l), at: t + i * every, mark: mark ? mark.test(l) : false }));
}

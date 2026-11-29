// The text cards under the hood: real command output and the real agent spec, laid out as
// rows with the time each one appears (seconds from the card's start). Long lines are cut
// to the card's width with an ellipsis; nothing else in the text is changed.

import { readFileSync } from "node:fs";

const COLS = 104; // characters that fit a row at the card's type size
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const cut = (s, n = COLS) => (s.length > n ? s.slice(0, n - 1) + "…" : s);

// A typed command: one span per character, so it types.
function command(text, at, cps = 34) {
  const chars = [...text].map((c) => `<span class="ch">${esc(c)}</span>`).join("");
  return { html: `<span class="dim">$ </span>${chars}`, at, type: { from: at, dur: text.length / cps } };
}

export function auditCard(dir) {
  const lines = readFileSync(`${dir}/audit.txt`, "utf8").trimEnd().split("\n");
  const other = readFileSync(`${dir}/audit-other.txt`, "utf8").trim().split("\n")[0];
  const head = /^run (\S+):/.exec(lines[0]);
  if (!head) throw new Error(`${dir}/audit.txt isn't a run's audit log: ${lines[0]}`);
  const run = head[1];
  const rows = [];
  let t = 0.5;
  const cmd = command(`foo-platform runs show ${run.slice(0, 13)}… --as ada.tanaka`, t);
  rows.push(cmd);
  t += cmd.type.dur + 0.35;
  for (const l of lines) {
    // "2026-11-29 12:38:28  step 1  policy_decision  redmine.create_issue  allow (...)" -> time onwards
    let s = l.replace(/^\d{4}-\d\d-\d\d /, "");
    s = cut(s.replace(/\s{2,}/g, "  "));
    let html = esc(s)
      .replace(/(policy_decision|tool_call|model_call|run_started|run_finished)/, '<span class="key">$1</span>')
      .replace(/(allow \([^)]*\))/, '<span class="good">$1</span>')
      .replace(/(redmine\.[a-z_]+)/, '<span class="str">$1</span>');
    const mark = /risk write/.test(s);
    rows.push({ html, at: t, mark });
    t += 0.11;
  }
  t += 0.9;
  rows.push({ html: "", at: t });
  const cmd2 = command(`foo-platform runs show ${run.slice(0, 13)}… --as harper.petrov`, t + 0.2);
  rows.push(cmd2);
  t += 0.2 + cmd2.type.dur + 0.35;
  rows.push({ html: `<span class="num">${esc(other)}</span>`, at: t, cue: "denied" });
  return { name: "Terminal", host: "foo-platform audit log", rows, end: t };
}

export function evalCard(dir) {
  const raw = readFileSync(`${dir}/eval.txt`, "utf8").split("\n");
  // Keep the results; drop pytest's progress dots, timing and the tools' log lines.
  const keep = raw.filter((l) => /^\S.* on \S+ \(/.test(l) || /^\s+(ok|FAIL)\s/.test(l) || /^\d+ passed/.test(l) || /^evals passed/.test(l));
  const rows = [];
  let t = 0.5;
  const cmd = command("scripts/eval", t, 20);
  rows.push(cmd);
  t += cmd.type.dur + 0.6;
  for (const l of keep) {
    const head = /^\S.* on \S+ \(/.test(l);
    if (head && rows.length > 1) {
      rows.push({ html: "", at: t });
      t += 0.05;
    }
    let html = esc(cut(l))
      .replace(/^(\s+)(ok)(\s)/, '$1<span class="good">$2</span>$3')
      .replace(/(\(canary\))/, '<span class="key">$1</span>')
      .replace(/(\d+% of \d+ cases)/, '<span class="good">$1</span>');
    if (head) html = `<b>${html}</b>`;
    if (/^evals passed/.test(l)) html = `<span class="good"><b>${esc(l)}</b></span>`;
    rows.push({ html, at: t, mark: /^evals passed/.test(l) });
    t += head ? 0.3 : 0.075;
  }
  return { name: "Terminal", host: "platform-agent evals, real model", rows, end: t };
}

// A YAML file from the config repo. `mark` picks the lines to light. `fold` shortens a block to
// its first lines and a dim "... N more" row. `planned` adds lines for features that aren't
// built, after the line `after` matches (or at the end), from `at` seconds, styled apart.
const yamlHtml = (l) => esc(cut(l))
  .replace(/^(\s*#?\s*)([a-z_]+):/, '$1<span class="key">$2</span>:')
  .replace(/^(\s+- )([a-z]+)\.([a-z_]+)/, '$1<span class="str">$2</span>.$3')
  .replace(/(#[^#]*not fully implemented yet[^#]*|#.*)$/, '<span class="dim">$1</span>');

export function yamlCard(file, { host, mark, fold = [], planned = null }) {
  let lines = readFileSync(file, "utf8").trimEnd().split("\n");
  for (const f of fold) {
    const i = lines.findIndex((l) => f.key.test(l));
    if (i < 0) throw new Error(`${file}: nothing to fold at ${f.key}`);
    // The block: indented lines and the blank lines between them.
    let j = i + 1;
    while (j < lines.length && (/^\s+\S/.test(lines[j]) || (lines[j].trim() === "" && /^\s+\S/.test(lines[j + 1] ?? "")))) j++;
    const hidden = j - (i + 1) - f.keep;
    if (hidden > 0) lines = [...lines.slice(0, i + 1 + f.keep), { fold: `  … ${hidden} more ${f.what}` }, ...lines.slice(j)];
  }
  const rows = lines.map((l, i) => typeof l === "string"
    ? { html: yamlHtml(l), at: 0.4 + i * 0.025, mark: mark(l) }
    : { html: `<span class="dim">${esc(l.fold)}</span>`, at: 0.4 + i * 0.025 });
  let end = 0.4 + lines.length * 0.025;
  if (planned) {
    let at = rows.length;
    if (planned.after) {
      at = lines.findIndex((l) => typeof l === "string" && planned.after.test(l)) + 1;
      if (at === 0) throw new Error(`${file}: no line for planned lines after ${planned.after}`);
    }
    const extra = planned.lines.map((l, k) => ({ html: yamlHtml(l), at: planned.at + k * 0.12, planned: true }));
    rows.splice(at, 0, ...extra);
    end = Math.max(end, extra.at(-1).at);
  }
  return { name: "config-repo", host, rows, end };
}

export function specCard(file) {
  return yamlCard(file, { host: "company/agents/helpdesk.yaml", mark: (l) => /^(model|bot|owner):/.test(l) || /^tools:/.test(l) });
}

// A team's remote MCP server (M45): where it is, what its answers are, and the tools agents see.
export function mcpCard(file, host, planned) {
  return yamlCard(file, { host: `${host}, with planned options`, planned, mark: (l) => /^(url|audience):/.test(l) || /^\s+[a-z_]+:\s+read\b/.test(l) });
}

// A team agent's spec, its long blocks folded, with planned options below its real fields.
export function agentCard(file, host, planned) {
  return yamlCard(file, {
    host: `${host}, with planned options`, planned,
    fold: [{ key: /^instructions:/, keep: 1, what: "lines of instructions" }, { key: /^tools:/, keep: 4, what: "tools" }],
    mark: (l) => /^(model|bot|tools|limits):/.test(l),
  });
}

// Planned lines may only name features FUTURE_WORK.md describes: each group cites an F ID
// that is one of its headings.
export function checkPlanned(futureWork, planned) {
  const md = readFileSync(futureWork, "utf8");
  for (const [name, p] of Object.entries(planned)) {
    const ids = p.lines.join("\n").match(/\(F\d+\)/g) || [];
    if (!ids.length) throw new Error(`planned lines for ${name} cite no F item`);
    for (const id of ids) {
      if (!md.includes(`\n### ${id.slice(1, -1)}. `)) throw new Error(`planned lines for ${name} cite ${id}, which docs/FUTURE_WORK.md doesn't have`);
    }
    // Every top-level line says so and cites its F item; indented lines continue the one above.
    // "# Planned..." heads the group.
    for (const l of p.lines) {
      if (!/^\S/.test(l) || /^# Planned/.test(l)) continue;
      if (!/not fully implemented yet/.test(l)) throw new Error(`planned line "${l}" doesn't say it's not fully implemented yet`);
      if (!/\(F\d+\)/.test(l)) throw new Error(`planned line "${l}" cites no F item`);
    }
  }
}

// The audit lines of a `runs show` output, from "HH:MM:SS" on, coloured; `mark` lights rows.
function auditRows(lines, at, { step = 0.11, mark = () => false, cue = () => null } = {}) {
  const rows = [];
  let t = at;
  for (const l of lines) {
    const s = cut(l.replace(/^\d{4}-\d\d-\d\d /, "").replace(/\s{2,}/g, "  "));
    const html = esc(s)
      .replace(/(policy_decision|tool_call_repeated|tool_call|model_call|run_started|run_finished)/, '<span class="key">$1</span>')
      .replace(/(allow \([^)]*\))/, '<span class="good">$1</span>')
      .replace(/(deny \([^)]*\))/, '<span class="num">$1</span>')
      .replace(/(redmine\.[a-z_]+)/, '<span class="str">$1</span>');
    rows.push({ html, at: t, mark: mark(s), cue: cue(s) });
    t += step;
  }
  return { rows, end: t };
}

// A policy denial: the run's audit as Ada reads it, the team layer's deny lit.
export function denyCard(dir) {
  const lines = readFileSync(`${dir}/audit.txt`, "utf8").trimEnd().split("\n");
  const head = /^run (\S+):/.exec(lines[0]);
  if (!head) throw new Error(`${dir}/audit.txt isn't a run's audit log: ${lines[0]}`);
  const cmd = command(`foo-platform runs show ${head[1].slice(0, 13)}… --as ada.tanaka`, 0.5);
  const body = auditRows(lines, 0.5 + cmd.type.dur + 0.35, { mark: (s) => /deny \(/.test(s) });
  return { name: "Terminal", host: "foo-platform audit log", rows: [cmd, ...body.rows], end: body.end };
}

// Crash and resume: the restart, the worker's own log lines around it, then the run's audit,
// where the gap shows. Log lines are the worker's JSON logs, shown as time, source and message.
export function crashCard(dir) {
  const log = readFileSync(`${dir}/worker.log`, "utf8").trim().split("\n").map((l) => {
    try { return JSON.parse(l); } catch { return null; }
  }).filter(Boolean);
  const pick = [];
  const created = log.find((j) => /POST .*\/issues\.json.*201/.test(j.msg));
  const stopped = log.find((j) => j.msg === "worker stopped");
  const listening = log.find((j) => j.msg === "worker listening for jobs");
  const resumed = listening && log.find((j) => j.ts > listening.ts && /api\.anthropic\.com|ai-gateway/.test(j.msg));
  const replied = resumed && log.find((j) => j.ts > resumed.ts && /POST .*\/api\/v4\/posts /.test(j.msg));
  const show = (j, what) => j && pick.push({ ts: j.ts.slice(11, 23), what });
  show(created, "redmine  POST /issues.json  201 Created");
  show(stopped, `worker   worker stopped  (owner …${stopped?.owner?.slice(-6) ?? ""})`);
  show(listening, `worker   worker listening for jobs  (owner …${listening?.owner?.slice(-6) ?? ""})`);
  show(resumed, "model    POST /v1/messages  200 OK");
  show(replied, "chat     POST /api/v4/posts  201 Created");
  const rows = [];
  let t = 0.4;
  const restart = command("docker compose -p takehome restart platform-worker", t);
  rows.push(restart);
  t += restart.type.dur + 0.5;
  const logs = command("docker compose -p takehome logs platform-worker  # around the restart", t);
  rows.push(logs);
  t += logs.type.dur + 0.3;
  for (const p of pick) {
    const cue = /listening/.test(p.what) ? "listening" : /messages/.test(p.what) ? "resumed" : null;
    const html = `<span class="dim">${esc(p.ts)}</span>  ${esc(p.what)
      .replace(/(201 Created|200 OK)/, '<span class="good">$1</span>')
      .replace(/(worker stopped|worker listening for jobs)/, '<span class="key">$1</span>')}`;
    rows.push({ html, at: t, mark: cue === "resumed", cue });
    t += cue === "listening" ? 0.9 : 0.45;
  }
  t += 0.6;
  rows.push({ html: "", at: t });
  const lines = readFileSync(`${dir}/audit.txt`, "utf8").trimEnd().split("\n");
  const head = /^run (\S+):/.exec(lines[0]);
  if (!head) throw new Error(`${dir}/audit.txt isn't a run's audit log: ${lines[0]}`);
  const show2 = command(`foo-platform runs show ${head[1].slice(0, 13)}… --as ada.tanaka`, t);
  rows.push(show2);
  t += show2.type.dur + 0.3;
  const audit = auditRows(lines.filter((l) => /^\d{4}-/.test(l)).slice(-5), t, {
    mark: (s) => /tool_call\s+redmine\.create_issue|tool_call_repeated/.test(s),
  });
  rows.push(...audit.rows);
  return { name: "Terminal", host: "the shared worker, restarted mid-run", rows, end: audit.end };
}

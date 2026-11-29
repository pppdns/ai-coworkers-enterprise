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

export function specCard(file) {
  const lines = readFileSync(file, "utf8").trimEnd().split("\n");
  const rows = lines.map((l, i) => {
    let html = esc(cut(l))
      .replace(/^([a-z_]+):/, '<span class="key">$1</span>:')
      .replace(/^(\s+- )([a-z]+)\.([a-z_]+)/, '$1<span class="str">$2</span>.$3')
      .replace(/(#.*)$/, '<span class="dim">$1</span>');
    const mark = /^(model|bot|owner):/.test(l) || /^tools:/.test(l);
    return { html, at: 0.4 + i * 0.025, mark };
  });
  return { name: "config-repo", host: "company/agents/helpdesk.yaml", rows, end: 0.4 + lines.length * 0.025 };
}

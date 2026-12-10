#!/usr/bin/env node
// Writes the film's soundtrack from its timeline: one UI sound per visible event (a click, a
// reaction landing, a window arriving, a diagram's focus). No music. Synthesised in code by the
// motion-director skill's synth.mjs (no samples), then levelled here.
//
//   node edit/score.mjs        (needs the skill at ~/.claude/skills/motion-director)
//
// Reads film/media/timeline.json (from film/build.mjs, which lists the sounds) and writes
// film/assets/score.m4a, which is committed, so rendering the film needs no skill.

import { readFileSync, writeFileSync, mkdirSync, existsSync } from "node:fs";
import { join, dirname } from "node:path";
import { execFileSync, spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { homedir } from "node:os";

const DEMO = dirname(dirname(fileURLToPath(import.meta.url)));
const SKILL = process.env.MOTION_DIRECTOR ?? join(homedir(), ".claude", "skills", "motion-director");
const PROJECT = join(DEMO, ".build", "score");
const MEDIA = join(DEMO, "film", "media");

// The UI sounds' loudest peak. synth.mjs also renders a music bed (it needs one to level each
// effect against); the film uses only the effects stem.
const SFX_PEAK_DB = -6;

const { total, items, chapters, sounds } = JSON.parse(readFileSync(join(MEDIA, "timeline.json"), "utf8"));
const r3 = (n) => Math.round(n * 1000) / 1000;

// The synth's style; it shapes only the discarded bed and so each effect's level against it.
const VIBE = "warm";
const KEY = "F major";
const BAR_SECONDS = 2.5; // 4 beats at 96 BPM

// A whole number of bars plus a short tail.
const tail = 0.8;
const bars = Math.round((total - tail) / BAR_SECONDS);
const bpm = r3((bars * 240) / (total - tail));

// Sections: the open, each chapter, the end. They only shape the discarded bed.
const endAt = items.find((i) => i.kind === "end").start;
const sections = [
  { name: "open", from: 0, to: chapters[0].start, energy: 0.6 },
  ...chapters.map((c, i) => ({ name: `chapter-${c.n}`, from: c.start, to: chapters[i + 1]?.start ?? endAt, energy: 0.5 })),
  { name: "end", from: endAt, to: r3(total), energy: 0.5 },
];

// Shots: one per plan item, end to end.
const shots = items.map((it, i) => ({
  id: it.id,
  from: it.start === 0 ? 0 : it.start,
  to: i + 1 < items.length ? items[i + 1].start : r3(total),
  screen: it.id,
  motion: it.kind,
  sound: "",
}));
shots[0].from = 0;

// UI sounds on visible events only: film/build.mjs lists them.
const sfx = [...sounds];
// One sound at a time: drop any that land within 0.25 s of the previous one.
const placed = sfx.filter((x, i, a) => i === 0 || x.at - a[i - 1].at > 0.25);

if (!existsSync(join(PROJECT, "project.json"))) {
  execFileSync("node", [join(SKILL, "scripts", "new-project.mjs"), "platform demo", "--format", "16:9", "--dir", PROJECT], { stdio: "inherit" });
}
// synth.mjs reads sound/beats.json, which the skill's beatgrid.mjs writes for 10-30 s films.
// This film is longer, so the same file is written here in the same shape.
const spb = 60 / bpm;
const beats = Array.from({ length: bars * 4 + 1 }, (_, n) => r3(n * spb));
const grid = {
  bpm, beatsPerBar: 4, bars, spb, music: r3(bars * 4 * spb), tail, length: r3(total),
  vibe: VIBE, key: KEY, seed: 7, cues: {}, beats,
  sections: sections.map(({ name, from, to, energy, riser, drop }) => ({ name, a: from, b: to, energy, riser: !!riser, drop: !!drop })),
  sfx: placed.map(({ type, at, event }) => ({ type, t: at, at, event })),
  shots: shots.map(({ id, from, to }) => ({ id, a: from, b: to, from, to })),
};
mkdirSync(join(PROJECT, "sound"), { recursive: true });
writeFileSync(join(PROJECT, "sound", "beats.json"), JSON.stringify(grid, null, 2) + "\n");
execFileSync("node", [join(SKILL, "scripts", "synth.mjs"), "--project", PROJECT], { stdio: "inherit" });

// Keep the effects stem, its loudest peak at SFX_PEAK_DB, through a limiter.
const fx = join(PROJECT, "sound", "sfx.wav");
const measure = (f) => {
  // ffmpeg prints the EBU R128 summary on stderr; spawnSync keeps it without a shell.
  const r = spawnSync("ffmpeg", ["-hide_banner", "-nostats", "-i", f, "-af", "ebur128", "-f", "null", "-"], { encoding: "utf8" });
  const all = [...r.stderr.matchAll(/^\s+I:\s+(-?[\d.]+) LUFS/gm)];
  if (!all.length) throw new Error(`no loudness measured for ${f}`);
  return Number(all.at(-1)[1]);
};
const sfxPeak = (() => {
  const r = spawnSync("ffmpeg", ["-hide_banner", "-nostats", "-i", fx, "-af", "volumedetect", "-f", "null", "-"], { encoding: "utf8" });
  return Number(/max_volume:\s+(-?[\d.]+) dB/.exec(r.stderr)[1]);
})();
const sfxGain = SFX_PEAK_DB - sfxPeak;
// synth.mjs gains each effect against the bed around it, so with the bed gone the same kind of
// sound would come out louder in quiet bars than in busy ones. Undo that: bring every effect to
// its type's median gain, over its own stretch of the stem (until just before the next one).
const report = JSON.parse(readFileSync(join(PROJECT, "sound", "sound.json"), "utf8")).sfx.filter((x) => x.gainDb != null).sort((a, b) => a.t - b.t);
const median = (v) => { const s = [...v].sort((a, b) => a - b); return s[Math.floor(s.length / 2)]; };
const byType = {};
for (const x of report) (byType[x.type] ||= []).push(x.gainDb);
const even = report.map((x, i) => {
  const db = median(byType[x.type]) - x.gainDb;
  const from = Math.max(0, x.t - 0.08), to = Math.min(i + 1 < report.length ? report[i + 1].t - 0.08 : x.t + 1.5, x.t + 1.5);
  return Math.abs(db) < 0.1 ? null : `volume=${db.toFixed(2)}dB:enable='between(t,${from.toFixed(3)},${to.toFixed(3)})'`;
}).filter(Boolean);
mkdirSync(join(DEMO, "film", "assets"), { recursive: true });
const out = join(DEMO, "film", "assets", "score.m4a");
execFileSync("ffmpeg", [
  "-y", "-loglevel", "error", "-i", fx,
  "-filter_complex", `[0:a]${[...even, `volume=${sfxGain.toFixed(2)}dB`].join(",")},alimiter=limit=0.89[a]`,
  "-map", "[a]", "-c:a", "aac", "-b:a", "160k", out,
], { stdio: "inherit" });
console.log(`score: ${placed.length} UI sounds, no music, ${even.length} evened to their type's level; peak ${SFX_PEAK_DB} dB, ${measure(out)} LUFS -> ${out}`);

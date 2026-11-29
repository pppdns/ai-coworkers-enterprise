#!/usr/bin/env node
// Cuts the chosen takes into the film's scene clips (edit/cuts.json -> film/media/).
//
//   node edit/cut.mjs [scene ...]
//
// Each scene is a list of segments from one take's clip. A segment's ends are seconds or
// event anchors such as "ask1:send+0.4" (the first event of that kind in the clip's
// events.json, plus an offset), so a re-take keeps the same edit. A segment with "speed"
// plays faster (the waits while the model works). For each scene this writes
// film/media/<scene>.mp4 and adds its events, remapped to scene time, and its sped-up
// ranges to film/media/scenes.json, which film/build.mjs reads.

import { readFileSync, writeFileSync, mkdirSync, existsSync } from "node:fs";
import { join, dirname } from "node:path";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const DEMO = dirname(dirname(fileURLToPath(import.meta.url)));
const TAKES = join(DEMO, ".build", "takes");
const OUT = join(DEMO, "film", "media");
const FPS = 30;

const cuts = JSON.parse(readFileSync(join(DEMO, "edit", "cuts.json"), "utf8"));
const only = process.argv.slice(2);
mkdirSync(OUT, { recursive: true });

const indexFile = join(OUT, "scenes.json");
const index = existsSync(indexFile) ? JSON.parse(readFileSync(indexFile, "utf8")) : {};

function resolve(spec, events, length) {
  if (typeof spec === "number") return spec;
  if (spec === "end") return length;
  const m = /^([^+-]+(?:[+-][^+-\d][^+-]*)*?)(?:([+-]\d+(?:\.\d+)?))?$/.exec(spec);
  const kind = m?.[1];
  const ev = events.find((e) => e.kind === kind);
  if (!ev) throw new Error(`no event "${kind}" in this clip (have: ${[...new Set(events.map((e) => e.kind))].join(", ")})`);
  return ev.t + Number(m[2] ?? 0);
}

for (const [name, scene] of Object.entries(cuts.scenes)) {
  if (only.length && !only.includes(name)) continue;
  const clipDir = join(TAKES, scene.take, scene.clip);
  const meta = JSON.parse(readFileSync(join(clipDir, "events.json"), "utf8"));
  const src = join(clipDir, "raw.mp4");
  const segs = scene.segments.map((s) => ({
    from: resolve(s.from, meta.events, meta.seconds),
    to: resolve(s.to, meta.events, meta.seconds),
    speed: s.speed ?? 1,
  }));

  // One filter graph: trim each segment, retime it, concatenate.
  const parts = segs.map(
    (s, i) => `[0:v]trim=start=${s.from.toFixed(3)}:end=${s.to.toFixed(3)},setpts=(PTS-STARTPTS)/${s.speed}[v${i}]`,
  );
  const graph = `${parts.join(";")};${segs.map((_, i) => `[v${i}]`).join("")}concat=n=${segs.length}:v=1:a=0,fps=${FPS},format=yuv420p[out]`;
  const out = join(OUT, `${name}.mp4`);
  execFileSync(
    "ffmpeg",
    ["-y", "-loglevel", "error", "-i", src, "-filter_complex", graph, "-map", "[out]",
     "-c:v", "libx264", "-preset", "medium", "-crf", "14", "-g", "30", "-movflags", "+faststart", out],
    { stdio: "inherit" },
  );

  // Map clip time to scene time, and keep the events that fall inside the cut.
  let at = 0;
  const map = segs.map((s) => {
    const m = { ...s, start: at };
    at += (s.to - s.from) / s.speed;
    return m;
  });
  // Events before the first segment (boxes measured as a clip starts) land on 0, events
  // after the last one on the end; events inside a cut-out gap are dropped.
  const toScene = (t) => {
    if (t < map[0].from) return 0;
    if (t > map.at(-1).to) return at;
    const s = map.find((m) => t >= m.from && t <= m.to);
    return s ? s.start + (t - s.from) / s.speed : null;
  };
  const events = meta.events
    .map((e) => ({ ...e, t: toScene(e.t) }))
    .filter((e) => e.t !== null)
    .map((e) => ({ ...e, t: Math.round(e.t * 1000) / 1000 }));
  const fast = map.filter((m) => m.speed !== 1).map((m) => ({
    from: Math.round(m.start * 1000) / 1000,
    to: Math.round((m.start + (m.to - m.from) / m.speed) * 1000) / 1000,
    speed: m.speed,
  }));
  index[name] = { src: `media/${name}.mp4`, duration: Math.round(at * 1000) / 1000, viewport: meta.viewport, events, fast };
  console.log(`${name}: ${at.toFixed(2)} s from ${scene.take}/${scene.clip} (${segs.length} segments)`);
}

writeFileSync(indexFile, JSON.stringify(index, null, 2) + "\n");

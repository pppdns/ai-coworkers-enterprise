#!/usr/bin/env node
// Writes demo/poster.jpg, the image README links to DEMO.mp4 with: a frame of the film, dimmed,
// with a play badge and the film's length. Run from demo/ after film/build.mjs:
//
//   node edit/poster.mjs
//
// Both steps are HyperFrames snapshots (the frame, then the poster page over it), so the poster
// uses the film's own fonts and needs nothing else installed but ffmpeg.

import { readFileSync, writeFileSync, mkdirSync, copyFileSync, rmSync, readdirSync, cpSync } from "node:fs";
import { join, dirname } from "node:path";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const DEMO = dirname(dirname(fileURLToPath(import.meta.url)));
const FILM = join(DEMO, "film");
const BUILD = join(DEMO, ".build");
const { total, items, chapters } = JSON.parse(readFileSync(join(FILM, "media", "timeline.json"), "utf8"));

// The frame: the merge waiting on its approval card, with the tool gateway's log beside it.
const merge = items.find((i) => i.id === "merge");
const at = merge.start + 11.6;

const env = { ...process.env, HYPERFRAMES_NO_TELEMETRY: "1", DO_NOT_TRACK: "1", HYPERFRAMES_SKIP_SKILLS: "1" };
delete env.GEMINI_API_KEY;
delete env.HEYGEN_API_KEY;
const snap = (dir, t, out) => {
  rmSync(out, { recursive: true, force: true });
  execFileSync("npx", ["hyperframes", "snapshot", dir, "--at", String(t), "--no-end", "-o", out], { cwd: DEMO, env, stdio: "ignore" });
  return join(out, readdirSync(out).find((f) => f.endsWith(".png")));
};

const page = join(BUILD, "poster");
rmSync(page, { recursive: true, force: true });
mkdirSync(page, { recursive: true });
copyFileSync(snap(FILM, at, join(BUILD, "poster-frame")), join(page, "frame.png"));
cpSync(join(FILM, "vendor"), join(page, "vendor"), { recursive: true });

const mins = Math.floor(total / 60), secs = Math.round(total % 60);
const faces = readFileSync(join(FILM, "index.html"), "utf8").match(/<style>(@font-face[\s\S]*?)<\/style>/)[1];
writeFileSync(join(page, "index.html"), `<!doctype html>
<html lang="en"><head><meta charset="UTF-8" />
<style>${faces}
html, body { margin: 0; width: 1920px; height: 1080px; background: #07080c; overflow: hidden; font-family: "Inter", sans-serif; color: #eef0f6; }
#root { position: relative; width: 1920px; height: 1080px; }
.frame { position: absolute; inset: 0; width: 1920px; height: 1080px; filter: saturate(0.9); }
.dim { position: absolute; inset: 0; background: linear-gradient(to bottom, rgba(7, 8, 12, 0.1) 45%, rgba(7, 8, 12, 0.94) 80%); }
.badge { position: absolute; left: 50%; bottom: 70px; transform: translateX(-50%); display: flex; align-items: center; gap: 34px; padding: 26px 48px 26px 30px;
  border-radius: 999px; background: rgba(16, 19, 27, 0.92); border: 1px solid rgba(142, 166, 255, 0.35); box-shadow: 0 30px 90px rgba(0, 0, 0, 0.6); }
.play { flex: none; width: 128px; height: 128px; border-radius: 50%; background: #8ea6ff; display: grid; place-items: center; box-shadow: 0 16px 50px rgba(91, 108, 255, 0.5); }
.play svg { width: 54px; height: 54px; margin-left: 9px; }
.txt { display: flex; flex-direction: column; gap: 8px; }
.t1 { font-size: 56px; font-weight: 800; letter-spacing: -0.02em; white-space: nowrap; }
.t2 { font-size: 30px; color: #c9cddb; white-space: nowrap; }
</style>
<script src="vendor/gsap.min.js"></script></head>
<body><div id="root" data-composition-id="main" data-start="0" data-duration="1" data-width="1920" data-height="1080" data-fps="30">
<img class="frame" src="frame.png" alt="" />
<div class="dim"></div>
<div class="badge">
  <div class="play"><svg viewBox="0 0 24 24"><path d="M5 3.5v17l15-8.5z" fill="#07080c"/></svg></div>
  <div class="txt"><div class="t1">Watch the demo</div>
  <div class="t2">${mins} min ${secs} s · ${chapters.length} chapters · captions, no voice</div></div>
</div>
</div>
<script>window.__timelines = { main: gsap.timeline({ paused: true }).to({}, { duration: 1 }) };</script>
</body></html>
`);
const png = snap(page, 0.5, join(BUILD, "poster-shot"));
const out = join(DEMO, "poster.jpg");
execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-i", png, "-vf", "scale=1280:-2:flags=lanczos", "-q:v", "4", out]);
console.log(`poster: frame at ${at.toFixed(1)} s -> ${out}`);

#!/usr/bin/env node
// The README's preview: a short silent loop of the film's best moments with a play button over
// it, as a GIF (GitHub plays GIFs in a README on its own). The README links it to the video.
//
//   node edit/preview.mjs        (after the final video is in place: demo/foo-platform-demo.mp4)
//
// Moments are scenes from film/media/timeline.json and an offset into each, so they follow the
// edit. Writes demo/preview.gif.

import { readFileSync, writeFileSync, mkdirSync, statSync } from "node:fs";
import { join, dirname } from "node:path";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const DEMO = dirname(dirname(fileURLToPath(import.meta.url)));
const VIDEO = join(DEMO, "foo-platform-demo.mp4");
const OUT = join(DEMO, "preview.gif");
const WORK = join(DEMO, ".build", "preview");
const W = 960, H = 540, FPS = 12, XFADE = 0.25;

// [scene id, offset from the scene's start (negative: from its end), seconds shown]
const MOMENTS = [
  ["hero-ask", -3.4, 1.5], // the helpdesk's reply lands with the ticket link
  ["hero-redmine", 1.6, 1.4], // the ticket in Redmine, filed as Ada
  ["approval-close", 0.6, 1.6], // Lena clicks Approve on the card
  ["permissions", -3.5, 1.5], // the same question, two people, side by side
  ["research", -2.8, 1.3], // the research agent's DeepWiki answer
  ["crash-log", 5.5, 1.4], // the worker restarted, the run resumed
  ["secret-phoenix", -2.6, 1.4], // the pasted key, masked in Phoenix
];

const { items } = JSON.parse(readFileSync(join(DEMO, "film", "media", "timeline.json"), "utf8"));
const byId = Object.fromEntries(items.map((i) => [i.id, i]));
const seconds = Number(execFileSync("ffprobe", ["-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", VIDEO], { encoding: "utf8" }));
const whole = Math.round(seconds);
const length = `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;

// The overlay: a soft scrim, a play button and the label, drawn once in the film's type.
mkdirSync(WORK, { recursive: true });
const overlay = join(WORK, "overlay.png");
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: W, height: H } });
await page.setContent(`<!doctype html><html><head><style>
  html, body { margin: 0; width: ${W}px; height: ${H}px; background: transparent; font-family: Inter, -apple-system, "Segoe UI", sans-serif; }
  .scrim { position: absolute; inset: 0; background: radial-gradient(ellipse at 50% 50%, rgba(0,0,0,0.38) 0%, rgba(0,0,0,0.12) 45%, rgba(0,0,0,0.30) 100%); }
  .play { position: absolute; left: ${W / 2 - 60}px; top: ${H / 2 - 84}px; width: 120px; height: 120px; border-radius: 50%;
    background: rgba(12, 14, 20, 0.55); border: 3px solid rgba(255,255,255,0.92); box-shadow: 0 12px 40px rgba(0,0,0,0.5); }
  .play::after { content: ""; position: absolute; left: 46px; top: 34px; border-style: solid; border-width: 26px 0 26px 42px;
    border-color: transparent transparent transparent #fff; }
  .label { position: absolute; left: 0; right: 0; top: ${H / 2 + 56}px; text-align: center; }
  .label span { display: inline-block; padding: 10px 22px; border-radius: 999px; background: rgba(12, 14, 20, 0.72);
    border: 1px solid rgba(255,255,255,0.18); color: #fff; font-size: 26px; font-weight: 700; letter-spacing: 0.01em; }
  .label b { color: #8ea6ff; font-weight: 700; }
</style></head><body><div class="scrim"></div><div class="play"></div>
<div class="label"><span>Watch the demo &nbsp;<b>${length}</b></span></div></body></html>`);
await page.screenshot({ path: overlay, omitBackground: true });
await browser.close();

// Cut each moment, crossfade them into one loop, lay the overlay on top, and make a GIF with
// one shared palette.
const inputs = [];
const parts = [];
MOMENTS.forEach(([id, off, dur], i) => {
  const it = byId[id];
  if (!it) throw new Error(`no scene ${id} in the timeline`);
  const at = off >= 0 ? it.start + off : it.start + it.dur + off;
  inputs.push("-ss", at.toFixed(3), "-t", (dur + XFADE).toFixed(3), "-i", VIDEO);
  parts.push(`[${i}:v]scale=${W}:${H}:flags=lanczos,fps=${FPS},setpts=PTS-STARTPTS,format=yuv420p[m${i}]`);
});
let chain = "m0";
let t = MOMENTS[0][2];
for (let i = 1; i < MOMENTS.length; i++) {
  parts.push(`[${chain}][m${i}]xfade=transition=fade:duration=${XFADE}:offset=${t.toFixed(3)}[x${i}]`);
  chain = `x${i}`;
  t += MOMENTS[i][2];
}
inputs.push("-i", overlay);
const ov = MOMENTS.length;
parts.push(`[${chain}][${ov}:v]overlay=0:0,split[a][b]`, "[a]palettegen=max_colors=160:stats_mode=diff[p]", "[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle[out]");
execFileSync("ffmpeg", ["-y", "-loglevel", "error", ...inputs, "-filter_complex", parts.join(";"), "-map", "[out]", "-loop", "0", OUT], { stdio: "inherit" });
const size = statSync(OUT).size;
writeFileSync(join(WORK, "preview.json"), JSON.stringify({ length, moments: MOMENTS, bytes: size }, null, 2) + "\n");
console.log(`preview.gif: ${(size / 1e6).toFixed(1)} MB, ${t.toFixed(1)} s, ${W}x${H} at ${FPS} fps, label "${length}"`);

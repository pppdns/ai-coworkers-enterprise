#!/usr/bin/env node
// The README's preview: a short silent loop of the film's best moments with a play button over
// it, as a GIF (GitHub plays GIFs in a README on its own). The README links it to the video.
//
//   node edit/preview.mjs        (after the final video is in place: DEMO.mp4 at the repo root)
//
// Moments are scenes from film/media/timeline.json and an offset into each, so they follow the
// edit. Writes demo/preview.gif.

import { readFileSync, writeFileSync, mkdirSync, statSync } from "node:fs";
import { join, dirname } from "node:path";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const DEMO = dirname(dirname(fileURLToPath(import.meta.url)));
const VIDEO = join(DEMO, "..", "DEMO.mp4");
const OUT = join(DEMO, "preview.gif");
const WORK = join(DEMO, ".build", "preview");
const W = 960, H = 540, FPS = 12, XFADE = 0.25;

// [scene id, offset from the scene's start (negative: from its end), seconds shown]
const MOMENTS = [
  ["hero-ask", -3.4, 1.5], // the helpdesk's reply lands with the ticket link
  ["hero-redmine", 1.6, 1.4], // the ticket in Redmine, filed as Ada
  ["context", 3.6, 1.6], // the architecture diagram, the request path lit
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

// The overlay, drawn in the film's type: a scrim that darkens the middle, a solid play button
// with a pulsing ring, "Click to watch" with an arrow to the button, and a video player's bar
// along the bottom, so it reads as a video at a glance. One frame per step of the pulse; the
// GIF loops them over the moments.
mkdirSync(WORK, { recursive: true });
const PULSE = FPS; // frames in one pulse (one second)
const total = MOMENTS.reduce((a, m) => a + m[2], 0) + XFADE; // each crossfade overlaps two moments
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: W, height: H } });
const cx = W / 2, cy = H / 2 - 30;
for (let f = 0; f < PULSE; f++) {
  const p = f / PULSE;
  const ring = (q) => `transform: scale(${(1 + 0.75 * q).toFixed(3)}); opacity: ${(0.75 * (1 - q)).toFixed(3)};`;
  await page.setContent(`<!doctype html><html><head><style>
  html, body { margin: 0; width: ${W}px; height: ${H}px; background: transparent; font-family: Inter, -apple-system, "Segoe UI", sans-serif; }
  .scrim { position: absolute; inset: 0; background: radial-gradient(ellipse 52% 58% at 50% 46%, rgba(4,6,12,0.62) 0%, rgba(4,6,12,0.30) 60%, rgba(4,6,12,0.45) 100%); }
  .ring { position: absolute; left: ${cx - 66}px; top: ${cy - 66}px; width: 132px; height: 132px; border-radius: 50%; border: 4px solid #8ea6ff; box-sizing: border-box; }
  .play { position: absolute; left: ${cx - 66}px; top: ${cy - 66}px; width: 132px; height: 132px; border-radius: 50%;
    background: linear-gradient(140deg, #9db2ff, #5b6cff); box-shadow: 0 0 0 6px rgba(255,255,255,0.95), 0 18px 50px rgba(0,0,0,0.6), 0 0 70px rgba(142,166,255,0.55); }
  .play::after { content: ""; position: absolute; left: 52px; top: 38px; border-style: solid; border-width: 28px 0 28px 46px; border-color: transparent transparent transparent #fff; }
  .label { position: absolute; left: 0; right: 0; top: ${cy + 92}px; text-align: center; }
  .label span { display: inline-block; padding: 12px 26px; border-radius: 999px; background: rgba(10,12,18,0.86); border: 1.5px solid rgba(142,166,255,0.6);
    color: #fff; font-size: 30px; font-weight: 800; letter-spacing: 0.005em; box-shadow: 0 10px 30px rgba(0,0,0,0.5); }
  .label b { color: #8ea6ff; font-weight: 800; }
  svg.arrow { position: absolute; left: ${cx + 120}px; top: ${cy - 10}px; width: 150px; height: 120px; overflow: visible; }
  .bar { position: absolute; left: 0; right: 0; bottom: 0; height: 58px; background: linear-gradient(transparent, rgba(0,0,0,0.85)); }
  .ctl { position: absolute; left: 22px; bottom: 16px; width: 0; height: 0; border-style: solid; border-width: 11px 0 11px 18px; border-color: transparent transparent transparent #fff; }
  .track { position: absolute; left: 60px; right: 150px; bottom: 25px; height: 5px; border-radius: 3px; background: rgba(255,255,255,0.3); }
  .fill { position: absolute; left: 0; top: 0; bottom: 0; width: 4%; border-radius: 3px; background: #8ea6ff; }
  .knob { position: absolute; left: 4%; top: -5px; width: 15px; height: 15px; margin-left: -7px; border-radius: 50%; background: #fff; }
  .time { position: absolute; right: 22px; bottom: 15px; color: #fff; font-size: 19px; font-weight: 600; font-variant-numeric: tabular-nums; }
</style></head><body><div class="scrim"></div>
<div class="ring" style="${ring(p)}"></div><div class="ring" style="${ring((p + 0.5) % 1)}"></div><div class="play"></div>
<svg class="arrow" viewBox="0 0 150 120"><path d="M140 110 C 120 40, 80 18, 26 30" fill="none" stroke="#fff" stroke-width="5" stroke-linecap="round"/>
<path d="M44 14 L 22 31 L 44 48" fill="none" stroke="#fff" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/></svg>
<div class="label"><span>Click to watch the demo &nbsp;<b>${length}</b></span></div>
<div class="bar"><div class="ctl"></div><div class="track"><div class="fill"></div><div class="knob"></div></div><div class="time">0:00 / ${length}</div></div>
</body></html>`);
  await page.screenshot({ path: join(WORK, `overlay-${String(f).padStart(2, "0")}.png`), omitBackground: true });
}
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
inputs.push("-stream_loop", "-1", "-framerate", String(FPS), "-i", join(WORK, "overlay-%02d.png"));
const ov = MOMENTS.length;
parts.push(`[${chain}][${ov}:v]overlay=0:0:shortest=1,split[a][b]`, "[a]palettegen=max_colors=160:stats_mode=diff[p]", "[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle[out]");
execFileSync("ffmpeg", ["-y", "-loglevel", "error", ...inputs, "-filter_complex", parts.join(";"), "-map", "[out]", "-loop", "0", OUT], { stdio: "inherit" });
const size = statSync(OUT).size;
writeFileSync(join(WORK, "preview.json"), JSON.stringify({ length, moments: MOMENTS, seconds: total, bytes: size }, null, 2) + "\n");
console.log(`preview.gif: ${(size / 1e6).toFixed(1)} MB, ${t.toFixed(1)} s, ${W}x${H} at ${FPS} fps, label "${length}"`);

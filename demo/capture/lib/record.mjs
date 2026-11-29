// Records a page as high-quality frames, then encodes them to a constant-rate clip.
//
// Playwright's screencast sends a JPEG only when the page repaints, each with the time it
// was presented. We keep every frame with its time and let ffmpeg hold each one until the
// next, so the clip runs in real time at a steady 30 fps.

import { mkdirSync, writeFileSync, rmSync } from "node:fs";
import { join } from "node:path";
import { execFileSync } from "node:child_process";

export class Recorder {
  constructor(page, dir, { width, height, quality = 92 } = {}) {
    this.page = page;
    this.dir = dir;
    this.framesDir = join(dir, "frames");
    this.size = { width, height };
    this.quality = quality;
    this.frames = []; // { file, t } with t in ms since epoch
    this.events = []; // { t, kind, ...details } with t in ms since epoch
    this.pending = [];
  }

  async start() {
    rmSync(this.framesDir, { recursive: true, force: true });
    mkdirSync(this.framesDir, { recursive: true });
    await this.page.screencast.start({
      size: this.size,
      quality: this.quality,
      onFrame: ({ data, timestamp }) => {
        const file = `f${String(this.frames.length).padStart(6, "0")}.jpg`;
        this.frames.push({ file, t: timestamp });
        writeFileSync(join(this.framesDir, file), data);
      },
    });
    this.t0 = Date.now();
  }

  // Marks something the film may want to point at: a click, typing, a reply landing.
  // `box` is in CSS pixels of the viewport.
  mark(kind, details = {}) {
    const ev = { t: Date.now(), kind, ...details };
    this.events.push(ev);
    return ev;
  }

  async stop({ fps = 30 } = {}) {
    // Hold the last frame a moment, so the clip doesn't end on a cut.
    await this.page.waitForTimeout(500);
    await this.page.screencast.stop();
    const end = Date.now();
    if (this.frames.length === 0) throw new Error("the screencast sent no frames");
    const first = this.frames[0].t;
    const lines = [];
    this.frames.forEach((f, i) => {
      const next = i + 1 < this.frames.length ? this.frames[i + 1].t : end;
      lines.push(`file '${f.file}'`, `duration ${Math.max(next - f.t, 1) / 1000}`);
    });
    // The concat demuxer ignores the last duration unless the file is listed again.
    lines.push(`file '${this.frames.at(-1).file}'`);
    writeFileSync(join(this.framesDir, "list.txt"), lines.join("\n") + "\n");
    const out = join(this.dir, "raw.mp4");
    execFileSync(
      "ffmpeg",
      [
        "-y", "-loglevel", "error",
        "-f", "concat", "-safe", "0", "-i", join(this.framesDir, "list.txt"),
        "-vf", `fps=${fps},format=yuv420p`,
        "-c:v", "libx264", "-preset", "medium", "-crf", "12",
        out,
      ],
      { stdio: "inherit" },
    );
    const rel = (t) => Math.round(t - first) / 1000;
    const meta = {
      viewport: this.page.viewportSize(),
      frames: this.frames.length,
      seconds: rel(end),
      events: this.events.map((e) => ({ ...e, t: rel(e.t) })),
    };
    writeFileSync(join(this.dir, "events.json"), JSON.stringify(meta, null, 2) + "\n");
    return { out, ...meta };
  }
}

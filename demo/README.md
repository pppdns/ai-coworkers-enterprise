# Demo video

[foo-platform-demo.mp4](foo-platform-demo.mp4) is a demo of about 2:45:
- **Helpdesk:** a ticket filed from a Mattermost thread, then a second ask that finds it instead of filing a duplicate.
- **Team agent:** it chases a stale review in Gitea and closes a ticket only after the requester approves.
- **Under the hood:**
  - The run's trace and the thread's session in Arize Phoenix.
  - A key pasted into chat, masked in the trace.
  - The audit log, an agent spec and the evals.

Everything in it is a real recording of the local stack, answered by a real model. Nothing is mocked up.

The video is made from code, so it can be made again after the platform changes:

| Step | Command | What it does |
|---|---|---|
| Record | `node capture/run.mjs <shot>` | Drives the real web UIs in a headless browser, as the seeded people, and records each take |
| Cut | `node edit/cut.mjs` | Trims the chosen takes and speeds up the model's waits ([edit/cuts.json](edit/cuts.json)) |
| Compose | `node film/build.mjs` | Writes the [HyperFrames](https://github.com/heygen-com/hyperframes) composition from [film/plan.mjs](film/plan.mjs) |
| Render | `npx hyperframes render -o ../.build/master.mp4` in `film/` | Renders it to MP4, frame by frame, in headless Chrome (full command below) |

## Re-record it

Needs the running stack with a model key ([install](../README.md#install)), Node 22+ with npm 11 (for `.npmrc`'s minimum release age), and ffmpeg. The Phoenix shot's session view needs a stack whose spans carry the thread as `session.id`: the fix on branch `claude/sad-satoshi-45856e`, until it's merged. From `demo/`:

```sh
npm ci
npx playwright install chromium      # the browser the capture drives (Playwright's own build)
node capture/run.mjs prep            # dark theme, no tours, a custom status for the people on camera
node capture/run.mjs hero            # then: triage, approval, secret, phoenix, terminal [--eval]
node capture/run.mjs cleanup --restore-users
```

Then point [edit/cuts.json](edit/cuts.json) and `CARD_SOURCES` in [film/plan.mjs](film/plan.mjs) at the takes you want, and cut, compose and render:

```sh
node edit/cut.mjs && node film/build.mjs
cd film && env -u GEMINI_API_KEY -u HEYGEN_API_KEY HYPERFRAMES_NO_TELEMETRY=1 DO_NOT_TRACK=1 HYPERFRAMES_SKIP_SKILLS=1 \
  npx hyperframes render -o ../.build/master.mp4 --quality high --video-frame-format png
ffmpeg -i ../.build/master.mp4 -c:v libx264 -preset slow -crf 20 -pix_fmt yuv420p -movflags +faststart -c:a aac -b:a 160k ../foo-platform-demo.mp4
```

- **Writes are real.** A take posts threads and the agents file, chase and close real tickets. `cleanup` deletes what the takes made and puts the api-gateway PR's reviewers back as seeded.
- **The pasted key is fake.** The `secret` shot makes up an AWS-style key ID at record time, so nothing token-shaped is committed. The take fails if the raw key is in any span of the run's trace in Phoenix.
- **Cost.** A take costs a few cents of model calls; `terminal --eval` runs the full evals (under a dollar).
- **Takes and renders** go in the gitignored `.build/`.
- **The score** ([film/assets/score.m4a](film/assets/score.m4a)) is original music synthesised in code. Rebuilding it (`node edit/score.mjs`) needs the motion-director skill, which isn't part of this repo.

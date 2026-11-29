# Demo video

[foo-platform-demo.mp4](foo-platform-demo.mp4) is a demo of about 5½ minutes, in five chapters:
1. **A ticket from a thread:** `@helpdesk` files a support escalation as the person who asked, then finds it instead of filing a duplicate.
2. **One helpdesk, many questions:**
   - A policy answer from the wiki.
   - A stale runbook, flagged with a note left on the page in BookStack.
   - A stuck access request: who needs to act.
3. **Team agents:**
   - `@deal-desk` applies its Contract Playbook.
   - `@arch-research` asks DeepWiki, the Architecture team's remote MCP server, about open-source code, and answers questions about Foo's own repos without it.
   - `@gateway-triage` chases a stale review in Gitea.
   - It closes a ticket only after the requester approves; someone else's click is refused.
4. **Guardrails:**
   - The same question from two people, answered within what each can see.
   - A policy denial, with its audit line.
   - An instruction planted in a ticket, ignored.
   - The worker restarted mid-run, with the run resumed and its write not repeated.
5. **Under the hood:** the trace and the thread's session in Arize Phoenix, a pasted key masked in the trace, an agent spec and the evals.

Everything in it is a real recording of the local stack, answered by a real model. Nothing is mocked up.

The video is made from code, so it can be made again after the platform changes:

| Step | Command | What it does |
|---|---|---|
| Record | `node capture/run.mjs <shot>` | Drives the real web UIs in a headless browser, as the seeded people, and records each take |
| Cut | `node edit/cut.mjs` | Trims the chosen takes and speeds up the model's waits ([edit/cuts.json](edit/cuts.json)) |
| Compose | `node film/build.mjs` | Writes the [HyperFrames](https://github.com/heygen-com/hyperframes) composition from [film/plan.mjs](film/plan.mjs) |
| Render | `npx hyperframes render -o ../.build/master.mp4` in `film/` | Renders it to MP4, frame by frame, in headless Chrome (full command below) |

## Re-record it

Needs the running stack with a model key ([install](../README.md#install)), Node 22+ with npm 11 (for `.npmrc`'s minimum release age), and ffmpeg. Rebuild the platform's api and worker from the commit you're recording (`docker compose -p takehome up -d --wait --build --no-deps platform-api platform-worker`). That restarts the shared api and worker for every checkout: first check no run is in progress (`select status, count(*) from jobs group by 1` in `foo_platform`). From `demo/`:

```sh
npm ci
npx playwright install chromium      # the browser the capture drives (Playwright's own build)
node capture/run.mjs prep            # dark theme, no tours, a custom status for the people on camera
node capture/run.mjs hero            # then: wiki, stale, unstick, dealdesk, triage, approval,
                                     # research, permissions, deny, injection, crash, secret, phoenix,
                                     # terminal [--eval]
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
- **The `crash` shot restarts the shared worker** (`docker compose -p takehome restart platform-worker`), and only when no other session's run holds a job, checked just before. A job claimed in that moment would still be cut, and resumes when its lease runs out (about 30 s). Run it alone.
- **The pasted key is fake.** The `secret` shot makes up an AWS-style key ID at record time, so nothing token-shaped is committed. The take fails if the raw key is in any span of the run's trace in Phoenix.
- **Cost.** A take costs a few cents of model calls; `terminal --eval` runs the full evals (under a dollar).
- **Takes and renders** go in the gitignored `.build/`.
- **The score** ([film/assets/score.m4a](film/assets/score.m4a)) is original music synthesised in code, playing only under the opening, the chapter titles and the end card; the walkthroughs keep just their UI sounds. Rebuilding it (`node edit/score.mjs`) needs the motion-director skill, which isn't part of this repo.
- **The research shot needs the internet:** its agent calls DeepWiki (`mcp.deepwiki.com`) from the worker container. On a Mac with a per-program firewall, the first connection may need approving.
- **The README's preview** ([preview.gif](preview.gif)) is cut from the final video: `node edit/preview.mjs` after the video is in place.

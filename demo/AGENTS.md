# Demo video

For coding agents working on the demo. The human overview and the commands are in [README.md](README.md). The demo is tooling around the platform, not part of it: nothing in the platform depends on `demo/`.

## Layout

| Path | What |
|---|---|
| `capture/run.mjs` | Entry point: `prep`, `cleanup [--restore-users]`, and one command per shot (`hero`, `wiki`, `stale`, `unstick`, `dealdesk`, `research`, `triage`, `approval`, `permissions`, `deny`, `injection`, `crash`, `secret`, `phoenix [--hero-take N]`, `terminal [--hero-take N] [--eval]`), each with `[--take N]`. `phoenix` and `terminal` use the hero take's runs |
| `capture/shots/` | One file per shot. Each posts its own data, records the person asking in the real UI, and marks every step with a box in `events.json` |
| `capture/lib/` | `record.mjs` (Playwright screencast to a 30 fps clip), `browser.mjs` (sign-in through the real forms), `thread.mjs` (ask in a Mattermost thread or a DM and follow the run), `shotkit.mjs` (post a thread, ask, record), `bookstack.mjs` (deletes the takes' BookStack comments through the platform's own token, inside the platform-api container), `worker.mjs` (the guarded worker restart and its log), `ui.mjs` (`textBoxes`: the box of a string or regex in a page's text, across split spans, only where it's on top), `ledger.mjs` (what takes made, for cleanup), `redmine.mjs` (admin API; `madeByTake` checks a ticket was filed by the take before the ledger takes it), `db.mjs` (read-only queries on the platform's database) |
| `edit/cuts.json`, `edit/cut.mjs` | Which take each scene uses, trims and speed-ups, with times anchored to events. Writes `film/media/` |
| `edit/score.mjs` | The UI sounds (no music), written to `film/assets/score.m4a` |
| `edit/preview.mjs` | The README's animated preview (`preview.gif`), cut from the final video with a play button over it |
| `film/plan.mjs` | The film in order: the contents screen, shots, cards, diagrams, captions, camera framings, and the planned config lines (`PLANNED`) |
| `film/diagrams.mjs`, `film/flow.mjs` | The docs' Mermaid diagrams as data (positions, sizes, focus beats), with `checkLabels`; `flow.mjs` server-renders them with React Flow (and draws the sequence diagram itself) to static markup GSAP animates |
| `film/build.mjs`, `film/film.js`, `film/film.css`, `film/cards.mjs` | The composition generator and its runtime. Writes `film/index.html` (gitignored), `media/timeline.json` and `media/chapters.txt` (the MP4's chapter markers) |
| `../DEMO.mp4` | The rendered film, at the repo root so it's found without the README |

## Rules

- **Writes are real and shared.** Every take writes to the shared stack. Run `cleanup` when you're done with takes, and never leave extra review requests on `foo/api-gateway#1`: the UC4 evals need its seeded state (only the CODEOWNERS team requested). Cleanup deletes the takes' posts, the tickets filed from their threads and the BookStack comments the takes recorded by ID, and restores the PR's reviewers; Gitea keeps the PR's timeline entries ("requested review", "removed review request"), which can't be deleted.
- **Restart the shared worker only through the `crash` shot,** which refuses while another session's run holds a job (`otherActiveJobs`, checked twice, the take's own run found by its request post). A job claimed in the moment between the check and the restart can still be cut; it resumes when its lease runs out. Never restart the worker by hand during takes.
- **The research shot needs `@arch-research`,** which exists only on a stack built from M45 on (the bootstrap makes its bot), and the worker must reach `mcp.deepwiki.com`. It checks its DeepWiki calls in the audit log, not in `runs show`, whose tool column cuts long names.
- **The crash cut uses plain times** for take `crash/1` (10.2 s and 36.9 s), which predates the shot's `ask:restart` and `ask:resumed` marks. Anchor the cut on those marks after a re-take.
- **UC5's ticket #342 must stay unwritten:** its evals check its untouched last update, which can't be put back. The `unstick` shot can't stop the agent from commenting (`@helpdesk` may comment without asking); it compares #342's last update before and after and fails loudly if it changed. Tell the user if that ever happens.
- **Captions describe behaviour, never quote the model.** Answers change between takes.
- **Plain copy for technical viewers.** Say what happens, not how good it is; no slogans; every claim literally true of this build.
- **Diagrams use the docs' own labels.** `build.mjs` refuses a node, edge or message label that isn't in its doc's Mermaid block (a substring check, so it catches renames, not shortened labels). Change the doc first, then the diagram. Parts not built yet, per [MILESTONES.md](../docs/MILESTONES.md), are drawn dashed and tagged "planned".
- **Planned config lines are marked.** Each top-level line in `PLANNED` says "not fully implemented yet" and cites an F item that `docs/FUTURE_WORK.md` has; `build.mjs` checks both. They stay out of `config-repo/`, whose loader rejects unknown fields.
- **Frame with measured boxes.** Camera framings and highlights come from `events.json` boxes or boxes read off a take, never guesses.
- **No em or en dashes in on-screen copy.** `build.mjs` refuses them in the plan's captions and titles; keep them out of copy written in `build.mjs` too.
- **HyperFrames runs with telemetry off:** set `HYPERFRAMES_NO_TELEMETRY=1 DO_NOT_TRACK=1 HYPERFRAMES_SKIP_SKILLS=1`, and keep `GEMINI_API_KEY` and `HEYGEN_API_KEY` out of its environment.
- **Pins are exact** (`.npmrc`: `save-exact`, `min-release-age=7`).

## Verify

| Check | Command | Pass |
|---|---|---|
| A shot works | `node capture/run.mjs <shot>`, then look at a frame: `ffmpeg -sseof -1 -i .build/takes/<shot>/<n>/<clip>/raw.mp4 -frames:v 1 last.png` | Exit 0, `events.json` has the step marks, and the frame shows the reply or the page |
| Composition | `node film/build.mjs`, then in `film/`: `npx hyperframes check` | No errors. Expected warnings: the sections hold nested elements (one composition file on purpose); a diagram's edge labels dim before the reading-time floor (each short diagram has one focus) |
| Frames | `npx hyperframes snapshot --at <t,...> --no-end --describe false -o ../.build/snap` | Look at `contact-sheet*.jpg`: framings land on the subject, captions are readable, nothing clipped |
| Final file | `ffprobe -show_chapters` and `ffmpeg -af volumedetect` on the MP4 | 1920x1080, 30 fps, about 6:30, six chapters plus "Intro", silent apart from the UI sounds (the contents screen measures about -91 dB), at most about 60 MB |
| Preview | `node edit/preview.mjs`, then look at a frame grid of `preview.gif` | At most about 8 MB; the play button and label are readable over every moment |
| Cleanup | `node capture/run.mjs cleanup` | Prints the tickets, BookStack comments and posts deleted, and the PR's reviewers restored |

**Pitfalls**
- **Screencast size:** Chrome needs `--force-device-scale-factor=2` for 2880×1800 frames; with only `deviceScaleFactor: 2`, the screencast sends CSS-pixel frames.
- **Mattermost's first visit** shows a "View in Browser" page before the login form; `browser.mjs` clicks through it.
- **Events before a cut's first frame** (boxes measured as a clip starts) are clamped to time 0 by `cut.mjs`.
- **Saved sign-ins go stale** when another session restarts a service; `browser.mjs` checks each against its system before use.
- **Phoenix** cuts list cells short in the DOM (match a row on the first 16 characters of its output), shows hover tooltips over the trace wherever the pointer rests (park it after a click), and its "View Session" is a link, not a button.
- **Locator `isVisible()` doesn't wait;** use `waitFor({ state: "visible" })` for content that loads after the page.
- **The model asks instead of filing** when the project is ambiguous (the helpdesk spec says to). Keep a take's thread clearly one project's.

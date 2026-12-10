# demo/

The demo video, [DEMO.mp4](../DEMO.mp4) at the repo root, and its poster, `poster.jpg`, generated from code with [HyperFrames](https://www.npmjs.com/package/hyperframes): a GSAP timeline over HTML panels and React Flow diagrams, rendered in headless Chrome. No screen recordings. How to rebuild it, for people: [README.md](README.md).

## It shows the target state on purpose

- **The film shows connectors that aren't built** as if they work: Slack, Microsoft Teams, Discord, GitHub, GitLab, Jira, Linear, Confluence and Notion, beside the built ones ([D44](../docs/ASSUMPTIONS.md#decided)).
- **Which connectors exist** is README's "How it works" diagram, which marks each one, and [docs/connectors/](../docs/connectors/README.md). Never infer the build's state from `film/plan.mjs`.
- **Text in `film/plan.mjs` is on-screen copy,** not a description of the build. Everything except the connector set is shown as built; keep it that way: no skills, event triggers or slash commands.

## Layout

| Path | What it is |
|---|---|
| `film/plan.mjs` | The film, in order: chapters, scenes, their windows, timings and captions. Facts come from the seed's storylines and the agents' eval cases; each scene's comment names the decisions it shows. |
| `film/panels.mjs` | HTML for the panels: a chat thread, the tool gateway's log, a ticket, a trace, the web console, tables and code. Neutral house style; no vendor's UI or logos. |
| `film/diagrams.mjs` | The diagrams, redrawn from README's and `docs/ARCHITECTURE.md`'s Mermaid blocks, with `checkLabels` and `readmeTools`. |
| `film/flow.mjs` | Server-renders a diagram with React Flow. |
| `film/build.mjs` | Runs the checks below, then writes `film/index.html` (the composition), `film/media/timeline.json` (timings and UI sounds) and `film/media/chapters.txt` (MP4 chapter markers). |
| `film/film.js`, `film/film.css` | The GSAP moves and the styles. |
| `film/assets/score.m4a` | The UI sounds, committed so a render needs no skill. |
| `edit/score.mjs` | Writes the score from `timeline.json` with the motion-director skill's synth (UI sounds only, no music). |
| `edit/poster.mjs` | Writes `poster.jpg` from a frame of the film. |
| `edit/encode.sh` | Muxes the render, the score and the chapter markers into `../DEMO.mp4`. |

Generated and ignored: `node_modules/`, `.build/`, `film/index.html`, `film/media/`, `film/vendor/`, `film/.hyperframes/`.

## Rules

- **Pins:** exact versions at least 7 days old; `.npmrc` enforces both. Fonts come from `@fontsource` and are vendored by the build, so a render fetches nothing.
- **HyperFrames runs offline and quiet:** `HYPERFRAMES_NO_TELEMETRY=1 DO_NOT_TRACK=1 HYPERFRAMES_SKIP_SKILLS=1`, and no `GEMINI_API_KEY` or `HEYGEN_API_KEY` in its environment. Never use `snapshot --describe`.
- **The build refuses** (each check has been seen failing):
  - a tool in a window title, or a tool call's prefix (`jira.get_issue`, `"github.*"`), that isn't in README's "How it works" diagram, so the film and README can't drift;
  - a diagram label that isn't in its doc's Mermaid block;
  - em or en dashes, marketing words (the `BANNED` list), or the working name `coworkers` in the copy, the opening and closing cards included ("AI coworkers", the category, is allowed);
  - a decision ID (`M10`, `R14`) anywhere on screen; `panels.mjs` drops them from comments it reads from the repo;
  - a caption that leaves before it can be read (0.5 s plus 0.3 s a word).
- **The working name** stays out of the copy, so the final rename ([D36](../docs/ASSUMPTIONS.md#decided)) needs no new copy. The code cards still show `COWORKERS_` variables, `coworkers-platform` and `coworkers.env`: re-render after the rename.
- **Plain, technical copy:** say what happens and why. No slogans, superlatives or decision IDs on screen.
- **Plain git for the video,** no LFS: keep `DEMO.mp4` under about 30 MB and re-render only when the film changes.

## Verify

```sh
cd demo && npm ci
node film/build.mjs                                  # the checks, then the timings per scene and chapter
cd film && HYPERFRAMES_NO_TELEMETRY=1 DO_NOT_TRACK=1 HYPERFRAMES_SKIP_SKILLS=1 npx hyperframes check
HYPERFRAMES_NO_TELEMETRY=1 DO_NOT_TRACK=1 HYPERFRAMES_SKIP_SKILLS=1 npx hyperframes snapshot --at <t,...> --no-end -o <dir>
```

- **The build** prints each scene's start and length and each chapter's; it exits 1 on a failed check.
- **`hyperframes check`** reports 0 errors. Known warnings, accepted: `nested_structure_needs_subcomposition`, `escaped_container` (the rail's captions), `composition_file_too_large`, `timeline_track_too_dense`, `negative_z_index` (React Flow's background), `text_below_floor` (UI text under 28 px is fine at 1080p on a desktop), `first_frame_empty`. Treat `line_unread` on a bot's answer as a pacing problem to fix.
- **Snapshots:** take one frame per scene (the build's timings, at about 70% of each) and read the contact sheets: nothing clipped or covered, captions in the rail, text legible.
- **Pitfall:** `hyperframes check` and `snapshot` can leave a `warmCheck.js` daemon with headless Chrome running after they exit. Stop the ones you started (`ps -eo pid,command | grep warmCheck`).
- **The file:** `ffprobe -show_chapters ../DEMO.mp4` shows 1920x1080, 30 fps, ten chapters (Intro and nine), about 5:30, under 30 MB.

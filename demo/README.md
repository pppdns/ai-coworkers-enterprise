# The demo video

[DEMO.mp4](../DEMO.mp4) is a 5½-minute walk through the platform: what people see in chat and in their tools, then the architecture behind it. It has nine chapters, with markers in the file:

1. How it fits together
2. A request, end to end
3. Identity and permissions
4. Policy and approvals
5. Durable execution
6. Threat model
7. Team agents and schedules
8. Traces and the web console
9. Evals and adding connectors

It shows the connector set we're building toward, such as Slack, Jira and GitHub, as if it works today. What works today is in the [README's Status](../README.md#status). The people and companies in it are fictional, from the development seed.

## How it's made

The film isn't recorded. It's generated from code: each scene is HTML and CSS, animated on one GSAP timeline and rendered to video by [HyperFrames](https://www.npmjs.com/package/hyperframes) in headless Chrome. The diagrams are drawn from the Mermaid diagrams in [README](../README.md#how-it-works) and [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md), and the build refuses labels that aren't in them. The sound is synthesised UI sounds, with no music or voice.

## Rebuilding it

You need Node 22 or newer with npm 11 or newer (older npm ignores `.npmrc`'s minimum release age), and ffmpeg.

```sh
cd demo
npm ci
node film/build.mjs                      # checks the copy and writes the composition
cd film
export HYPERFRAMES_NO_TELEMETRY=1 DO_NOT_TRACK=1 HYPERFRAMES_SKIP_SKILLS=1
npx hyperframes render -o ../.build/master.mp4 --quality delivery
cd .. && edit/encode.sh                  # adds the sound and chapter markers: ../DEMO.mp4
node edit/poster.mjs                     # poster.jpg
```

To change the film, edit `film/plan.mjs` and rebuild. Details for coding agents: [AGENTS.md](AGENTS.md).

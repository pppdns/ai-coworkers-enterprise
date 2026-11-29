#!/usr/bin/env node
// Records the demo's shots from the live stack. See demo/README.md.
//
//   node capture/run.mjs prep            calm Mattermost for the recording users (backs up their settings)
//   node capture/run.mjs <shot> [--take N]   record one take into .build/takes/<shot>/<N>/
//   node capture/run.mjs cleanup         delete what the takes made, restore the users' settings
//
// Writes are real: every take posts threads and the agents file and close real tickets.
// cleanup removes them, using the ledger in .build/ledger.json.

import { mkdirSync, existsSync, readFileSync, writeFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { execFileSync } from "node:child_process";
import { BUILD } from "./lib/paths.mjs";
import { close } from "./lib/browser.mjs";
import { ledger } from "./lib/ledger.mjs";
import { redmine, issuesSince } from "./lib/redmine.mjs";
import { deleteComments } from "./lib/bookstack.mjs";
import { api, login, getPreferences, setPreferences, calmPreferences, deletePost } from "./lib/mattermost.mjs";
import { URLS, ADMIN_PASSWORD, USER_PASSWORD } from "./lib/config.mjs";

const SHOTS = [
  "hero", "wiki", "stale", "unstick", "dealdesk", "research", "triage", "approval",
  "permissions", "deny", "injection", "crash", "phoenix", "secret", "terminal",
];

// The people on camera, with the custom status each shows (instead of "Update your status").
const CAST = {
  "ada.tanaka": { emoji: "briefcase", text: "Renewals, NA East" },
  "harper.petrov": { emoji: "computer", text: "API Gateway" },
  "lena.rossi": { emoji: "computer", text: "API Gateway" },
  "ines.weber": { emoji: "seedling", text: "People Ops" },
  "alex.bianchi": { emoji: "computer", text: "Webhooks" },
  "jordan.hughes": { emoji: "handshake", text: "Sales" },
  "nadia.sato": { emoji: "wave", text: "Sales" },
  "lena.singh": { emoji: "triangular_ruler", text: "Architecture" },
};
// Who is filmed in Gitea, in its dark theme like Mattermost.
const GITEA_CAST = ["harper.petrov"];

const BACKUP = join(BUILD, "backup");

async function prep() {
  mkdirSync(BACKUP, { recursive: true });
  for (const [who, status] of Object.entries(CAST)) {
    const { userId } = await login(who);
    const file = join(BACKUP, `${who}.json`);
    if (!existsSync(file)) {
      const user = await api(who, "GET", `/users/${userId}`);
      writeFileSync(
        file,
        JSON.stringify({ preferences: await getPreferences(who), customStatus: user.props?.customStatus ?? "" }),
      );
    }
    await setPreferences(who, calmPreferences(userId));
    await api(who, "PUT", `/users/${userId}/status/custom`, status);
    console.log(`prepared ${who}`);
  }
  for (const who of GITEA_CAST) {
    const file = join(BACKUP, `gitea-${who}.json`);
    const now = await giteaAs(who, "GET", "/user/settings");
    if (!existsSync(file)) writeFileSync(file, JSON.stringify({ theme: now.theme }));
    await giteaAs(who, "PATCH", "/user/settings", { theme: "gitea-dark" });
    console.log(`prepared ${who} in Gitea`);
  }
}

async function giteaAs(who, method, path, body) {
  const auth = "Basic " + Buffer.from(`${who}:${USER_PASSWORD}`).toString("base64");
  const res = await fetch(`${URLS.gitea}/api/v1${path}`, {
    method,
    headers: { authorization: auth, "content-type": "application/json" },
    body: body && JSON.stringify(body),
  });
  if (!res.ok) throw new Error(`Gitea ${method} ${path} as ${who}: HTTP ${res.status}`);
  return res.json();
}


async function gitea(method, path, body) {
  const auth = "Basic " + Buffer.from(`foo-admin:${ADMIN_PASSWORD}`).toString("base64");
  const res = await fetch(`${URLS.gitea}/api/v1${path}`, {
    method,
    headers: { authorization: auth, "content-type": "application/json" },
    body: body && JSON.stringify(body),
  });
  if (!res.ok && res.status !== 404) throw new Error(`Gitea ${method} ${path}: HTTP ${res.status} ${await res.text()}`);
  return res.status === 204 ? null : res.json().catch(() => null);
}

async function cleanup() {
  const l = ledger.read();
  for (const id of l.issues) {
    await redmine("DELETE", `/issues/${id}.json`);
    console.log(`deleted ticket #${id}`);
  }
  for (const c of l.comments) {
    const gone = deleteComments(c.pageId, c.ids);
    console.log(`deleted BookStack comments ${gone.join(", ") || "(none)"} on page ${c.pageId}`);
  }
  for (const id of [...l.posts].reverse()) {
    await deletePost(id).catch((e) => console.log(`post ${id}: ${e.message}`));
  }
  console.log(`deleted ${l.posts.length} posts`);
  for (const pr of l.prs) {
    // Put the PR's reviewers back as they were before the first take.
    const now = await gitea("GET", `/repos/${pr.repo}/pulls/${pr.number}`);
    const extra = (now.requested_reviewers ?? []).map((u) => u.login).filter((u) => !pr.reviewers.includes(u));
    const extraTeams = (now.requested_reviewers_teams ?? []).map((t) => t.name).filter((t) => !pr.teams.includes(t));
    if (extra.length || extraTeams.length) {
      await gitea("DELETE", `/repos/${pr.repo}/pulls/${pr.number}/requested_reviewers`, {
        reviewers: extra,
        team_reviewers: extraTeams,
      });
    }
    console.log(`restored reviewers on ${pr.repo}#${pr.number} (withdrew ${[...extra, ...extraTeams].join(", ") || "none"})`);
  }
  // The PR baselines stay: they are the seeded state every later cleanup restores.
  ledger.write({ posts: [], issues: [], prs: l.prs, comments: [] });
  if (process.argv.includes("--restore-users") && existsSync(BACKUP)) {
    for (const f of readdirSync(BACKUP)) {
      if (f.startsWith("gitea-")) {
        const who = f.replace(/^gitea-|\.json$/g, "");
        await giteaAs(who, "PATCH", "/user/settings", JSON.parse(readFileSync(join(BACKUP, f), "utf8")));
        console.log(`restored ${who} in Gitea`);
        continue;
      }
      const who = f.replace(/\.json$/, "");
      const { userId } = await login(who);
      const b = JSON.parse(readFileSync(join(BACKUP, f), "utf8"));
      // Remove what prep set, then put back what the person had.
      await api(who, "POST", `/users/${userId}/preferences/delete`, calmPreferences(userId));
      if (b.preferences.length) await setPreferences(who, b.preferences);
      if (b.customStatus) await api(who, "PUT", `/users/${userId}/status/custom`, JSON.parse(b.customStatus));
      else await api(who, "DELETE", `/users/${userId}/status/custom`);
      console.log(`restored ${who}`);
    }
  }
}

async function shot(name) {
  const takeArg = process.argv.indexOf("--take");
  const base = join(BUILD, "takes", name);
  mkdirSync(base, { recursive: true });
  const n =
    takeArg > 0
      ? Number(process.argv[takeArg + 1])
      : Math.max(0, ...readdirSync(base).filter((d) => /^\d+$/.test(d)).map(Number)) + 1;
  const dir = join(base, String(n));
  mkdirSync(dir, { recursive: true });
  console.log(`load: ${execFileSync("uptime").toString().trim()}`);
  const started = Date.now();
  const { default: run } = await import(`./shots/${name}.mjs`);
  let result;
  try {
    result = await run({ dir, take: n });
  } finally {
    // Whatever the agents filed from this take's threads, even a ticket no reply linked,
    // goes in the ledger so cleanup removes it.
    const posts = ledger.read().posts;
    for (const who of Object.keys(CAST)) {
      for (const id of await issuesSince(who, started, posts)) ledger.add("issues", id);
    }
  }
  console.log(`${name} take ${n} done in ${Math.round((Date.now() - started) / 1000)} s: ${dir}`);
  console.log(JSON.stringify(result, null, 2));
}

const cmd = process.argv[2];
try {
  if (cmd === "prep") await prep();
  else if (cmd === "cleanup") await cleanup();
  else if (SHOTS.includes(cmd)) await shot(cmd);
  else {
    console.error(`usage: run.mjs prep | cleanup [--restore-users] | ${SHOTS.join(" | ")} [--take N] [--hero-take N (phoenix, terminal)] [--eval (terminal)]`);
    process.exitCode = 2;
  }
} finally {
  await close();
}

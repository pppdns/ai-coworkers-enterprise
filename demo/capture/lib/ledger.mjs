// What each take made in the shared systems, so --cleanup can take it away again.
// Kept in .build/ledger.json: { posts: [id], issues: [id], prs: [{ repo, number, reviewers, teams }],
// comments: [{ pageId, login, since }] } (BookStack comments an agent made for `login`).

import { existsSync, readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { join } from "node:path";
import { BUILD } from "./paths.mjs";

const FILE = join(BUILD, "ledger.json");

function load() {
  const empty = { posts: [], issues: [], prs: [], comments: [] };
  if (!existsSync(FILE)) return empty;
  return { ...empty, ...JSON.parse(readFileSync(FILE, "utf8")) };
}

function save(l) {
  mkdirSync(BUILD, { recursive: true });
  writeFileSync(FILE, JSON.stringify(l, null, 2) + "\n");
}

export const ledger = {
  read: load,
  add(kind, value) {
    const l = load();
    if (!l[kind].some((v) => JSON.stringify(v) === JSON.stringify(value))) l[kind].push(value);
    save(l);
  },
  write: save,
};

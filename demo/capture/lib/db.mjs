// Read-only queries on the platform's database, through the stack's Postgres container.

import { execFileSync } from "node:child_process";
import { REPO } from "./paths.mjs";

export function query(sql) {
  const out = execFileSync(
    "docker",
    ["compose", "-p", "takehome", "exec", "-T", "postgres", "psql", "-U", "mmuser", "-d", "foo_platform", "-At", "-F", "\t", "-c", sql],
    { cwd: REPO, encoding: "utf8" },
  );
  return out.trim() ? out.trim().split("\n").map((l) => l.split("\t")) : [];
}

// The runs one person started since a time, oldest first, with their trace IDs.
export function runsSince(requester, sinceMs) {
  const since = new Date(sinceMs - 2000).toISOString();
  return query(
    `select r.id, r.agent, r.status, (select a.trace_id from audit_log a where a.run_id = r.id and a.trace_id is not null order by a.id limit 1)
       from runs r where r.requester = '${requester.replace(/'/g, "")}' and r.created_at >= '${since}' order by r.created_at`,
  ).map(([id, agent, status, trace]) => ({ id, agent, status, trace }));
}

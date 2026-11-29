// Restarting the platform's worker mid-run, for the crash-and-resume shot. The worker is
// shared by every session, so it's only restarted when no other run holds a job.

import { execFileSync } from "node:child_process";
import { REPO } from "./paths.mjs";
import { query } from "./db.mjs";

// Jobs leased now, other than the given run's.
export function otherActiveJobs(runId) {
  return query(
    `select run_id, requester from jobs where status not in ('done', 'failed') and lease_expires_at > now()` +
      (runId ? ` and run_id <> '${runId.replace(/[^0-9a-f-]/g, "")}'` : ""),
  );
}

export function restartWorker() {
  const startedAt = new Date();
  execFileSync("docker", ["compose", "-p", "takehome", "restart", "platform-worker"], { cwd: REPO, stdio: "ignore" });
  return startedAt;
}

// The worker's log lines since `since` that mention the run: the platform logs one JSON
// object per line (telemetry), already redacted.
export function workerLog(since, runId) {
  const out = execFileSync(
    "docker",
    ["compose", "-p", "takehome", "logs", "--no-color", "--no-log-prefix", "--since", since.toISOString(), "platform-worker"],
    { cwd: REPO, encoding: "utf8", maxBuffer: 64 * 1024 * 1024 },
  );
  return out.split("\n").filter((l) => l.trim());
}

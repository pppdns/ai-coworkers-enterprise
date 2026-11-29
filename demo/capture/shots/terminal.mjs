// Under the hood, as text: the hero run's audit log as Ada and as someone else, and, with
// --eval, a full run of the platform-agent evals (paid, under a dollar, about two minutes).
//
//   node capture/run.mjs terminal [--hero-take N] [--eval]

import { join } from "node:path";
import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { BUILD, REPO } from "../lib/paths.mjs";

function heroTake() {
  const arg = process.argv.indexOf("--hero-take");
  const base = join(BUILD, "takes", "hero");
  const n = arg > 0 ? process.argv[arg + 1] : readdirSync(base).filter((d) => /^\d+$/.test(d)).sort((a, b) => b - a)[0];
  return JSON.parse(readFileSync(join(base, String(n), "take.json"), "utf8"));
}

function sh(cmd, args) {
  const r = spawnSync(cmd, args, { cwd: REPO, encoding: "utf8" });
  return { out: (r.stdout || "") + (r.stderr || ""), code: r.status };
}

export default async function terminal({ dir }) {
  const run = heroTake().platformRuns?.[0];
  if (!run) throw new Error("the hero take has no platform runs recorded");
  const show = (as) => sh("docker", ["compose", "-p", "takehome", "exec", "-T", "platform-api", "foo-platform", "runs", "show", run.id, "--as", as]);
  const asAda = show("ada.tanaka");
  const asOther = show("harper.petrov");
  writeFileSync(join(dir, "audit.txt"), asAda.out);
  writeFileSync(join(dir, "audit-other.txt"), `${asOther.out}exit ${asOther.code}\n`);
  const take = { run: run.id, auditLines: asAda.out.split("\n").length, otherExit: asOther.code };
  if (process.argv.includes("--eval")) {
    const ev = sh("scripts/eval", []);
    writeFileSync(join(dir, "eval.txt"), `${ev.out}exit ${ev.code}\n`);
    take.evalExit = ev.code;
  }
  writeFileSync(join(dir, "take.json"), JSON.stringify(take, null, 2) + "\n");
  return take;
}

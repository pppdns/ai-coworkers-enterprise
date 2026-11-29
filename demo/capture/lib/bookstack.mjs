// BookStack writes the agents make for people on camera, and their cleanup.
//
// BookStack has no admin API token outside the platform, so these run a short script inside the
// platform-api container: it opens the platform's secrets store, as the eval runner does, and
// uses the platform's own BookStack token there. The token never leaves the container; the
// script prints only comment IDs.

import { execFileSync } from "node:child_process";
import { REPO } from "./paths.mjs";

const SCRIPT = `
import asyncio, json, sys, httpx, psycopg
from foo_platform.settings import Settings
from foo_platform.secrets import SecretsStore

async def main(mode, page_id, arg1, arg2):
    s = Settings()
    store = SecretsStore(s.secrets_key.get_secret_value())
    async with await psycopg.AsyncConnection.connect(s.database_url.get_secret_value()) as conn:
        token = await store.get(conn, "bookstack.token", kind="api_key")
    out = []
    async with httpx.AsyncClient(base_url=s.bookstack_url, headers={"Authorization": "Token " + token}, timeout=30) as c:
        if mode == "find":  # arg1: the credit text, arg2: made since (ISO)
            r = await c.get("/api/comments", params={"filter[commentable_type]": "page", "filter[commentable_id]": page_id, "count": 500})
            for item in r.raise_for_status().json()["data"]:
                if (item.get("created_at") or "") < arg2:
                    continue
                got = (await c.get(f"/api/comments/{item['id']}")).raise_for_status().json()
                if arg1 in (got.get("html") or ""):
                    out.append(item["id"])
        else:  # delete: arg1 is a comma-separated list of comment IDs
            for cid in [int(x) for x in arg1.split(",") if x]:
                r = await c.delete(f"/api/comments/{cid}")
                if r.status_code != 404:
                    r.raise_for_status()
                out.append(cid)
    print(json.dumps(out))

asyncio.run(main(sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]))
`;

function run(mode, pageId, a, b) {
  const out = execFileSync(
    "docker",
    ["compose", "-p", "takehome", "exec", "-T", "platform-api", "python", "-c", SCRIPT, mode, String(pageId), a, b],
    { cwd: REPO, encoding: "utf8" },
  );
  return JSON.parse(out.trim().split("\n").at(-1));
}

// The IDs of the comments on `pageId` made since `sinceIso` that credit `login` (the platform's
// footer: "for @<login> via the Foo agent <agent>"). Called right after a take's run, so the
// ledger holds exactly the take's comments and cleanup never has to guess.
export function findAgentComments(pageId, login, sinceIso) {
  return run("find", pageId, `for @${login} via the Foo agent`, sinceIso);
}

export function deleteComments(pageId, ids) {
  return run("delete", pageId, ids.join(","), "");
}

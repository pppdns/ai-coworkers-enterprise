// BookStack writes the agents make for people on camera, and their cleanup.
//
// BookStack has no admin API token outside the platform, so cleanup runs a short script inside
// the platform-api container: it opens the platform's secrets store, as the eval runner does,
// and uses the platform's own BookStack token there. The token never leaves the container.

import { execFileSync } from "node:child_process";
import { REPO } from "./paths.mjs";

const SCRIPT = `
import asyncio, json, sys, httpx, psycopg
from foo_platform.settings import Settings
from foo_platform.secrets import SecretsStore

async def main(page_id, credit, since, thread):
    s = Settings()
    store = SecretsStore(s.secrets_key.get_secret_value())
    async with await psycopg.AsyncConnection.connect(s.database_url.get_secret_value()) as conn:
        token = await store.get(conn, "bookstack.token", kind="api_key")
    deleted = []
    async with httpx.AsyncClient(base_url=s.bookstack_url, headers={"Authorization": "Token " + token}, timeout=30) as c:
        r = await c.get("/api/comments", params={"filter[commentable_type]": "page", "filter[commentable_id]": page_id, "count": 500})
        for item in r.raise_for_status().json()["data"]:
            if (item.get("created_at") or "") < since:
                continue
            got = (await c.get(f"/api/comments/{item['id']}")).raise_for_status().json()
            html = got.get("html") or ""
            if credit in html and (not thread or thread in html):
                (await c.delete(f"/api/comments/{item['id']}")).raise_for_status()
                deleted.append(item["id"])
    print(json.dumps(deleted))

asyncio.run(main(int(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else ""))
`;

// Deletes the comments on `pageId` made since `sinceIso` whose text credits `login` (the
// platform's footer: "for @<login> via the Foo agent <agent>") and, when given, mentions
// `thread` (the take's root post ID, which the agent links in its note). Returns their IDs.
export function deleteAgentComments(pageId, login, sinceIso, thread = "") {
  const out = execFileSync(
    "docker",
    ["compose", "-p", "takehome", "exec", "-T", "platform-api", "python", "-c", SCRIPT, String(pageId), `for @${login} via the Foo agent`, sinceIso, thread],
    { cwd: REPO, encoding: "utf8" },
  );
  return JSON.parse(out.trim().split("\n").at(-1));
}

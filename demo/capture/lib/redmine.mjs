// Redmine's REST API as admin, for cleanup and for checking what a take made.

import { URLS, ADMIN_PASSWORD } from "./config.mjs";

const AUTH = "Basic " + Buffer.from(`admin:${ADMIN_PASSWORD}`).toString("base64");

export async function redmine(method, path) {
  const res = await fetch(`${URLS.redmine}${path}`, { method, headers: { authorization: AUTH } });
  if (!res.ok && res.status !== 404) throw new Error(`Redmine ${method} ${path}: HTTP ${res.status}`);
  return res.status === 404 || method !== "GET" ? null : res.json();
}

// Did this take make ticket `id`: filed by `login`, no earlier than `sinceMs`? Only such
// tickets go in the ledger, so cleanup never deletes a ticket the agent merely linked.
export async function madeByTake(id, login, sinceMs) {
  const issue = (await redmine("GET", `/issues/${id}.json`))?.issue;
  if (!issue) return false;
  const users = await redmine("GET", `/users.json?name=${encodeURIComponent(login)}`);
  const user = users?.users?.find((u) => u.login === login);
  return Boolean(user) && issue.author?.id === user.id && Date.parse(issue.created_on) >= sinceMs - 5000;
}

// The tickets `login` filed since `sinceMs` whose text links one of `postIds` (the agents put
// the thread's permalink in every ticket they file). Other sessions file tickets as the same
// seeded people, so the author and time alone would catch theirs too.
export async function issuesSince(login, sinceMs, postIds) {
  if (!postIds.length) return [];
  const users = await redmine("GET", `/users.json?name=${encodeURIComponent(login)}`);
  const user = users?.users?.find((u) => u.login === login);
  if (!user) return [];
  const since = new Date(sinceMs - 5000).toISOString().replace(/\.\d+Z$/, "Z");
  const found = await redmine("GET", `/issues.json?author_id=${user.id}&status_id=*&created_on=%3E%3D${since}&limit=100`);
  return (found?.issues ?? []).filter((i) => postIds.some((p) => (i.description || "").includes(p))).map((i) => i.id);
}

// Files a ticket as `login` (admin, switched to that user), returning its ID.
export async function fileTicketAs(login, issue) {
  const res = await fetch(`${URLS.redmine}/issues.json`, {
    method: "POST",
    headers: { authorization: AUTH, "content-type": "application/json", "X-Redmine-Switch-User": login },
    body: JSON.stringify({ issue }),
  });
  if (!res.ok) throw new Error(`filing a ticket as ${login}: HTTP ${res.status} ${await res.text()}`);
  return (await res.json()).issue.id;
}

// The journal entries (comments, changes) on a ticket, as admin sees them.
export async function journals(id) {
  return (await redmine("GET", `/issues/${id}.json?include=journals`))?.issue?.journals ?? [];
}

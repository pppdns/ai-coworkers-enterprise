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

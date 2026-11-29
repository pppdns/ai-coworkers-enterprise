// Mattermost's REST API as a seeded person or the admin, and a browser signed in as them.

import { URLS, USER_PASSWORD, ADMIN_PASSWORD, TEAM } from "./config.mjs";

const sessions = new Map(); // login -> { token, userId }

export async function login(loginId) {
  if (sessions.has(loginId)) return sessions.get(loginId);
  const password = loginId === "admin" ? ADMIN_PASSWORD : USER_PASSWORD;
  const res = await fetch(`${URLS.mattermost}/api/v4/users/login`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ login_id: loginId, password }),
  });
  if (!res.ok) throw new Error(`Mattermost login as ${loginId}: HTTP ${res.status}`);
  const token = res.headers.get("token");
  const user = await res.json();
  const s = { token, userId: user.id, username: user.username };
  sessions.set(loginId, s);
  return s;
}

export async function api(loginId, method, path, body) {
  const { token } = await login(loginId);
  const res = await fetch(`${URLS.mattermost}/api/v4${path}`, {
    method,
    headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await res.text();
  if (!res.ok) throw new Error(`Mattermost ${method} ${path} as ${loginId}: HTTP ${res.status} ${text}`);
  return text ? JSON.parse(text) : null;
}

export async function channelByName(name, as = "admin") {
  return api(as, "GET", `/teams/name/${TEAM}/channels/name/${name}`);
}

export async function post(loginId, channelId, message, rootId = "") {
  return api(loginId, "POST", "/posts", { channel_id: channelId, message, root_id: rootId });
}

export async function deletePost(postId) {
  return api("admin", "DELETE", `/posts/${postId}`);
}

export async function threadPosts(rootId, as = "admin") {
  const t = await api(as, "GET", `/posts/${rootId}/thread`);
  return t.order.map((id) => t.posts[id]).sort((a, b) => a.create_at - b.create_at);
}

// Preferences that make the UI calm on camera: dark theme, no tours or tips.
const DARK = {
  type: "Onyx",
  sidebarBg: "#121317", sidebarText: "#e3e4e8", sidebarUnreadText: "#ffffff",
  sidebarTextHoverBg: "#25262a", sidebarTextActiveBorder: "#4a7ce8", sidebarTextActiveColor: "#ffffff",
  sidebarHeaderBg: "#121317", sidebarHeaderTextColor: "#ffffff", sidebarTeamBarBg: "#0b0c0e",
  onlineIndicator: "#3db887", awayIndicator: "#f5ab00", dndIndicator: "#d24b4e",
  mentionBg: "#4a7ce8", mentionBj: "#4a7ce8", mentionColor: "#ffffff",
  centerChannelBg: "#191b1f", centerChannelColor: "#e3e4e8", newMessageSeparator: "#5d89ea",
  linkColor: "#5d89ea", buttonBg: "#4a7ce8", buttonColor: "#ffffff", errorTextColor: "#da6c6e",
  mentionHighlightBg: "#0d6e6e", mentionHighlightLink: "#a4f4f4", codeTheme: "monokai",
};

export function calmPreferences(userId) {
  const p = (category, name, value) => ({ user_id: userId, category, name, value });
  return [
    p("theme", "", JSON.stringify(DARK)),
    p("tutorial_step", userId, "999"),
    p("recommended_next_steps", "hide", "true"),
    p("onboarding_task_list", "onboarding_task_list_show", "false"),
    p("onboarding_task_list", "onboarding_task_list_open", "false"),
    p("insights", "insights_tutorial_state", JSON.stringify({ insights_modal_viewed: true })),
    p("crt_thread_pane_step", userId, "999"),
    p("crt_tutorial_triggered", userId, "999"),
    p("crt_tutorial_auto_tour_step", userId, "999"),
    p("drafts", "drafts_tour_tip_showed", JSON.stringify({ drafts_tour_tip_showed: true })),
    p("app_bar", "channel_with_board_tip_showed", JSON.stringify({ channel_with_board_tip_showed: true })),
    p("display_settings", "use_military_time", "false"),
    p("display_settings", "collapsed_reply_threads", "on"),
    p("display_settings", "colorize_usernames", "true"),
    p("display_settings", "name_format", "full_name"),
  ];
}

export async function getPreferences(loginId) {
  const { userId } = await login(loginId);
  return api(loginId, "GET", `/users/${userId}/preferences`);
}

export async function setPreferences(loginId, prefs) {
  const { userId } = await login(loginId);
  return api(loginId, "PUT", `/users/${userId}/preferences`, prefs);
}

// A browser context signed in as this person, by the session cookie the web app uses.
export async function signIn(context, loginId) {
  const { token, userId } = await login(loginId);
  const { hostname } = new URL(URLS.mattermost);
  await context.addCookies([
    { name: "MMAUTHTOKEN", value: token, domain: hostname, path: "/", httpOnly: true },
    { name: "MMUSERID", value: userId, domain: hostname, path: "/" },
  ]);
}

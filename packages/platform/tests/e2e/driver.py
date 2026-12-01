"""The Mattermost test driver (M37): acts as seeded people through the REST API, clicks
approval buttons through the action endpoint, and waits for the agent's posts and reactions."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import httpx

PASSWORD = "Seed-User-2026!"  # every person's in the development seed (packages/devseed)


async def wait_for[T](
    check: Callable[[], Awaitable[T | None]], what: str, within: float = 60.0
) -> T:
    """``check``'s first truthy result; fails after ``within`` seconds."""
    deadline = time.monotonic() + within
    while True:
        found = await check()
        if found:
            return found
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out waiting for {what}")
        await asyncio.sleep(0.5)


@dataclass
class Person:
    """One signed-in Mattermost user."""

    client: httpx.AsyncClient
    id: str
    username: str

    async def _call(self, method: str, path: str, **kw: Any) -> Any:
        resp = await self.client.request(method, path, **kw)
        resp.raise_for_status()
        return resp.json() if resp.content else None

    async def post(self, channel_id: str, message: str, root_id: str | None = None) -> dict:
        body = {"channel_id": channel_id, "message": message, "root_id": root_id or ""}
        return await self._call("POST", "/posts", json=body)

    async def dm_with(self, user_id: str) -> str:
        return (await self._call("POST", "/channels/direct", json=[self.id, user_id]))["id"]

    async def thread(self, post_id: str) -> list[dict]:
        found = await self._call("GET", f"/posts/{post_id}/thread")
        return sorted(found["posts"].values(), key=lambda p: p["create_at"])

    async def channel_posts(self, channel_id: str, since_ms: int) -> list[dict]:
        found = await self._call("GET", f"/channels/{channel_id}/posts", params={"since": since_ms})
        return sorted(found["posts"].values(), key=lambda p: p["create_at"])

    async def reactions(self, post_id: str) -> set[str]:
        return {
            r["emoji_name"] for r in await self._call("GET", f"/posts/{post_id}/reactions") or []
        }

    async def click(self, post_id: str, action_id: str) -> httpx.Response:
        """What the button does in the app: Mattermost calls the integration's URL."""
        return await self.client.post(f"/posts/{post_id}/actions/{action_id}", json={})


async def sign_in(base_url: str, login: str, password: str = PASSWORD) -> Person:
    client = httpx.AsyncClient(base_url=base_url.rstrip("/") + "/api/v4", timeout=30)
    resp = await client.post("/users/login", json={"login_id": login, "password": password})
    resp.raise_for_status()
    client.headers["Authorization"] = f"Bearer {resp.headers['Token']}"
    user = resp.json()
    return Person(client, user["id"], user["username"])

from __future__ import annotations

import httpx

from config.config import get_settings


async def send_discord_message(content: str, embeds=None) -> None:
    url = get_settings().DISCORD_WEBHOOK_URL
    if not url:
        return

    payload = {"content": content}
    if embeds is not None:
        payload["embeds"] = embeds

    async with httpx.AsyncClient(timeout=15.0) as client:
        await client.post(url, json=payload)


async def send_discord_embed(title: str, fields: dict[str, str]) -> None:
    url = get_settings().DISCORD_WEBHOOK_URL
    if not url:
        return

    payload = {
        "embeds": [
            {
                "title": title,
                "fields": [{"name": k, "value": str(v), "inline": True} for k, v in fields.items()]
            }
        ]
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        await client.post(url, json=payload)

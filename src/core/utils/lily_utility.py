from __future__ import annotations

from typing import Union, Optional, cast, TYPE_CHECKING, Tuple
import os
import json

from datetime import datetime, timezone
from dataclasses import dataclass
from typing import Optional, Any

import discord
import asyncio
import logging
import aiohttp
from discord.ext import commands

if TYPE_CHECKING:
    from src.lily import Lily


logger = logging.getLogger("lily")

# Constants
UTC = timezone.utc


def format_currency(val: Union[str, int]) -> str:
    value = int(val)
    if value >= 1_000_000_000_000_000_000_000_000_000_000_000:  
        return f"{value / 1_000_000_000_000_000_000_000_000_000_000_000:.1f}DX"
    elif value >= 1_000_000_000_000_000_000_000_000_000_000:  
        return f"{value / 1_000_000_000_000_000_000_000_000_000_000:.1f}NX"
    elif value >= 1_000_000_000_000_000_000_000_000_000:  
        return f"{value / 1_000_000_000_000_000_000_000_000_000:.1f}OX"
    elif value >= 1_000_000_000_000_000_000_000_000:  
        return f"{value / 1_000_000_000_000_000_000_000_000:.1f}SPX"
    elif value >= 1_000_000_000_000_000_000_000: 
        return f"{value / 1_000_000_000_000_000_000_000:.1f}SX"
    elif value >= 1_000_000_000_000_000_000:  
        return f"{value / 1_000_000_000_000_000_000:.1f}QI"
    elif value >= 1_000_000_000_000_000:  
        return f"{value / 1_000_000_000_000_000:.1f}QT"
    elif value >= 1_000_000_000_000: 
        return f"{value / 1_000_000_000_000:.1f}T"
    elif value >= 1_000_000_000:  
        return f"{value / 1_000_000_000:.1f}B"
    elif value >= 1_000_000:  
        return f"{value / 1_000_000:.1f}M"
    elif value >= 1_000:  
        return f"{value / 1_000:.1f}k"
    else:
        return str(int(value))


def format_duration(seconds: int | float) -> str:
    units = [
        ("month", 30 * 24 * 60 * 60),
        ("week", 7 * 24 * 60 * 60),
        ("day", 24 * 60 * 60),
        ("hour", 60 * 60),
        ("minute", 60),
        ("second", 1),
    ]

    for name, unit_seconds in units:
        if seconds >= unit_seconds:
            value = seconds / unit_seconds
            return f"{value:.1f} {name}{'s' if value != 1 else ''}"

    return "0 seconds"
    
# function used to safely load an json
def load_json(path: str) -> dict:
    if not os.path.exists(path):
        return {}

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data
    except (json.JSONDecodeError, OSError):
        return {}
    
# returns current time based on ust
def utcnow() -> datetime:
    return datetime.now(UTC)

def parse_date(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    return datetime.fromisoformat(ts)

def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).replace(microsecond=0).isoformat()

def proper_capatilize(text):
    return " ".join(word[:1].upper() + word[1:] for word in text.split())

async def change_nickname(
    actor: discord.Member,
    bot_member: discord.Member,
    member: discord.Member,
    name: str | None
) -> str | None:
    if member != actor and actor.top_role <= member.top_role:
        return "You cannot act on this user their role is higher than or equal to yours."

    if member.top_role >= bot_member.top_role:
        return "I can't change that member's nickname their top role is higher or equal to mine."

    if name is not None and len(name) > 32:
        return "Nicknames cannot be longer than 32 characters."

    try:
        await member.edit(
            nick=name,
            reason=f"Changed by {actor}"
        )
        return None

    except discord.Forbidden:
        return "I don't have permission to change that member's nickname."

async def fetch_json(session, url, method="GET", **kwargs):
    async with session.request(method, url, **kwargs) as resp:
        if resp.status != 200:
            text = await resp.text()
            raise Exception(f"HTTP {resp.status}: {text}")
        return await resp.json()

def length(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2

def truncate(text: str, limit: int = 1024) -> str:
    suffix = "\n[...]"

    if length(text) <= limit:
        return text

    suffix_length = length(suffix)
    max_text_length = limit - suffix_length

    encoded = text.encode("utf-16-le")
    truncated = encoded[:max_text_length * 2]

    return truncated.decode("utf-16-le", errors="ignore") + suffix

async def purge_messages_by_user(
    ctx: discord.Interaction | commands.Context,
    user: discord.Member,
    limit=500
) -> Tuple[int, int]:

    if isinstance(ctx, discord.Interaction):
        bot = ctx.client
        invoker = ctx.user
    else:
        bot = ctx.bot
        invoker = ctx.author

    adb = cast("Lily", bot).adb
    assert adb is not None

    guild = ctx.guild
    assert guild is not None and isinstance(invoker, discord.Member)

    batches = await adb.get_user_message_ids(guild.id, user.id, limit)

    deleted = 0
    skipped = 0
    for channel_id, ids in batches.items():
        channel = guild.get_channel_or_thread(channel_id)
        if not isinstance(channel, (discord.TextChannel, discord.Thread, discord.VoiceChannel)):
            skipped += 1
            continue

        if not (
            channel.permissions_for(invoker).manage_messages
            and channel.permissions_for(guild.me).manage_messages
        ):
            skipped += 1
            continue

        for i in range(0, len(ids), 100):
            chunk = ids[i : i + 100]

            if len(chunk) < 2:
                message_id = chunk[0]
                try:
                    await channel.get_partial_message(message_id).delete()
                except discord.NotFound:
                    await adb.remove_messages(chunk)
                except discord.HTTPException:
                    logger.exception(
                        "single delete failed for %s in channel %s",
                        message_id,
                        channel_id,
                    )
                else:
                    await adb.remove_messages(chunk)
                    deleted += 1
                continue

            try:
                await channel.delete_messages(
                    [discord.Object(id=m) for m in chunk],
                    reason=f"Deleted by {invoker.id}"
                )
            except discord.NotFound:
                break
            except discord.HTTPException:
                logger.exception(
                    "bulk delete failed in channel %s",
                    channel_id,
                )
                break
            await adb.remove_messages(chunk)
            deleted += len(chunk)

    return (deleted, skipped)


_USERS = "https://users.roblox.com/v1"
_THUMBS = "https://thumbnails.roblox.com/v1"

@dataclass(frozen=True, slots=True)
class RobloxUser:
    id: int
    username: str
    display_name: str
    description: str
    created_at: str
    is_banned: bool
    has_verified_badge: bool
    avatar_url: str | None

    @property
    def profile_url(self) -> str:
        return f"https://www.roblox.com/users/{self.id}/profile"

async def fetch_roblox_user(
    username: str,
    *,
    avatar_size: str = "420x420",
    timeout: float = 10.0,
) -> RobloxUser | None:
    username = username.strip()
    if not username:
        return None

    client_timeout = aiohttp.ClientTimeout(total=timeout)

    async with aiohttp.ClientSession(timeout=client_timeout) as session:

        async def request(method: str, url: str, **kwargs: Any) -> dict[str, Any]:
            async with session.request(method, url, **kwargs) as resp:
                resp.raise_for_status()
                return await resp.json()

        lookup = await request(
            "POST",
            f"{_USERS}/usernames/users",
            json={"usernames": [username], "excludeBannedUsers": False},
        )

        matches = lookup.get("data")
        if not matches:
            return None

        user_id = matches[0]["id"]

        async def fetch_details() -> dict[str, Any]:
            return await request("GET", f"{_USERS}/users/{user_id}")

        async def fetch_avatar() -> str | None:
            try:
                payload = await request(
                    "GET",
                    f"{_THUMBS}/users/avatar-headshot",
                    params={
                        "userIds": user_id,
                        "size": avatar_size,
                        "format": "Png",
                        "isCircular": "false",
                    },
                )
                entry = payload["data"][0]
                return entry["imageUrl"] if entry.get("state") == "Completed" else None
            except (aiohttp.ClientError, asyncio.TimeoutError, KeyError, IndexError):
                return None

        info, avatar_url = await asyncio.gather(
            fetch_details(),
            fetch_avatar(),
        )

        return RobloxUser(
            id=info["id"],
            username=info["name"],
            display_name=info["displayName"],
            description=info.get("description") or "",
            created_at=discord.utils.format_dt(
                datetime.fromisoformat(info["created"].replace("Z", "+00:00")),
                style="D",
            ),
            is_banned=info.get("isBanned", False),
            has_verified_badge=info.get("hasVerifiedBadge", False),
            avatar_url=avatar_url,
        )
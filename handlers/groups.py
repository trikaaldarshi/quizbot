# Created by @shuklaji
"""Resolve Telegram configuration inputs before applying database changes."""
import asyncio

from telethon import utils
from telethon.errors import ChatAdminRequiredError, UserNotParticipantError
from telethon.tl.types import Channel, Chat, User


def reference(value):
    if value.lstrip("-").isdigit():
        return int(value)
    return "@" + value.lstrip("@")


async def resolve_group(client, value):
    async with asyncio.timeout(8):
        entity = await client.get_entity(reference(value))
        if not isinstance(entity, (Chat, Channel)) or isinstance(entity, Channel) and not entity.megagroup:
            raise ValueError("Choose a Telegram group or supergroup.")
        await client.get_permissions(entity, "me")
    return utils.get_peer_id(entity), entity.title, getattr(entity, "username", None)


async def resolve_user(client, value, group=None):
    async with asyncio.timeout(8):
        entity = await client.get_entity(reference(value))
        if not isinstance(entity, User) or entity.bot or entity.deleted:
            raise ValueError("Choose an active Telegram user.")
        membership = ""
        if group is not None:
            try:
                await client.get_permissions(group, entity)
                membership = " · membership verified"
            except UserNotParticipantError:
                raise ValueError("The user is not a member of the selected group.") from None
            except ChatAdminRequiredError:
                membership = " · membership unavailable to this session"
    label = " ".join(filter(None, (entity.first_name, entity.last_name)))
    username = f" @{entity.username}" if entity.username else ""
    return entity.id, f"{label}{username} ({entity.id}){membership}"

from typing import Optional
from discord import app_commands
import discord
from discord.ext import commands, tasks

from src.core.database.integrations.bot_globals import BotGlobalsDatabaseAccess
from src.core.database.integrations.archive import ArchiveAccess
from src.core.logging.lily_logging import LilyLoggingController
from src.core.utils.embeds.sLilyEmbed import simple_embed
from src.core.features.moderation.components.lily_moderation_components import AppealButton, AppealHandleButton
from src.core.configs.path import CONFIG_DB, ARCHIVE_DB
from src.core.features.events import on_audit_log_entry_create
from src.core.events.event_dispatcher import EventDispatcher, EventPayload

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore

import re
import logging
import time

logger = logging.getLogger("lily")


class Lily(commands.Bot):
    def __init__(self, events: EventDispatcher):
        intents = discord.Intents.all()
        intents.presences = False
        intents.members = False
        intents.message_content = True

        self.lily_session = None
        self.events = events
        self.db: Optional[BotGlobalsDatabaseAccess] = None
        self.adb: Optional[ArchiveAccess] = None
        self.scheduler: Optional[AsyncIOScheduler] = None
        self.logging_controller: Optional[LilyLoggingController] = None

        self.img = {
            'border' : 'https://cdn.discordapp.com/attachments/1438505067341680690/1438507704275570869/Border.png?ex=69172232&is=6915d0b2&hm=6fc4724fb6fb44c83c8fb82425f287c19c762d161ff882420f69abaaf725ad3a&',
            'warn' : 'https://media.discordapp.net/attachments/1438505067341680690/1438505320237236345/warn.png?ex=69171ffa&is=6915ce7a&hm=e25be9dacbbb4e718bd6d339c6a41c1740999e8ebacd6cff6bf12d9c4dd537f1&=&format=webp&quality=lossless',
            'member' : 'https://media.discordapp.net/attachments/1438505067341680690/1438505287052169259/member.png?ex=69171ff2&is=6915ce72&hm=bb90f5f2aaed4b7f0a50741e05e3e94d790596f44a99590a430a82fe500800e1&=&format=webp&quality=lossless',
            'logs' : 'https://media.discordapp.net/attachments/1438505067341680690/1438505245625024512/logs.png?ex=69171fe8&is=6915ce68&hm=3530c689a64656f50a78ddafa82138bd2c0d22e92d2ca281eb00423bea7cc7be&=&format=webp&quality=lossless'
        }

        self.emoji = {
            "arrow": "<:arrow:1541850893794807889>",
            "ban_hammer": "<:ban_hammer:1541850896261062787>",
            "beli": "<:beli:1541850899343876287>",
            "bookmark": "<:bookmark:1541850902057590794>",
            "bot": "<:bot:1541850904628695180>",
            "calender": "<:calender:1541850907354992843>",
            "checked": "<:checked:1541850909678768198>",
            "clock": "<:clock:1541850912656597072>",
            "coin": "<:coin:1541850915244613815>",
            "cross": "<:cross:1541850917819650118>",
            "dnd": "<:dnd:1541850920877555804>",
            "gift": "<:gift:1541850923125706792>",
            "invisible": "<:invisible:1541850926803976263>",
            "left": "<:left:1541850928913842421>",
            "logs": "<:logs:1541850931509854298>",
            "member": "<:member:1541850933829439528>",
            "music_author": "<:music_author:1541850936358740078>",
            "music_folder": "<:music_folder:1541850938577387530>",
            "music_play": "<:music_play:1541850940804702430>",
            "music_playlist": "<:music_playlist:1541850943568744518>",
            "music_repeat": "<:music_repeat:1541850946575802398>",
            "music_shuffle": "<:music_shuffle:1541850950413717565>",
            "mute": "<:mute:1541850953244745940>",
            "online": "<:online:1541850955652403210>",
            "paper_clip": "<:paper_clip:1541850957770661969>",
            "pencil": "<:pencil:1541850960484376639>",
            "perm": "<:perm:1541850964926144702>",
            "pin": "<:pin:1541850967782461571>",
            "right": "<:right:1541850970135199874>",
            "shield": "<:shield:1541850972589129768>",
            "staff": "<:staff:1541850975072157716>",
            "ticket": "<:ticket:1541850977664245870>",
            "user": "<:user:1541850979883028631>",
            "user_claim": "<:user_claim:1541850982189760602>",
            "user_unclaim": "<:user_unclaim:1541850985239027782>",
            "verified": "<:verified:1541850988107931648>",
            "warn": "<:warn:1541850991308050462>",
            "plus": "<:plus:1561659496399511612>",
            "loader": "<a:loader:1569358210937266268>"
        } 

        super().__init__(
            command_prefix=self.prefix,
            intents=intents,
            help_command=None, 
            owner_ids={1488556914605428988}
        )


    async def event_payload(self, guild: discord.Guild) -> EventPayload:
        return EventPayload(bot=self, guild=guild)

    async def setup_hook(self) -> None:
        """ Bot Globals Database """
        self.db = await BotGlobalsDatabaseAccess.connect(str(CONFIG_DB))
        self.adb = await ArchiveAccess.connect(str(ARCHIVE_DB))
        self.logging_controller = LilyLoggingController(self.db)


        """ Preconfigured CRON schedular """
        jobstores = {
            'default': SQLAlchemyJobStore(
                url=f'sqlite:///{CONFIG_DB.resolve()}',
                engine_options={'connect_args': {'timeout': 30}}
            )
        }
        self.scheduler = AsyncIOScheduler(jobstores=jobstores)
        self.scheduler.start()
        self.add_dynamic_items(AppealButton)
        self.add_dynamic_items(AppealHandleButton)


        extensions = [
            "src.commands.moderation.lily_moderation",
            "src.commands.utility",
            "src.commands.blox_fruits.lily_blox_fruits",
            "src.commands.management.lily_management",
            "src.commands.tickets.lily_ticket_tool",
            "src.commands.applications.lily_applications",
            "src.commands.leveling.lily_leveling",
            "jishaku"
        ]

        for ext in extensions:
            try:
                if ext not in self.extensions:
                    await self.load_extension(ext)
                    print(f"Loaded {ext}")
            except Exception as e:
                print(f"Load failed {ext}: {e}")

        self.modify_status.start()

        self.tree.on_error = self.on_app_command_error

    def prefix(self, bot: commands.Bot, message: discord.Message):
        if bot.user is None:
            return []

        if message.guild is None:
            return []

        if self.db is None:
            return []

        prefix = self.db.get_prefix_member(
            message.author.id,
            message.guild.id
        )

        if prefix is None:
            return self.db.get_prefix(message.guild.id)

        return prefix

        # Prefix when there is no message content intent. (Use this if necessary :)
        mention = re.escape(bot.user.mention)

        match = re.match(
            rf"^{mention}\s*",
            message.content
        )

        if match:
            return match.group(0)

        prefixes = commands.when_mentioned(bot, message)

        if (
            message.reference
            and isinstance(message.reference.resolved, discord.Message)
            and message.reference.resolved.author.id == bot.user.id
        ):
            prefixes.append("")

        return prefixes

    async def on_ready(self):
        print('Logged on as', self.user)

    async def on_guild_join(self, guild: discord.Guild):
        if self.db is not None:
            await self.db.guild_initialize(guild.id)

    @tasks.loop(minutes=60)
    async def modify_status(self):
        member_count = 0
        for guild in self.guilds:
            member_count += guild.member_count or 0

        activity = discord.Activity(
            type=discord.ActivityType.watching,
            name=f"{member_count:,} users across {len(self.guilds):,} guilds",
            timestamps={
                "start": int(time.time() * 1000)
            },
        )
        await self.change_presence(activity=activity)

    @modify_status.before_loop
    async def before_modify_status(self):
        await self.wait_until_ready()

    async def on_message(self, message: discord.Message):
        if (
            self.adb is not None
            and message.guild is not None
            and message.author != self.user
        ):
            try:
                await self.adb.record_message(
                    message_id=message.id,
                    channel_id=message.channel.id,
                    guild_id=message.guild.id,
                    author_id=message.author.id
                )
            except Exception:
                logger.exception("failed to record message %s", message.id)

        await self.process_commands(message)

    async def on_message_delete(self, message: discord.Message):
        if message.author.bot:
            return

        if message.guild is None:
            return

        assert self.db is not None
        
        webhook_url = await self.db.get_webhook(guild_id=message.guild.id, channel_type="on_message_deleted")
        if not webhook_url:
            return

        try:
            webhook = discord.Webhook.from_url(
                webhook_url,
                client=self,
            )

            reactions = sorted(message.reactions, key=lambda r: r.count, reverse=True)

            buttons: list[discord.ui.Button] = [
                discord.ui.Button(
                    style=discord.ButtonStyle.secondary,
                    emoji=reaction.emoji,
                    label=str(reaction.count),
                    disabled=True,
                )
                for reaction in reactions[:5]
            ]

            media = [
                a for a in message.attachments
                if (a.content_type or "").startswith(("image/", "video/"))
            ][:10]
            media_ids = {a.id for a in media}
            files = [a for a in message.attachments if a.id not in media_ids]

            attachment_items: list[discord.ui.Item] = []

            if media:
                attachment_items.append(
                    discord.ui.MediaGallery(
                        *(
                            discord.MediaGalleryItem(a.url, description=a.description, spoiler=a.is_spoiler())
                            for a in media
                        )
                    )
                )

            if files:
                attachment_items.append(
                    discord.ui.TextDisplay(
                        "\n".join(f"-# [{discord.utils.escape_markdown(a.filename)}]({a.url})" for a in files[:8])
                    )
                )

            children: list[discord.ui.Item] = [
                discord.ui.Section(
                    discord.ui.TextDisplay(
                        f"Message sent by {message.author.mention} deleted in <#{message.channel.id}>"
                    ),
                    discord.ui.TextDisplay("\n".join(
                        f"> {line}" for line in (message.content[:1900] or "*No text content*").splitlines()
                    )),
                    accessory=discord.ui.Thumbnail(media=message.author.display_avatar.url),
                ),
                *attachment_items,
                discord.ui.Separator(),
                discord.ui.TextDisplay(
                    f"-# {discord.utils.format_dt(discord.utils.utcnow(), 'f')} • ID: {message.id}"
                ),
            ]

            if buttons:
                children.append(discord.ui.ActionRow(*buttons))

            view = discord.ui.LayoutView().add_item(discord.ui.Container(*children))

            assert self.user is not None 
            await webhook.send(
                username=f"{self.user.name} Delete Message Update",
                avatar_url=self.user.display_avatar.url,
                view=view,
                allowed_mentions=discord.AllowedMentions.none(),
            )

        except ValueError:
            return

    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent):
        if self.adb is not None and payload.guild_id is not None:
            await self.adb.remove_messages([payload.message_id])

    async def on_raw_bulk_message_delete(self, payload: discord.RawBulkMessageDeleteEvent):
        if self.adb is not None and payload.guild_id is not None:
            await self.adb.remove_messages(list(payload.message_ids))

    async def on_command_error(self, ctx: commands.Context, error):
        if isinstance(error, commands.CheckFailure):
            await ctx.reply(embed=simple_embed(str(error), 'cross'), delete_after=5)

        elif isinstance(error, commands.CommandOnCooldown):
            await ctx.reply(embed=simple_embed(f"So fast! Try again after {error.retry_after:.1f} seconds.", 'cross'), delete_after=5)
        else:
            pass

    async def on_app_command_error(
        self,
        interaction: discord.Interaction,
        error: app_commands.AppCommandError,
    ):
        if isinstance(error, app_commands.CheckFailure):
            if interaction.response.is_done():
                await interaction.followup.send(
                    embed=simple_embed(str(error), "cross"),
                    ephemeral=True,
                )
            else:
                await interaction.response.send_message(
                    embed=simple_embed(str(error), "cross"),
                    ephemeral=True,
                )

    async def on_audit_log_entry_create(self, entry: discord.AuditLogEntry):
        await on_audit_log_entry_create(bot=self, entry=entry)

    async def send(
        self,
        ctx: commands.Context | discord.Interaction,
        **kwargs,
    ) -> discord.Message | None:
        if isinstance(ctx, commands.Context):
            return await ctx.reply(**kwargs)

        if isinstance(ctx, discord.Interaction):
            if ctx.response.is_done():
                return await ctx.followup.send(**kwargs)
            else:
                await ctx.response.send_message(**kwargs)
                try:
                    return await ctx.original_response()
                except discord.NotFound:
                    return None

        raise TypeError(f"Unsupported context type: {type(ctx)!r}")

    async def edit(
        self,
        ctx: commands.Context | discord.Interaction,
        message: discord.Message | None = None,
        **kwargs,
    ) -> discord.Message:
        if isinstance(ctx, commands.Context):
            if message is None:
                raise ValueError(
                    "Editing a prefix command reply requires the bot's reply message; "
                    "ctx.message is the invoker's message and cannot be edited by the bot."
                )
            return await message.edit(**kwargs)

        if isinstance(ctx, discord.Interaction):
            if ctx.response.is_done():
                return await ctx.edit_original_response(**kwargs)

            if ctx.message is None:
                raise ValueError(
                    "No message is attached to this interaction (slash command or modal "
                    "not opened from a component); respond or defer before editing."
                )

            await ctx.response.edit_message(**kwargs)
            return await ctx.original_response()

        raise TypeError(f"Unsupported context type: {type(ctx)!r}")

    @property
    def get_db(self) -> BotGlobalsDatabaseAccess:
        if self.db is None:
            raise RuntimeError("Database has not been initialized.")
        return self.db

    @property
    def bot_emoji(self) -> dict[str, str]:
        return self.emoji

    @property
    def bot_img(self) -> dict[str, str]:
        return self.img
from __future__ import annotations
import discord
import asyncio
import time
import re
import logging


from io import BytesIO
from src.core.utils.embeds.sLilyEmbed import simple_embed
from src.core.utils.lily_utility import *
from src.core.configs.bot_details import img
from src.core.features.permissions.lily_permissions import app_permission, permission, registered_permissions
from src.core.utils.components.sLIlyGlobalComponents import CommandInfo as CI
from src.core.utils.lily_utility import purge_messages_by_user
from src.core.utils.types.types import ChannelEnum
from zoneinfo import available_timezones, ZoneInfo, ZoneInfoNotFoundError
from src.core.database.integrations.bot_globals import BotGlobalsDatabaseAccess, LilyError
from src.core.utils.components.sLIlyGlobalComponents import RoleCustomizationModal, Avatar, LeaderboardView, CustomizeBotModal, SetPermissionModal
from src.core.visuals.cards.quote import make_quote_card
from src.core.visuals.cards.leaderboard import leaderboard_img
from discord.ext import commands, tasks
from discord import app_commands
from discord.utils import MISSING
from typing import cast, Optional, TYPE_CHECKING
from datetime import datetime, timedelta, timezone
from src.core.bot import get_instance
if TYPE_CHECKING:
    from src.lily import Lily

logger = logging.getLogger("lily")


async def _remainder(user_id: int, content: str):
        try:
            bot = get_instance()
            user = await bot.fetch_user(user_id)
            assert bot.user is not None

            view = discord.ui.LayoutView().add_item(
                discord.ui.Container(
                    discord.ui.Section(
                        discord.ui.TextDisplay(content="## Remainder\n- You asked me to remind you of this"),
                        discord.ui.TextDisplay(content=f"> {content}"),
                        accessory=discord.ui.Thumbnail(
                            media=bot.user.display_avatar.url,
                        )
                    ),
                    discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small)
                )
            )
            await user.send(view=view)
        except discord.Forbidden:
            logger.warning("Could not DM reminder to user %s: DMs closed", user_id)
            return
        except Exception:
            logger.exception("Failed to deliver reminder to user %s", user_id)


class LilyUtility(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

        self.automod_cache = {}

        self.ctx_menu = app_commands.ContextMenu(
            name="Quote",
            callback=self.quote,
        )

        self.bot.tree.add_command(self.ctx_menu)

    async def quote_generator(self, message: discord.Message):

        assert message.guild is not None
        assert isinstance(message.author, discord.Member)

        """ This only works for peoples with staff roles.  Nothing else, so we need to make sure staffs won't abuse this """
        bot_db: BotGlobalsDatabaseAccess = self.bot.db
        allowed_roles = bot_db.get_permission_roles(message.guild.id, "mute")

        author_role_ids = {role.id for role in message.author.roles}

        if not any(role_id in author_role_ids for role_id in allowed_roles):
            return
            
        if message.content.startswith(f"<@{self.bot.user.id}>") or message.content.startswith(f"<@!{self.bot.user.id}>"):
            if message.reference is None:
                return
            content = message.content.lower()
            if "quote" not in content:
                return
            
            message_ref_id = message.reference.message_id

            if message_ref_id is None:
                return
            
            replied_msg = await message.channel.fetch_message(message_ref_id)
            author: discord.Member | discord.User = replied_msg.author
            content = replied_msg.content

            """ Delete the original message if possible """
            try:
                await message.delete()
            except discord.Forbidden:
                pass

            avatar_bytes = await author.display_avatar.read()
            
            image = await asyncio.to_thread(
                make_quote_card,
                image=avatar_bytes,
                quote=content,
                author=author.display_name,
                handle=f"@{author.name}"
            )

            buffer = BytesIO()
            image.save(buffer, format="GIF")
            buffer.seek(0)

            await message.channel.send(file=discord.File(buffer, filename=f"{author.name}-quote.gif"))

    async def afk_evaluator(self, message: discord.Message):
        if message.author.bot:
            return

        if message.guild is None:
            return

        bot_db: BotGlobalsDatabaseAccess = self.bot.db

        # dict[int, AFK]
        afk_entries = await bot_db.get_afk_entries(message.guild.id)

        if message.author.id in afk_entries:
            cleared = await bot_db.afk_clear(message.author.id, message.guild.id)

            if cleared is not None:
                assert isinstance(message.author, discord.Member)

                try:
                    await message.author.edit(nick=cleared.display_name)
                except discord.Forbidden:
                    pass
                except discord.HTTPException:
                    pass

                since = (
                    discord.utils.format_dt(cleared.since, style="R")
                    if cleared.since else "earlier"
                )

                await message.reply(
                    content=f"Welcome back, {message.author.mention}! I've removed your AFK status. You were AFK Since {since}",
                    allowed_mentions=discord.AllowedMentions.none()
                )

        afk_mentions = []

        for user in message.mentions:
            if user.bot:
                continue

            if user.id in afk_entries and user.id != message.author.id:
                afk = afk_entries[user.id]
                since = f" {discord.utils.format_dt(afk.since, style='R')}" if afk.since else ""

                afk_mentions.append(
                    f"{user.mention} is AFK: {afk.reason}{since}"
                )

        if afk_mentions:
            await message.reply("\n".join(afk_mentions), allowed_mentions=discord.AllowedMentions.none())

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return
        
        if message.guild is None:
            return

        if not isinstance(message.author, discord.Member):
            return

        await self.quote_generator(message)
        await self.afk_evaluator(message)
    
    async def command_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        current = current.lower()

        return [
            app_commands.Choice(name=command.replace("_", " ").title(), value=command)
            for command in registered_permissions
            if current in command.lower()
        ][:25]

    set = app_commands.Group(
        name="set",
        description="Utility setter commands"
    )

    configure = app_commands.Group(
        name="configure",
        description="Utility configuration commands"
    )

    customize = app_commands.Group(
        name="customize",
        description="Utility customization commands"
    )

    remove = app_commands.Group(
        name="remove",
        description="Utility removal commands"
    )

    afk = app_commands.Group(
        name = "afk",
        description="Afk Utilities"
    )

    @commands.hybrid_group(name="timezone", description="Timezone utility commands", aliases=["tz"])
    async def timezone(self, ctx: commands.Context):
        if ctx.invoked_subcommand is None:
            await ctx.reply(embed=simple_embed("Please specify a timezone subcommand.", 'cross'), ephemeral=True)

    #UID UTILITY
    @commands.command(name="id")
    async def id(self, ctx: commands.Context, user: discord.Member | None = None):
        if user is None:
            await ctx.reply(str(ctx.author.id))
        else:
            await ctx.reply(str(user.id))
        
    @commands.hybrid_command(name='purge', description="Purge messages with a specified amount")
    @commands.cooldown(1, 10.0, commands.BucketType.user)
    @permission(command_name="purge")
    async def purge(
        self,
        ctx: commands.Context,
        amount: int = 0,
        member: discord.Member | None = None,
        oldest_first: bool = False,
    ):
        if amount <= 0:
            return await ctx.reply(embed=simple_embed("Specify a valid amount", 'cross'), ephemeral=True)

        if amount > 1000:
            return await ctx.reply(embed=simple_embed("You cannot purge more than 1000 messages!", 'cross'), ephemeral=True)

        if member is not None and amount > 500:
            return await ctx.reply(
                embed=simple_embed(
                    f"You cannot purge more than {500} messages from a specific member!",
                    'cross',
                ),
                ephemeral=True,
            )

        await ctx.defer()
        try:
            if member is not None:
                deleted, skipped = await purge_messages_by_user(ctx, member, limit=amount)
                text = f"Deleted {deleted} message(s) from {member.mention}."
                if skipped:
                    text += f" Skipped {skipped} channel(s) due to missing access or permissions."
                return await ctx.reply(embed=simple_embed(text))

            if not isinstance(ctx.channel, discord.TextChannel):
                return await ctx.reply(embed=simple_embed("Failed to purge", 'cross'))

            def check(msg):
                return True

            cutoff = discord.utils.utcnow() - timedelta(days=14)
            deleted = await ctx.channel.purge(
                limit=amount,
                check=check,
                bulk=True,
                after=cutoff,
                oldest_first=oldest_first,
                reason=f"Purged by {ctx.author.mention}"
            )
            await ctx.reply(embed=simple_embed(f"Deleted {len(deleted)} message(s)."))
        except discord.Forbidden:
            await ctx.reply(embed=simple_embed("I do not have permission to delete messages.", 'cross'))
        except discord.HTTPException:
            await ctx.reply(embed=simple_embed("An unknown error occurred", 'cross'))

            
    @commands.hybrid_command(name="ping")
    async def ping(self, ctx: commands.Context):
        ws_latency = round(self.bot.latency * 1000, 2)

        start = time.perf_counter()
        msg = await ctx.reply("Evaluating...")
        roundtrip = round((time.perf_counter() - start) * 1000, 2)

        await msg.edit(
            content=(
                f"WebSocket Latency: `{ws_latency}ms`\n"
                f"Roundtrip: `{roundtrip}ms`"
            )
        )

    @commands.hybrid_command(name='role', description="Assigns/Removes a specified role from the user (not case-sensitive)")
    @commands.cooldown(rate=5, per=1, type = commands.BucketType.user)
    @permission(command_name="role")
    async def role(
        self,
        ctx: commands.Context,
        user: discord.Member | None = None,
        role: discord.Role | None = None
    ):
        if ctx.guild is None:
            return await ctx.reply(
                embed=simple_embed("You can only use this command inside a guild"),
                ephemeral=True
            )

        author = ctx.author
        assert isinstance(author, discord.Member)

        if user is None or role is None:
            return await ctx.reply(
                view=CI(ctx, "Role", [
                    "role user role",
                    f"role {ctx.guild.me.mention} Moderator",
                    f"role {ctx.guild.me.mention} 1324893524184793130"
                ])
            )

        if (
            author != ctx.guild.owner
            and author != user
            and author.top_role <= user.top_role
        ):
            return await ctx.reply(
                embed=simple_embed("You cannot modify someone with equal or higher top role.", 'cross'),
                ephemeral=True
            )

        if role > author.top_role and author != ctx.guild.owner:
            return await ctx.reply(
                embed=simple_embed("You cannot assign a role that is higher than your top role.", 'cross'),
                ephemeral=True
            )

        if ctx.guild.me.top_role <= role:
            return await ctx.reply(
                embed=simple_embed("I cannot manage that role because it is above my top role.", 'cross'),
                ephemeral=True
            )

        bot_db: BotGlobalsDatabaseAccess = self.bot.db
        author_role_ids = [r.id for r in author.roles]
        allowed = bot_db.can_assign_role(ctx.guild.id, author_role_ids, role.id)

        if not allowed:
            return await ctx.reply(
                embed=simple_embed("You are not allowed to assign this role.", 'cross'),
                ephemeral=True
            )

        if role in user.roles:
            await user.remove_roles(role, reason=f"Role removed by {author}")
            return await ctx.reply(
                embed=simple_embed(f"Removed role **{role.name}** from **{user.name}**."),
                ephemeral=True
            )
        else:
            await user.add_roles(role, reason=f"Role given by {author}")
            return await ctx.reply(
                embed=simple_embed(f"Added role **{role.name}** to **{user.name}**."),
                ephemeral=True
            )

    @customize.command(name="role", description="Customize your role")
    @app_commands.checks.cooldown(1, 5.0)
    @app_commands.choices(style=[
        app_commands.Choice(name="Solid", value="solid"),
        app_commands.Choice(name="Gradient", value="gradient"),
        app_commands.Choice(name="Holographic", value="holographic"),
    ])
    @app_commands.describe(
        role="The role to customize",
        name="New role name",
        style="Color style (leave empty to keep the current one)",
        primary_color="Hex color, e.g. #ff8800",
        secondary_color="Hex color, only used with the gradient style",
        icon="PNG/JPEG role icon",
    )
    async def customize_role(
        self,
        interaction: discord.Interaction,
        role: discord.Role,
        name: str | None = None,
        style: app_commands.Choice[str] | None = None,
        primary_color: str | None = None,
        secondary_color: str | None = None,
        icon: discord.Attachment | None = None
    ):
        guild = interaction.guild
        if guild is None:
            return await interaction.response.send_message(embed=simple_embed("You need to use this command inside a guild"), ephemeral=True)

        if role >= guild.me.top_role:
            return await interaction.response.send_message(embed=simple_embed("I can't edit a role that is above me", 'cross'), ephemeral=True)

        assert isinstance(interaction.user, discord.Member)

        await interaction.response.defer(ephemeral=True)

        bot_db: BotGlobalsDatabaseAccess = self.bot.db
        valid_roles = await bot_db.get_role_mapping(interaction.user.id, guild.id)

        if role.id not in valid_roles:
            return await interaction.followup.send(embed=simple_embed("You don't have any roles mapped that you can customize", 'cross'), ephemeral=True)

        style_value = style.value if style else None

        if style_value == "holographic" and (primary_color or secondary_color):
            return await interaction.followup.send(embed=simple_embed("Holographic is a fixed preset, don't pass colors with it", 'cross'), ephemeral=True)

        if secondary_color and style_value != "gradient":
            return await interaction.followup.send(embed=simple_embed("`secondary_color` only works with the gradient style", 'cross'), ephemeral=True)

        if style_value == "gradient" and not secondary_color:
            return await interaction.followup.send(embed=simple_embed("The gradient style needs a `secondary_color`", 'cross'), ephemeral=True)

        if style_value in ("gradient", "holographic") and "ENHANCED_ROLE_COLORS" not in guild.features:
            return await interaction.followup.send(embed=simple_embed("This server doesn't support gradient or holographic roles", 'cross'), ephemeral=True)

        colours: dict[str, discord.Colour] = {}
        for label, raw in (("primary", primary_color), ("secondary", secondary_color)):
            if raw is None:
                continue
            digits = raw.strip().removeprefix("#")
            if len(digits) != 6 or any(c not in "0123456789abcdefABCDEF" for c in digits):
                return await interaction.followup.send(embed=simple_embed(f"Invalid {label} color, use a 6-digit hex like `#ff8800`", 'cross'), ephemeral=True)
            colours[label] = discord.Colour(int(digits, 16))

        parameters: dict = {}

        if name is not None:
            parameters["name"] = name

        if icon is not None:
            if "ROLE_ICONS" not in guild.features:
                return await interaction.followup.send(embed=simple_embed("This server can't use role icons", 'cross'), ephemeral=True)
            if icon.content_type not in ("image/png", "image/jpeg"):
                return await interaction.followup.send(embed=simple_embed("Role icons must be PNG or JPEG", 'cross'), ephemeral=True)
            parameters["display_icon"] = await icon.read()

        match style_value:
            case "holographic":
                parameters["colour"] = discord.Colour(11127295)
                parameters["secondary_colour"] = discord.Colour(16759788)
                parameters["tertiary_colour"] = discord.Colour(16761760)
            case "gradient":
                parameters["colour"] = colours.get("primary", role.colour)
                parameters["secondary_colour"] = colours["secondary"]
                parameters["tertiary_colour"] = None
            case "solid":
                parameters["secondary_colour"] = None
                parameters["tertiary_colour"] = None
                if "primary" in colours:
                    parameters["colour"] = colours["primary"]
            case _:
                if "primary" in colours:
                    parameters["colour"] = colours["primary"]

        if not parameters:
            return await interaction.followup.send(embed=simple_embed("Nothing to change", 'cross'), ephemeral=True)

        try:
            await role.edit(**parameters, reason=f"Role customized by {interaction.user}")
        except discord.Forbidden:
            return await interaction.followup.send(embed=simple_embed("I'm missing the Manage Roles permission", 'cross'), ephemeral=True)
        except (discord.HTTPException, ValueError) as e:
            return await interaction.followup.send(embed=simple_embed(f"Discord rejected the edit: {e}", 'cross'), ephemeral=True)

        await interaction.followup.send(embed=simple_embed("Successfully updated role!"), ephemeral=True)


    @app_permission(command_name="set_rolecustomize")
    @set.command(name="rolecustomize", description="Allows a person to customize a role without manage roles")
    async def set_role_customize(self, interaction: discord.Interaction, member: discord.Member, role: discord.Role):
        if interaction.guild is None:
            return await interaction.response.send_message(embed=simple_embed("You need to use this command inside an guild"))

        bot_db: BotGlobalsDatabaseAccess = self.bot.db
        await bot_db.add_role_mapping(
            member.id,
            interaction.guild.id,
            role.id
        )
        
        await interaction.response.send_message(embed=simple_embed(f"Successfully added customizable entry for {member.mention} with {role.mention}"), ephemeral=True)
        await member.send(f"Hey, You can now customize {role.name} (dev_id: {role.id}) in {interaction.guild.name}.  Use `/customize role` to see what happens!")

    @app_permission(command_name="remove_rolecustomize")
    @remove.command(name="rolecustomize", description="Removes a person from customizing a role without manage roles")
    async def remove_role_customize(self, interaction: discord.Interaction, member: discord.Member, role: discord.Role):
        if interaction.guild is None:
            return await interaction.response.send_message(embed=simple_embed("You need to use this command inside an guild"))
        bot_db: BotGlobalsDatabaseAccess = self.bot.db
        await bot_db.remove_role_mapping(
            member.id,
            interaction.guild.id,
            role.id
        )

        await interaction.response.send_message(embed=simple_embed(f"Successfully removed customizable entry for {role.mention} assigned to {member.mention}"), ephemeral=True)
        await member.send(f"Hey, You can no longer customize {role.name} (dev_id: {role.id}) in {interaction.guild.name}.")

    @customize.command(name='bot', description='Customize the bot for this server (visually)')
    @app_commands.checks.cooldown(1, 5.0)
    @app_permission(command_name="edit_profile", restrict=True)
    async def edit_profile(self, interaction: discord.Interaction):
        await interaction.response.send_modal(CustomizeBotModal())

    @app_commands.command(name="about", description="Know something about the bot")
    @app_commands.checks.cooldown(1, 5.0)
    async def about(self, interaction: discord.Interaction):
        embed = discord.Embed(
            title="About Me!",
            description="## Name : Lily\n- No Idea about this name to be honest.",
            color=0xFFFFFF
        )

        embed.add_field(
            name="Developers",
            value="- Shree (Lead)\n- Texio\n- Lily.cs",
            inline=False
        )

        embed.add_field(
            name="Code Maintainer",
            value="- Senior Shree.",
            inline=False
        )

        embed.add_field(
            name="Profile and Banner Information",
            value=(
                "- [Avatar (Modified)](https://x.com/marmalade_icons/status/1116802730536906755?s=20)\n"
                "- Character Source : Kaede Akamatsu (Danganronpa V3: Killing Harmony)\n"
                "- Banner Source : Custom Fan art"
            ),
            inline=False
        )

        embed.add_field(
            name="Licensing Terms",
            value="- Open Source Free to Modify/Redistribute Licensing. (Incl. Credits)",
            inline=False
        )

        embed.set_thumbnail(url=self.bot.user.display_avatar.url)

        await interaction.response.send_message(embed=embed)
    
    @app_permission(command_name="set_channel")
    @set.command(name="channel", description="Creates an embed based on JSON config and sends it to a specific channel")
    async def assign_channel(self, interaction: discord.Interaction, type: ChannelEnum, channel: discord.TextChannel):
        if interaction.guild is None:
            await interaction.response.send_message(embed=simple_embed("This command can only be used inside an guild", 'cross'))
            return

        db: BotGlobalsDatabaseAccess = self.bot.db
        await db.set_channel(interaction.guild.id, channel.id, type.value)

        await interaction.response.send_message(embed=simple_embed(f"Successfully assigned `{type.value.title()}` for {channel.mention}"))

    @set.command(name="notifiers", description="Creates a notifier (webhook) when an value updates")
    @app_commands.checks.cooldown(1, 20.0)
    @app_permission(command_name="set_notifiers")
    @app_commands.choices(type=[
        app_commands.Choice(name="Daily MS Leaderboard", value="daily_ms_leaderboard"),
        app_commands.Choice(name="Weekly MS Leaderboard", value="weekly_ms_leaderboard"),
        app_commands.Choice(name="Monthly MS Leaderboard", value="monthly_ms_leaderboard"),
        app_commands.Choice(name="Daily Messages Leaderboard", value="daily_messages_leaderboard"),
        app_commands.Choice(name="Weekly Messages Leaderboard", value="weekly_messages_leaderboard"),
        app_commands.Choice(name="Monthly Messages Leaderboard", value="monthly_messages_leaderboard"),
        app_commands.Choice(name="Quota Updates", value="quota_updates"),
        app_commands.Choice(name="Audit Role Updates", value="audit_role_updates"),
        app_commands.Choice(name="Message Deleted", value="on_message_deleted")
    ])
    async def set_notifiers(self, interaction: discord.Interaction, type: app_commands.Choice[str], channel: discord.TextChannel | None = None, webhook_url: str | None = None):
        if interaction.guild is None:
            await interaction.response.send_message(embed=simple_embed("This command can only be used inside an guild", 'cross'))
            return

        notifier_type = type.value
        db: BotGlobalsDatabaseAccess = self.bot.db

        if channel is None and webhook_url is None:
            await interaction.response.send_message(embed=simple_embed("You must provide either a channel or a webhook URL", 'cross'))
            return

        if channel is not None and webhook_url is not None:
            await interaction.response.send_message(embed=simple_embed("Provide only one of channel or webhook URL, not both", 'cross'))
            return

        if channel is not None:
            await interaction.response.defer()
            webhook = await channel.create_webhook(name="Lily Listeners")
            webhook_url = webhook.url
            await db.set_webhook(interaction.guild.id, notifier_type, webhook_url)
            await interaction.followup.send(embed=simple_embed(f"Successfully created a webhook to listen `{notifier_type}`"), ephemeral=True)
        else:
            assert webhook_url is not None
            await db.set_webhook(interaction.guild.id, notifier_type, webhook_url)
            await interaction.response.send_message(embed=simple_embed(f"Successfully assigned a webhook to listen `{notifier_type}`"), ephemeral=True)


    @app_commands.guild_only()
    @app_permission(command_name="set_permission")
    @set.command(
        name="app_permission",
        description="Allocates app_permission to a role for a command"
    )
    @app_commands.autocomplete(command=command_autocomplete)
    async def set_permission(
        self,
        interaction: discord.Interaction,
        command: str,
    ):
        assert interaction.guild is not None

        db: BotGlobalsDatabaseAccess = self.bot.db

        permission_roles = db.get_permission_roles(
            interaction.guild.id,
            command=command,
        )

        await interaction.response.send_modal(
            SetPermissionModal(
                command=command,
                allowed_roles=permission_roles,
            )
        )
        
    @app_permission(command_name="permissions")
    @app_commands.command(name="permissions", description="List out permissions that a role has")
    async def permissions(self, interaction: discord.Interaction, role: discord.Role):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=simple_embed(
                    "This command can only be used inside a guild",
                    "cross"
                )
            )
            return

        db: BotGlobalsDatabaseAccess = self.bot.db
        # Sync + cache based; takes a collection of role ids and returns set[str].
        permissions = db.get_permissions(interaction.guild.id, [role.id])

        if not permissions:
            await interaction.response.send_message(
                embed=simple_embed(
                    f"{role.mention} has no configured permissions.",
                    "cross"
                )
            )
            return

        await interaction.response.send_message(
            embed=discord.Embed(title="Permissions", description=", ".join(sorted(permissions)), color=16777215)
        )

    @app_permission(command_name="set_prefix")
    @set.command(name="prefix", description="Change prefix of the bot")
    async def set_prefix(self, interaction: discord.Interaction, prefix: str):
        if interaction.guild is None:
            await interaction.response.send_message(embed=simple_embed("This command can only be used inside an guild", 'cross'))
            return
        
        db: BotGlobalsDatabaseAccess = self.bot.db
        await db.set_prefix(interaction.guild.id, prefix)

        await interaction.response.send_message(embed=simple_embed(f"Successfully assigned **{prefix}** as prefix"))

    @app_permission(command_name="configure_role")
    @configure.command(name="role", description="Configure some attributes of the role")
    @app_commands.guild_only()
    async def configure_role(self, interaction: discord.Interaction, role: discord.Role):
        assert interaction.guild is not None
        bot_db: BotGlobalsDatabaseAccess = self.bot.db
        role_config = await bot_db.get_role_configuration(interaction.guild.id, role.id)
        await interaction.response.send_modal(RoleCustomizationModal(role.id, self.bot.db, role.name, role_config))

    @app_commands.command(name="nick", description="Set a nickname for a member")
    @app_permission(command_name="nick")
    async def set_nickname(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
        name: str
    ):
        assert interaction.guild is not None
        assert isinstance(interaction.user, discord.Member)
        assert isinstance(interaction.guild.me, discord.Member)

        error = await change_nickname(
            interaction.user,
            interaction.guild.me,
            member,
            name
        )

        if error:
            return await interaction.response.send_message(
                embed=simple_embed(error, "cross")
            )

        await interaction.response.send_message(
            embed=simple_embed(
                f"Successfully changed {member.mention}'s nickname to **{name}**."
            )
        )

    @permission(command_name="nick")
    @commands.command(name="nick", aliases=["nickname"])
    async def nick(
        self,
        ctx: commands.Context,
        member: discord.Member,
        *,
        name: str
    ):
        assert ctx.guild is not None
        assert isinstance(ctx.author, discord.Member)
        assert isinstance(ctx.guild.me, discord.Member)

        error = await change_nickname(
            ctx.author,
            ctx.guild.me,
            member,
            name
        )

        if error:
            return await ctx.reply(
                embed=simple_embed(error, "cross")
            )

        await ctx.reply(
            embed=simple_embed(
                f"Successfully changed {member.mention}'s nickname to **{name}**."
            )
        )

    async def quote(self, interaction: discord.Interaction, message: discord.Message) -> None:
        await interaction.response.defer()
        avatar_bytes = await message.author.display_avatar.read()
            
        image = await asyncio.to_thread(
            make_quote_card,
            image=avatar_bytes,
            quote=message.content,
            author=message.author.display_name,
            handle=f"@{message.author.name}"
        )

        buffer = BytesIO()
        image.save(buffer, format="PNG")
        buffer.seek(0)
        await interaction.followup.send(file=discord.File(buffer, filename="quote.png"))

    @app_commands.command(name="privacy_policy", description="Get a link to the bot's Privacy Policy")
    @app_commands.checks.cooldown(1, 5.0)
    async def privacy_policy(self, interaction: discord.Interaction):
        embed = discord.Embed(
            color=16777215,
            title="Lily Privacy Policy Notice",
            description="## __Introduction__\n- This Privacy Policy covers what data Lily collects and how it is handled. Lily only collects what is necessary to function — including Discord account identifiers, server configuration, moderation logs, and feature-specific data such as staff records, message activity counts, and ticket references. Message content is never stored, and transcript data remains within your own server. Your data is never sold or shared with third parties, and is retained only for as long as it is needed. Server owners and users have full rights to access, correct, or delete their data at any time, and any meaningful changes to this policy will be communicated in advance.\n### [VIEW OUR PRIVACY POLICY](https://ittzspsv.github.io/LilyV2/privacy)",
        )
        embed.set_footer(
                text="By using Lily, you acknowledge and agree to the data collection and usage practices described in this Privacy Policy.",
            )
        
        if interaction.guild is not None and interaction.guild.me is not None:
            embed.set_thumbnail(url=interaction.guild.me.display_avatar.url)
        
        await interaction.response.send_message(embed=embed, ephemeral=True)
        
    @permission(command_name="sync", restrict=True)
    @commands.command(name="sync")
    async def sync(self, ctx: commands.Context):
        if ctx.guild is None:
            return await ctx.send("This command can only be executed inside an guild")

        guild = discord.Object(id=ctx.guild.id)

        self.bot.tree.copy_global_to(guild=guild)

        synced = await self.bot.tree.sync(guild=guild)

        await ctx.send(
            f"Synced {len(synced)} commands to {ctx.guild.name}"
        )

    @app_commands.command(name='avatar', description='Get avatar of yourself or other member')
    async def avatar(self, interaction: discord.Interaction, member: discord.Member | None = None):
        await interaction.response.send_message(view=Avatar(member or interaction.user))

    @commands.command(name="avatar", aliases=["av"])
    async def _avatar(self, ctx: commands.Context, member: discord.Member | None):
        await ctx.reply(view=Avatar(member or ctx.author))

    @timezone.command(name="get", description="Get a timezone of a user")
    async def get_timezone(
        self,
        ctx: commands.Context,
        member: discord.Member | None = None
    ):
        db: BotGlobalsDatabaseAccess = self.bot.db

        if ctx.guild is None:
            return await ctx.reply(
                embed=simple_embed("This command can only be used inside a guild", 'cross'),
                ephemeral=True
            )

        target_member = member or await ctx.guild.fetch_member(ctx.author.id)

        # get_timezone was folded into get_member; Member carries tz helpers.
        target = await db.get_member(target_member.id, ctx.guild.id)

        if not target.timezone:
            return await ctx.reply(
                embed=simple_embed(f"**{target_member.display_name}** hasn't set their timezone yet.", 'cross'),
                ephemeral=True
            )

        if not target.has_valid_timezone:
            return await ctx.reply(
                embed=simple_embed("Invalid timezone configured", 'cross'),
                ephemeral=True
            )

        now = target.now()

        formatted_date = now.strftime("%A, %B %-d, %Y")
        formatted_time = now.strftime("%-I:%M %p")

        description = (
            f"**Timezone:** `{target.timezone}`\n"
            f"**Local time:** {formatted_time}\n"
            f"**Date:** {formatted_date}"
        )

        requester = await db.get_member(ctx.author.id, ctx.guild.id)

        if requester.has_valid_timezone:
            target_offset = now.utcoffset() or timedelta(0)
            requester_offset = requester.now().utcoffset() or timedelta(0)
            difference_hours = (target_offset - requester_offset).total_seconds() / 3600

            if difference_hours == 0:
                difference_text = "You are in the **same timezone**."
            elif difference_hours > 0:
                difference_text = f"They are **{difference_hours:g} hours ahead** of you."
            else:
                difference_text = f"They are **{abs(difference_hours):g} hours behind** you."

            description += f"\n\n**Compared to you:**\n{difference_text}"

        view = discord.ui.LayoutView().add_item(
            discord.ui.Container(
                discord.ui.Section(
                    discord.ui.TextDisplay(content=f"### {target_member.display_name}'s Timezone\n"),
                    discord.ui.TextDisplay(content=description),
                    accessory=discord.ui.Thumbnail(
                        media=target_member.display_avatar.url,
                    ),
                ),
            )
        )

        await ctx.reply(view=view, ephemeral=True)

    async def timezone_autocomplete(self, interaction: discord.Interaction, current):
            matches = [
                tz for tz in sorted(available_timezones())
                if current.lower() in tz.lower()
            ]
            return [
                app_commands.Choice(name=tz, value=tz)
                for tz in matches[:25]
            ]

    @timezone.command(name="set", description="Assign your own timezone")
    @app_commands.autocomplete(timezone=timezone_autocomplete)
    async def set_timezone(
        self,
        ctx: commands.Context,
        timezone: str
    ):
        db: BotGlobalsDatabaseAccess = self.bot.db

        if ctx.guild is None:
            return await ctx.reply(
                embed=simple_embed("This command can only be used inside a guild", 'cross'),
                ephemeral=True
            )

        try:
            ZoneInfo(timezone)
        except (ZoneInfoNotFoundError, ValueError):
            return await ctx.reply(
                embed=simple_embed(f"`{timezone}` is not a valid timezone.", 'cross'),
                ephemeral=True
            )

        # Returns the updated Member, so we can use its local clock directly.
        updated = await db.set_timezone(
            ctx.author.id,
            ctx.guild.id,
            timezone
        )

        now = updated.now()

        await ctx.reply(
            embed=simple_embed(
                f"Your timezone has been set to `{timezone}`.\n"
                f"Your local time is **{now.strftime('%A, %-I:%M %p')}**.", bold=False
            ),
            ephemeral=True
        )


    @commands.hybrid_command(
        name="myprefix",
        description="Get your bot prefix assigned to this server"
    )
    async def get_my_prefix(
        self,
        ctx: commands.Context,
        prefix: str | None = None
    ):
        if ctx.guild is None:
            await ctx.reply(
                embed=simple_embed(
                    "You can only use this command inside a guild!"
                )
            )
            return

        bot_db: BotGlobalsDatabaseAccess = self.bot.db

        if prefix is None:
            prefix = bot_db.get_prefix_member(
                ctx.author.id,
                ctx.guild.id
            )

            if prefix:
                await ctx.reply(f"Your prefix is `{prefix}`")
            else:
                await ctx.reply(
                    f"You haven't configured your prefix yet. "
                    f"Hence the default prefix for this server is "
                    f"`{bot_db.get_prefix(ctx.guild.id)}`"
                )
        else:
            stored_prefix = prefix if len(prefix) == 1 else prefix + " "

            await bot_db.set_prefix_member(
                ctx.author.id,
                ctx.guild.id,
                stored_prefix
            )

            await ctx.reply(
                embed=simple_embed(
                    f"Successfully assigned prefix `{prefix}` for you!"
                )
            )

    @permission(command_name="afk_set")
    @commands.command(name="afk", description="Set an afk status")
    async def setafk(self, ctx: commands.Context, *, reason: str = "AFK"):
        try:
            bot_db: BotGlobalsDatabaseAccess = self.bot.db

            if ctx.guild is None:
                await ctx.reply(embed=simple_embed("This command can only be used inside a guild", 'cross'))
                return

            assert isinstance(ctx.author, discord.Member)

            await bot_db.afk_set(
                ctx.author.id,
                ctx.guild.id,
                reason,
                ctx.author.display_name
            )

            if not ctx.author.display_name.startswith("[AFK] "):
                new_nick = f"[AFK] {ctx.author.display_name}"

                if len(new_nick) > 32:
                    new_nick = new_nick[:32]

                try:
                    await ctx.author.edit(nick=new_nick)
                except discord.Forbidden:
                    pass
                except discord.HTTPException:
                    pass

            await ctx.send(content=f"{ctx.author.mention} You are now AFK: {reason}", allowed_mentions=discord.AllowedMentions.none())
        except Exception:
            logger.exception("Failed to set AFK for user %s", ctx.author.id)

    @app_permission(command_name = "afk clear")
    @afk.command(name = "clear", description="Clear an AFK for an user")
    async def clear_afk(self, interaction: discord.Interaction, member: discord.Member):
        bot_db: BotGlobalsDatabaseAccess = self.bot.db

        if interaction.guild is None:
            await interaction.response.send_message(embed=simple_embed("This command can only be used inside a guild", 'cross'))
            return

        cleared = await bot_db.afk_clear(member.id, interaction.guild.id)

        if cleared is None:
            await interaction.response.send_message(
                embed=simple_embed(f"{member.display_name} is not currently AFK", 'cross')
            )
            return

        try:
            await member.edit(nick=cleared.display_name)
        except discord.Forbidden:
            pass
        except discord.HTTPException:
            pass

        await interaction.response.send_message(
            embed=simple_embed(f"Cleared AFK status for {member.display_name}")
        )

    @app_commands.command(name="profile", description="Display your profile")
    async def profile(self, interaction: discord.Interaction, member: discord.Member | None = None):
        ...

    @commands.hybrid_command(name="messages", description="View the number of messages sent by you or an user")
    async def messages(self, ctx: commands.Context, member: discord.Member | discord.User | None = None):
        db: BotGlobalsDatabaseAccess = self.bot.db
        if ctx.guild is None:
            await ctx.reply(
                ephemeral=True,
                embed=simple_embed("This command can only be executed inside a guild", 'cross')
            )
            return

        target = member if member is not None else ctx.author

        # MessageCount(daily, weekly, monthly, total, xp)
        msg_stats = await db.get_messages(ctx.guild.id, target.id)

        view = discord.ui.LayoutView().add_item(
            discord.ui.Container(
                discord.ui.Section(
                    discord.ui.TextDisplay(content=f"## {target.display_name}'s Messages"),
                    discord.ui.TextDisplay(
                        content=(
                            f"> **Today**:  {msg_stats.daily:,}\n"
                            f"> **This Week**:  {msg_stats.weekly:,}\n"
                            f"> **This Month**:  {msg_stats.monthly:,}\n"
                            f"> **Total**:  {msg_stats.total:,}"
                        )
                    ),
                    accessory=discord.ui.Thumbnail(
                        media=target.display_avatar.url,
                    ),
                ),
                discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
            )
        )

        await ctx.reply(view=view)

    @app_commands.command(name="leaderboard", description="View the message leaderboard")
    @app_commands.describe(type="Which leaderboard to view")
    @app_commands.choices(type=[
        app_commands.Choice(name="Daily", value=0),
        app_commands.Choice(name="Weekly", value=1),
        app_commands.Choice(name="Monthly", value=2),
        app_commands.Choice(name="Total", value=3),
    ])
    @app_commands.checks.cooldown(1, 20.0)
    @app_commands.guild_only()
    async def leaderboard(
        self,
        interaction: discord.Interaction,
        type: app_commands.Choice[int],
    ):
        leaderboard_type = type.value
        db: BotGlobalsDatabaseAccess = self.bot.db
        if interaction.guild is None:
            await interaction.response.send_message(
                ephemeral=True,
                embed=simple_embed("This command can only be executed inside a guild", 'cross')
            )
            return

        await interaction.response.defer()

        try:
            # Leaderboard(type, page: Page[LeaderboardEntry], target)
            results = await db.leaderboard(
                interaction.guild.id,
                leaderboard_type,
                interaction.user.id,
                page=1,
            )
        except Exception:
            logger.exception(
                "Failed to fetch leaderboard for guild_id=%s type=%s",
                interaction.guild.id,
                leaderboard_type,
            )
            await interaction.followup.send(
                embed=simple_embed("Something went wrong while fetching the leaderboard.", 'cross')
            )
            return

        top_three = results.page.items[:3]

        img_bytes = None
        if len(top_three) == 3:
            try:
                podium_members = []
                for entry in top_three:
                    _member = interaction.guild.get_member(entry.member_id) or await interaction.guild.fetch_member(entry.member_id)

                    podium_members.append({
                        "display_name": entry.name or _member.display_name,
                        "avatar_url": _member.display_avatar.url,
                        "avatar_deco_url": _member.avatar_decoration.url if _member.avatar_decoration else "",
                        "messages": f"{entry.count:,}",
                    })

                img_bytes = await leaderboard_img(tuple(podium_members))

                if img_bytes is None:
                    logger.warning(
                        "leaderboard_img returned None for guild_id=%s type=%s (avatar/deco fetch likely failed)",
                        interaction.guild.id,
                        leaderboard_type,
                    )
            except discord.NotFound:
                logger.warning(
                    "Top-3 member lookup failed (member left guild?) for guild_id=%s type=%s",
                    interaction.guild.id,
                    leaderboard_type,
                )
            except Exception:
                logger.exception(
                    "Failed to build podium image for guild_id=%s type=%s",
                    interaction.guild.id,
                    leaderboard_type,
                )

        view = LeaderboardView(
            interaction.guild.name,
            results,
            db,
            guild_id=interaction.guild.id,
            leaderboard_type=leaderboard_type,
            requester_id=interaction.user.id,
            leaderboard_img_available=img_bytes is not None
        )

        try:
            if img_bytes is not None:
                file = discord.File(BytesIO(img_bytes), filename="leaderboard.png")
                await interaction.followup.send(view=view, file=file, allowed_mentions=discord.AllowedMentions.none())
            else:
                await interaction.followup.send(view=view, allowed_mentions=discord.AllowedMentions.none())

            view.message = await interaction.original_response()
        except Exception:
            logger.exception(
                "Failed to send leaderboard message for guild_id=%s type=%s",
                interaction.guild.id,
                leaderboard_type,
            )


    @permission(command_name="remaind")
    @commands.hybrid_command(name="remind", description="Create a bot remainder which reminds you")
    async def create_remainder(self, ctx: commands.Context, duration: str, *, content: str = "A reminder"):
        try:
            bot = cast("Lily", ctx.bot)
            scheduler = bot.scheduler

            if scheduler is None:
                logger.error("Reminder command invoked but bot.scheduler is None (user=%s)", ctx.author.id)
                await ctx.reply(embed=simple_embed("Unknown error occurred while scheduling the task!"))
                return

            match = re.fullmatch(
                r'(?:(?P<days>\d+)d)?(?:(?P<hours>\d+)h)?(?:(?P<minutes>\d+)m)?(?:(?P<seconds>\d+)s)?',
                duration.strip()
            )

            if not match:
                await ctx.reply(embed=simple_embed(
                    "Couldn't parse that duration. Try something like `10m`, `2h30m`, or `1d`."
                ))
                return

            parts = {k: int(v) for k, v in match.groupdict().items() if v is not None}

            if not parts:
                await ctx.reply(embed=simple_embed(
                    "Couldn't parse that duration. Try something like `10m`, `2h30m`, or `1d`."
                ))
                return

            delta = timedelta(**parts)
            if delta.total_seconds() <= 0:
                await ctx.reply(embed=simple_embed("Duration must be greater than zero."))
                return

            run_time = datetime.now(timezone.utc) + delta
            job_id = f"remind_{ctx.author.id}_{int(run_time.timestamp())}"

            try:
                scheduler.add_job(
                    _remainder,
                    trigger="date",
                    run_date=run_time,
                    args=[ctx.author.id, content],
                    id=job_id,
                    replace_existing=True,
                    misfire_grace_time=1000
                )
            except Exception:
                logger.exception("Failed to schedule reminder job %s for user %s", job_id, ctx.author.id)
                await ctx.reply(embed=simple_embed("Something went wrong while scheduling your reminder.", 'cross'))
                return

            await ctx.send(content=(
                f"{ctx.author.mention} I Got it, I'll remind you in DMs {discord.utils.format_dt(run_time, style='R')}."
            ), ephemeral=True)

            if not ctx.interaction:
                await ctx.message.delete()
        except Exception:
            logger.exception("Failed to execute remind function")


    @permission(command_name="tag", restrict=True)
    @commands.command(name="tag", description="Expand a tag", aliases=["t"])
    async def tag(self, ctx: commands.Context, tag: str):
        bot_db: BotGlobalsDatabaseAccess = ctx.bot.db

        found = await bot_db.get_tag(tag)
        if found is None:
            suggestions = await bot_db.search_tags(tag)
            if not suggestions:
                return await ctx.send("No tag found.")
            options = ", ".join(f"`{s}`" for s in suggestions)
            return await ctx.send(f"Tag not found. Did you mean: {options}?")

        await ctx.send(found.content, allowed_mentions=discord.AllowedMentions.none())

    @permission(command_name="tag", restrict=True)
    @commands.command(name="tagnew", description="Add a new tag", aliases=["tn"])
    async def tag_add(
        self,
        ctx: commands.Context,
        tag: Optional[str] = None,
        *,
        content: Optional[str] = None,
    ):
        bot_db: BotGlobalsDatabaseAccess = ctx.bot.db

        tag = (tag or "").strip()
        if not tag:
            return await ctx.send(
                "Usage: `tagnew <name> <content>`, or reply to a message with `tagnew <name>`."
            )

        content = (content or "").strip()

        # No inline content: fall back to the replied-to message.
        if not content:
            ref = ctx.message.reference
            if ref is None or ref.message_id is None:
                return await ctx.send(
                    "Tag content cannot be empty. Provide content or reply to a message."
                )

            replied = ref.resolved
            if not isinstance(replied, discord.Message):
                try:
                    replied = await ctx.channel.fetch_message(ref.message_id)
                except discord.HTTPException:
                    return await ctx.send("I couldn't fetch the message you replied to.")

            content = replied.content.strip()
            if not content:
                return await ctx.send(
                    "The message you replied to has no text content "
                    "(attachments and embeds aren't supported)."
                )

        if len(content) > 2000:
            return await ctx.send(
                f"Tag content is too long ({len(content)}/{2000})."
            )

        # add_tag now raises LilyError when the tag already exists.
        try:
            created = await bot_db.add_tag(tag, content, ctx.author.id)
        except LilyError as e:
            return await ctx.send(str(e))
        await ctx.send(f"Tag `{created.name}` created.")

    @permission(command_name="tag", restrict=True)
    @commands.command(name="tagedit", description="Edit a new tag", aliases=["te"])
    async def tag_edit(self, ctx: commands.Context, tag: str, *, content: str):
        bot_db: BotGlobalsDatabaseAccess = ctx.bot.db

        found = await bot_db.get_tag(tag)
        if found is None:
            return await ctx.send("No tag found.")
        if found.created_by != ctx.author.id and not await ctx.bot.is_owner(ctx.author):
            return await ctx.send("You can only edit tags you created.")
        if len(content) > 2000:
            return await ctx.send(f"Tag content is too long ({len(content)}/{2000}).")

        try:
            await bot_db.update_tag(tag, content)
        except LilyError as e:
            return await ctx.send(str(e))
        await ctx.send(f"Tag `{found.name}` updated.")

    @permission(command_name="tag", restrict=True)
    @commands.command(name="tagdelete", description="Delete a tag", aliases=["td"])
    async def tag_delete(self, ctx: commands.Context, tag: str):
        bot_db: BotGlobalsDatabaseAccess = ctx.bot.db

        found = await bot_db.get_tag(tag)
        if found is None:
            return await ctx.send("No tag found.")
        if found.created_by != ctx.author.id and not await ctx.bot.is_owner(ctx.author):
            return await ctx.send("You can only delete tags you created.")

        try:
            await bot_db.delete_tag(tag)
        except LilyError as e:
            return await ctx.send(str(e))
        await ctx.send(f"Tag `{found.name}` deleted.")


    @commands.hybrid_command(name="whois", description="Get member information", aliases=["wis", "w"])
    async def whois(self, ctx: commands.Context, user: discord.Member):
        if not ctx.guild:
            await ctx.reply("This command should only be executed inside a guild")
            return

        bot_db = cast("Lily", ctx.bot).db
        assert bot_db is not None

        # get_all_permissions (async, DB) is gone; get_permissions is sync, cache based.
        lily_permissions = bot_db.get_permissions(
            ctx.guild.id,
            [role.id for role in user.roles]
        )

        formatted_permissions = ", ".join(
            permission.replace("_", " ").title()
            for permission in sorted(lily_permissions)
        ) or "None"

        discord_permissions = [
            permission.replace("_", " ").title()
            for permission, value in user.guild_permissions
            if value
        ]

        discord_permissions_text = ", ".join(discord_permissions) or "None"

        joined_at = (
            discord.utils.format_dt(user.joined_at, style="R")
            if user.joined_at else "Unknown"
        )

        embed = discord.Embed(
            color=0xFFFFFF,
            title=user.display_name,
            description=(
                f"**Joined Server:** {joined_at}\n"
            )
        )

        embed.set_author(
            name=user.name,
            icon_url=user.display_avatar.url
        )

        embed.set_thumbnail(url=user.display_avatar.url)
        embed.set_image(url=img["border"])

        embed.add_field(
            name=f"Discord Permissions",
            value=discord_permissions_text,
            inline=False
        )

        embed.add_field(
            name=f"{ctx.guild.me.name.title()}'s Permissions",
            value=formatted_permissions,
            inline=False
        )

        embed.set_footer(text="Only useful informations are shown")

        await ctx.reply(content=f"[@{user.display_name}](https://discord.com/users/{user.id})", embed=embed)

async def setup(bot):
    await bot.add_cog(LilyUtility(bot))
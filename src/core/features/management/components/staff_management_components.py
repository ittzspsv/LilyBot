from __future__ import annotations

import logging
import discord
from discord.ext import commands
from discord.utils import MISSING
import src.core.configs.bot_details as Configs
from src.core.configs.bot_details import emoji, img

from datetime import datetime,timedelta, timezone
from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from src.core.utils.embeds.sLilyEmbed import simple_embed
from ..embeds.staff_management_embed import loa_accept_embed, loa_reject_embed, infraction_embed
from src.core.database.integrations.bot_globals import BotGlobalsDatabaseAccess, LilyError
from src.core.database.integrations.models import (
    Page,
    RankUpdate,
    Staff,
    StaffCounts,
    StaffProfile,
    Strike,
    StaffQuotaHistory,
    StaffQuota
)


from typing import List, Tuple, Optional, cast, TYPE_CHECKING
from math import ceil

if TYPE_CHECKING:
    from src.lily import Lily

logger = logging.getLogger("lily")

@dataclass(slots=True)
class StaffPage:
    label: str
    emoji: str
    body: str


class StaffDataView(discord.ui.LayoutView):
    DEFAULT_PAGE = "basic"

    def __init__(
            self, 
            member: discord.Member, 
            profile: StaffProfile, 
            quota_history: List[StaffQuotaHistory]
        ) -> None:
        super().__init__(timeout=300)

        staff = profile.staff
        role_ids = profile.role_ids
        _timezone = profile.timezone

        joined = staff.joined
        join_date = "N/A"
        experience = "N/A"

        if joined:
            now = discord.utils.utcnow()
            start = joined if joined.tzinfo else joined.replace(tzinfo=timezone.utc)
            join_date = f"<t:{int(start.timestamp())}:D>"

            delta = max(now - start, timedelta(0))
            years = max(0, now.year - start.year - ((now.month, now.day) < (start.month, start.day)))

            if years:
                n, unit = years, "year"
            elif delta.days:
                n, unit = delta.days, "day"
            elif delta.seconds >= 3600:
                n, unit = delta.seconds // 3600, "hour"
            elif delta.seconds >= 60:
                n, unit = delta.seconds // 60, "minute"
            else:
                n, unit = 0, ""

            experience = (
                f"{n} {unit}{'s' if n != 1 else ''} of dedication"
                if n
                else "Less than a minute"
            )

        if staff.on_loa:
            status_display = f"{Configs.emoji['dnd']} On Leave"
        elif staff.retired:
            status_display = f"{Configs.emoji['invisible']} Retired"
        else:
            status_display = f"{Configs.emoji['online']} Active"

        current_time = self._format_local_time(_timezone)
        roles = ", ".join(f"<@&{rid}>" for rid in role_ids) if role_ids else "N/A"

        self.pages: dict[str, StaffPage] = {
            "basic": StaffPage(
                "Basic Information",
                Configs.emoji["staff"],
                f"> {Configs.emoji['staff']} **Role:** {roles}\n"
                f"> {Configs.emoji['pencil']} **Responsibilities:** {staff.responsibility or 'N/A'}",
            ),
            "timezone": StaffPage(
                "Timezone Information",
                Configs.emoji["clock"],
                f"> {Configs.emoji['clock']} **Timezone:** {_timezone or 'N/A'}\n"
                f"> {Configs.emoji['clock']} **Current Time:** {current_time}",
            ),
            "strikes": StaffPage(
                "Infractions Information",
                Configs.emoji["warn"],
                f"> {Configs.emoji['warn']} **Strike Count:** **{profile.strikes_count}**",
            ),
            "quota_history": StaffPage(
                "Quota History",
                Configs.emoji["calender"],
                "\n".join(
                    "> "
                    + (f"{Configs.emoji['checked']} Passed" if entry.passed else f"{Configs.emoji['cross']} Failed")
                    + " Quota #"
                    + str(entry.quota_id)
                    + " ("
                    + (f"<@&{entry.quota.role_id}>" if entry.quota else "Deleted")
                    + ")"
                    + (
                        " • <t:" + str(int(entry.recorded_at.timestamp())) + ":R>"
                        if entry.recorded_at
                        else ""
                    )
                    for entry in quota_history
                )
                or "> No quota history found.",
            ),
        }

        header = discord.ui.Container()
        header.add_item(
            discord.ui.Section(
                discord.ui.TextDisplay(
                    f"## [{member.display_name}'s Profile]"
                    f"(https://discord.com/users/{member.id}) `{member.name}`"
                ),
                discord.ui.TextDisplay(f"Staff member at {member.guild.name}"),
                discord.ui.TextDisplay(f"Status: **{status_display}**"),
                accessory=discord.ui.Thumbnail(media=member.display_avatar.url),
            )
        )
        self.add_item(header)

        self.details_selector = discord.ui.Select(
            placeholder="Select a section...",
            options=[
                discord.SelectOption(
                    label=page.label,
                    value=key,
                    emoji=page.emoji,
                    default=(key == self.DEFAULT_PAGE),
                )
                for key, page in self.pages.items()
            ],
        )
        self.details_selector.callback = self.details_selector_callback

        self.details_text = discord.ui.TextDisplay(self.pages[self.DEFAULT_PAGE].body)

        details = discord.ui.Container()
        details.add_item(discord.ui.ActionRow(self.details_selector))
        details.add_item(discord.ui.Separator(spacing=discord.SeparatorSpacing.small))
        details.add_item(self.details_text)
        details.add_item(discord.ui.Separator(spacing=discord.SeparatorSpacing.small))
        details.add_item(
            discord.ui.Section(
                discord.ui.TextDisplay("**Staff Since**"),
                discord.ui.TextDisplay(f"{Configs.emoji['calender']} {join_date}"),
                accessory=discord.ui.Button(label=experience, disabled=True),
            )
        )
        self.add_item(details)

    @staticmethod
    def _format_local_time(tz_name: str | None) -> str:
        if not tz_name:
            return "N/A"
        try:
            dt = datetime.now(tz=ZoneInfo(tz_name))
        except (ZoneInfoNotFoundError, ValueError):
            return "N/A"
        hour = dt.hour % 12 or 12
        meridiem = "am" if dt.hour < 12 else "pm"
        return f"{dt:%A} {dt.day} {dt:%B} {dt.year} at {hour}.{dt:%M}{meridiem}"

    async def details_selector_callback(self, interaction: discord.Interaction) -> None:
        key = self.details_selector.values[0]

        for option in self.details_selector.options:
            option.default = option.value == key

        self.details_text.content = self.pages[key].body
        await interaction.response.edit_message(view=self, allowed_mentions=discord.AllowedMentions.none())

class StaffListView(discord.ui.LayoutView):
    def __init__(
        self,
        interaction: discord.Interaction,
        role_id: int,
        staff_list_data: Page[StaffProfile],
        db: BotGlobalsDatabaseAccess,
        *,
        guild_id: int,
        per_page: int = 6,
    ):
        super().__init__(timeout=None)

        self.role_id = role_id
        self.staff_list_data = staff_list_data
        self.db = db
        self.guild_id = guild_id
        self.per_page = per_page

        self.message: discord.Message | None = None

        self.page = staff_list_data.page
        self.max_page = staff_list_data.max_page
        self.total_staff = staff_list_data.total_count
        staffs = staff_list_data.items

        assert isinstance(interaction.guild, discord.Guild)

        role = interaction.guild.get_role(role_id)
        role_icon_url = role.icon.url if role and role.icon else interaction.guild.me.display_avatar.url

        staff_sections = []

        for i, profile in enumerate(staffs):
            avatar = profile.staff.avatar_url or interaction.guild.me.display_avatar.url
            joined = profile.staff.joined
            joined_display = f"<t:{int(joined.timestamp())}:R>" if joined else "N/A"

            staff_sections.append(
                discord.ui.Section(
                    discord.ui.TextDisplay(
                        content=(
                            f"### {profile.staff.mention}\n"
                            f"- Timezone : {profile.timezone or 'Default'}\n"
                            f"- Joined : {joined_display}"
                        )
                    ),
                    accessory=discord.ui.Thumbnail(media=avatar)
                )
            )

            if i < len(staffs) - 1:
                staff_sections.append(
                    discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small)
                )

        role_section = discord.ui.Section(
            discord.ui.TextDisplay(
                content=f"## {role.name if role else 'Unknown'}\n"
                        f"- Total Staff: `{self.total_staff}`\n"
                        f"- Page: `{self.page}/{self.max_page}`"
            ),
            accessory=discord.ui.Thumbnail(media=role_icon_url)
        )

        container_items = [
            role_section,
            discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
            *staff_sections,
            self.pagination(),
        ]

        try:
            border_media = Configs.img['border']
        except KeyError:
            logger.exception("StaffListView: 'border' key missing from Configs.img")
            border_media = None

        if border_media is not None:
            container_items.append(
                discord.ui.MediaGallery(
                    discord.MediaGalleryItem(media=border_media)
                )
            )

        self.container = discord.ui.Container(*container_items)
        self.add_item(self.container)

    def pagination(self) -> discord.ui.ActionRow:
        row = discord.ui.ActionRow()

        left = discord.ui.Button(
            style=discord.ButtonStyle.secondary,
            emoji=Configs.emoji["left"],
            disabled=not self.staff_list_data.has_prev,
        )
        left.callback = self.left_paginator_callback
        row.add_item(left)

        page_indicator = discord.ui.Button(
            label=f"Page {self.page}/{self.max_page}",
            style=discord.ButtonStyle.secondary,
            disabled=True,
        )
        row.add_item(page_indicator)

        right = discord.ui.Button(
            style=discord.ButtonStyle.secondary,
            emoji=Configs.emoji["right"],
            disabled=not self.staff_list_data.has_next,
        )
        right.callback = self.right_paginator_callback
        row.add_item(right)

        return row

    async def _refresh_page(self, interaction: discord.Interaction, new_page: int) -> None:
        try:
            result = await self.db.fetch_staffs_from_rank(
                guild_id=self.guild_id,
                role_id=self.role_id,
                page_size=self.per_page,
                page=new_page,
            )

            new_view = StaffListView(
                interaction,
                self.role_id,
                result,
                self.db,
                guild_id=self.guild_id,
                per_page=self.per_page,
            )
            new_view.message = self.message
            await interaction.response.edit_message(view=new_view)
        except discord.HTTPException:
            logger.exception(
                "StaffListView._refresh_page: failed to edit message (role_id=%s, page=%s)",
                self.role_id, new_page,
            )
        except Exception:
            logger.exception(
                "StaffListView._refresh_page: unexpected error (role_id=%s, page=%s)",
                self.role_id, new_page,
            )

    async def left_paginator_callback(self, interaction: discord.Interaction) -> None:
        await self._refresh_page(interaction, self.page - 1)

    async def right_paginator_callback(self, interaction: discord.Interaction) -> None:
        await self._refresh_page(interaction, self.page + 1)

class LOAStaffsView(discord.ui.LayoutView):
    def __init__(self, interaction: discord.Interaction, staff_datas: List[Staff]):
        super().__init__()

        self.staff_datas = staff_datas
        self.interaction = interaction
        self.staff_ids = "".join(f"{staff.mention}\n" for staff in staff_datas)

        if not self.staff_ids:
            self.staff_ids = "No Staffs Returned"

        assert interaction.guild is not None
        self.container = discord.ui.Container(
            discord.ui.Section(
                discord.ui.TextDisplay(content="## LOA Staffs"),
                discord.ui.TextDisplay(content="- List all the staffs who are on leave"),
                accessory=discord.ui.Thumbnail(
                    media=(
                        interaction.guild.icon.url
                        if interaction.guild.icon
                        else interaction.guild.me.display_avatar.url
                    )
                ),
            ),
            discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
            discord.ui.TextDisplay(content=self.staff_ids),
            discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
        )

        self.add_item(self.container)

class StaffsView(discord.ui.LayoutView):
    def __init__(self, interaction: discord.Interaction | commands.Context, ranks: List[int], overall_details: StaffCounts):
        super().__init__(timeout=None)

        assert interaction.guild is not None

        self.message: Optional[discord.Message] = None
        self.roles: List[discord.Role | None] = [interaction.guild.get_role(r) for r in ranks]

        role_select_options = [
            discord.SelectOption(
                label=role.name if role is not None else "Unknown",
                value=str(role.id if role is not None else 0),
            )
            for role in self.roles
        ]

        self.roles_selector = discord.ui.Select(
            custom_id="roles_selector",
            options=role_select_options,
            placeholder="Select a staff role..."
        )

        self.loa_staffs_btn = discord.ui.Button(
            style=discord.ButtonStyle.secondary,
            label="List LOA Staffs",
        )

        self.roles_selector.callback = self.role_selector_callback
        self.loa_staffs_btn.callback = self.loa_staffs_callback

        assert isinstance(interaction.guild, discord.Guild)

        self.container_1 = discord.ui.Container(
            discord.ui.Section(
                discord.ui.TextDisplay(
                    content=(
                        "## Staff Team\n"
                        f"List of all staff members in {interaction.guild.name}\n\n"
                    )
                ),
                discord.ui.TextDisplay(
                    f"### __Overall Details__\n"
                    f"> **ON LOA** - `{overall_details.loa}`\n"
                    f"> **Active Staffs** - `{overall_details.active}`\n"
                    f"> **Total Staffs** - `{overall_details.total}`"
                ),
                accessory=discord.ui.Thumbnail(media=interaction.guild.icon.url if interaction.guild.icon else interaction.guild.me.display_avatar.url)
            ),
            discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
            discord.ui.ActionRow(self.roles_selector),
            discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
            discord.ui.Section(
                discord.ui.TextDisplay(content="### LOA Staffs"),
                discord.ui.TextDisplay(content="- Displays All Staffs who are on leave"),
                accessory=self.loa_staffs_btn
            ),
            discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small)
        )

        self.add_item(self.container_1)

    async def role_selector_callback(self, interaction: discord.Interaction):
        try:
            bot_db = cast("Lily", interaction.client).db
            assert bot_db is not None
            assert interaction.guild is not None

            selected_role_id = int(self.roles_selector.values[0])
            result = await bot_db.fetch_staffs_from_rank(
                guild_id=interaction.guild.id,
                role_id=selected_role_id,
                page_size=6,
                page=1,
            )
            view = StaffListView(
                interaction=interaction,
                role_id=selected_role_id,
                staff_list_data=result,
                db=bot_db,
                guild_id=interaction.guild.id,
            )
            await interaction.response.send_message(view=view, ephemeral=True)
        except KeyError:
            logger.exception(
                "StaffsView.role_selector_callback: role_id not found in role_users_map (value=%s)",
                self.roles_selector.values[0] if self.roles_selector.values else None,
            )
            await self._safe_error_response(interaction, "That role could not be found.")
        except discord.HTTPException:
            logger.exception("StaffsView.role_selector_callback: failed to send staff list view")
        except Exception:
            logger.exception("StaffsView.role_selector_callback: unexpected error")
            await self._safe_error_response(interaction, "Something went wrong while loading that role's staff list.")

    async def loa_staffs_callback(self, interaction: discord.Interaction):
        assert isinstance(interaction.guild, discord.Guild)
        try:
            bot_db = cast("Lily", interaction.client).db
            assert bot_db is not None
            staff_datas = await bot_db.fetch_loa_staffs(interaction.guild.id, "staff")
            view = LOAStaffsView(interaction, staff_datas)
            await interaction.response.send_message(view=view, ephemeral=True)
        except discord.HTTPException:
            logger.exception(
                "StaffsView.loa_staffs_callback: failed to send LOA staffs view (guild_id=%s)",
                interaction.guild.id,
            )
        except Exception:
            logger.exception(
                "StaffsView.loa_staffs_callback: failed to fetch/display LOA staffs (guild_id=%s)",
                interaction.guild.id,
            )
            await self._safe_error_response(interaction, "Couldn't load the LOA staff list right now.")

    async def _safe_error_response(self, interaction: discord.Interaction, message: str):
        try:
            if interaction.response.is_done():
                await interaction.followup.send(embed=simple_embed(message, 'cross'), ephemeral=True)
            else:
                await interaction.response.send_message(embed=simple_embed(message, 'cross'), ephemeral=True)
        except discord.HTTPException:
            logger.exception("StaffsView._safe_error_response: failed to notify user of error")

class LOARequestView(discord.ui.LayoutView):
    def __init__(self, bot_db: BotGlobalsDatabaseAccess, staff_id: int, guild_id: int, staff_pfp: str, reason: str, days: str) -> None:
        super().__init__(timeout=None)

        self.staff_id = staff_id
        self.reason = reason
        self.days = days
        self.bot_db = bot_db

        self.accept_button = discord.ui.Button(
            style=discord.ButtonStyle.secondary,
            emoji=Configs.emoji["checked"],
            custom_id=f"loa-accept{staff_id}{guild_id}",
        )

        self.reject_button = discord.ui.Button(
            style=discord.ButtonStyle.secondary,
            emoji=Configs.emoji["cross"],
            custom_id=f"loa-reject{staff_id}{guild_id}"
        )

        self.accept_button.callback = self.accept_button_callback
        self.reject_button.callback = self.reject_button_callback
        self.status_display = discord.ui.TextDisplay(content="Status: Pending")

        self.container = discord.ui.Container(
            discord.ui.Section(
                discord.ui.TextDisplay(content=f"### LOA Request | <@{self.staff_id}>"),
                discord.ui.TextDisplay(content=f"Reason: **{self.reason}**"),
                discord.ui.TextDisplay(content=f"Days: **{self.days}**"),
                accessory=discord.ui.Thumbnail(
                    media=staff_pfp,
                ),
            ),
            self.status_display,
            discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
            discord.ui.ActionRow(
                self.accept_button,
                self.reject_button
            ),
        )

        self.add_item(self.container)

    async def accept_button_callback(self, interaction: discord.Interaction):
        assert isinstance(interaction.guild, discord.Guild)

        if self.staff_id == interaction.user.id:
            try:
                return await interaction.response.send_message(embed=simple_embed("You cannot accept your LOA", 'cross'), ephemeral=True)
            except discord.HTTPException:
                logger.exception(
                    "LOARequestView.accept_button_callback: failed to send self-accept rejection (staff_id=%s)",
                    self.staff_id,
                )
                return

        try:
            await interaction.response.defer()
        except discord.HTTPException:
            logger.exception(
                "LOARequestView.accept_button_callback: failed to defer interaction (staff_id=%s)",
                self.staff_id,
            )
            return

        try:
            changes = await self.bot_db.add_loa(
                interaction.guild.id,
                self.staff_id,
                self.reason,
                interaction.user.id
            )
        except LilyError as e:
            await self._safe_followup(interaction, str(e), is_error=True)
            return
        except Exception:
            logger.exception(
                "LOARequestView.accept_button_callback: add_loa DB call failed (guild_id=%s, staff_id=%s)",
                interaction.guild.id, self.staff_id,
            )
            await self._safe_followup(interaction, "Failed to add LOA due to an internal error.")
            return

        """ Removing the pending from LOA """
        try:
            await self.bot_db.delete_loa_pending(self.staff_id, interaction.guild.id)
        except Exception:
            logger.exception(
                "LOARequestView.accept_button_callback: delete_loa_pending failed (staff_id=%s, guild_id=%s)",
                self.staff_id, interaction.guild.id,
            )

        staff_member: Optional[discord.Member] = interaction.guild.get_member(self.staff_id)
        if staff_member is None:
            try:
                staff_member = await interaction.guild.fetch_member(self.staff_id)
            except discord.HTTPException:
                logger.exception(
                    "LOARequestView.accept_button_callback: failed to fetch staff member (staff_id=%s, guild_id=%s)",
                    self.staff_id, interaction.guild.id,
                )
                await self._safe_followup(interaction, "Failed to fetch the staff member")
                return
            except Exception:
                logger.exception(
                    "LOARequestView.accept_button_callback: unexpected error fetching staff member (staff_id=%s)",
                    self.staff_id,
                )
                await self._safe_followup(interaction, "Failed to fetch the staff member")
                return

        current_roles = set(staff_member.roles)

        remove_roles = {
            interaction.guild.get_role(rid)
            for rid in changes.roles_to_remove
        }
        remove_roles = {r for r in remove_roles if r}

        add_roles = {
            interaction.guild.get_role(rid)
            for rid in changes.roles_to_add
        }
        add_roles = {r for r in add_roles if r}

        new_roles = (current_roles - remove_roles) | add_roles

        try:
            await staff_member.edit(
                roles=list(new_roles),
                reason="LOA assigned"
            )
        except discord.HTTPException:
            logger.exception(
                "LOARequestView.accept_button_callback: failed to edit staff member roles (staff_id=%s, guild_id=%s)",
                self.staff_id, interaction.guild.id,
            )
            await self._safe_followup(interaction, "LOA was recorded, but I couldn't update the staff member's roles. Please update them manually.")
            return

        try:
            await staff_member.send(
                embed=loa_accept_embed(interaction.user.id, interaction.guild.name)
            )
        except discord.HTTPException:
            logger.exception(
                "LOARequestView.accept_button_callback: failed to DM staff member acceptance notice (staff_id=%s)",
                self.staff_id,
            )

        await self.disable_buttons(interaction, "accept")
        await self._safe_followup(interaction, f"Successfully added LOA for {staff_member.mention}.")

    async def reject_button_callback(self, interaction: discord.Interaction):
        assert isinstance(interaction.guild, discord.Guild)

        if self.staff_id == interaction.user.id:
            try:
                return await interaction.response.send_message(embed=simple_embed("You cannot reject your LOA", 'cross'), ephemeral=True)
            except discord.HTTPException:
                logger.exception(
                    "LOARequestView.reject_button_callback: failed to send self-reject rejection (staff_id=%s)",
                    self.staff_id,
                )
                return

        try:
            await interaction.response.send_modal(LOARejectModal(self.bot_db, interaction, self, self.staff_id))
        except discord.HTTPException:
            logger.exception(
                "LOARequestView.reject_button_callback: failed to open rejection modal (staff_id=%s)",
                self.staff_id,
            )

    async def disable_buttons(self, interaction: discord.Interaction, action: str):
        self.accept_button.disabled = True
        self.reject_button.disabled = True
        actor = interaction.user.mention
        self.status_display.content = f"{'Accepted' if action == 'accept' else 'Rejected'} by {actor}"

        try:
            await interaction.edit_original_response(view=self)
        except discord.HTTPException:
            logger.exception(
                "LOARequestView.disable_buttons: failed to edit original response (staff_id=%s, action=%s)",
                self.staff_id, action,
            )

    async def _safe_followup(self, interaction: discord.Interaction, message: str, is_error: bool = False):
        try:
            await interaction.followup.send(
                embed=simple_embed(message, 'cross') if is_error else simple_embed(message),
                ephemeral=True,
            )
        except discord.HTTPException:
            logger.exception(
                "LOARequestView._safe_followup: failed to send followup (staff_id=%s)",
                self.staff_id,
            )

class LOARejectModal(discord.ui.Modal):
    reason = discord.ui.Label(
        text="Reason",
        description="Reason for rejection.",
        component=discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            max_length=4000,
            required=True
        )
    )

    def __init__(self, bot_db: BotGlobalsDatabaseAccess, view_interaction: discord.Interaction, request_view: LOARequestView, staff_id: int) -> None:
        super().__init__(title="LOA Rejection")

        self.bot_db = bot_db
        self.view_interaction: discord.Interaction = view_interaction
        self.request_view = request_view
        self.staff_id = staff_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        assert isinstance(interaction.guild, discord.Guild)
        assert isinstance(self.reason.component, discord.ui.TextInput)

        try:
            await interaction.response.defer()
        except discord.HTTPException:
            logger.exception(
                "LOARejectModal.on_submit: failed to defer interaction (staff_id=%s)",
                self.staff_id,
            )
            return

        staff_member: Optional[discord.Member] = interaction.guild.get_member(self.staff_id)
        if staff_member is None:
            try:
                staff_member = await interaction.guild.fetch_member(self.staff_id)
            except discord.HTTPException:
                logger.exception(
                    "LOARejectModal.on_submit: failed to fetch staff member (staff_id=%s, guild_id=%s)",
                    self.staff_id, interaction.guild.id,
                )
                await self._safe_followup(interaction, "Failed to fetch the staff member", is_error=True)
                return
            except Exception:
                logger.exception(
                    "LOARejectModal.on_submit: unexpected error fetching staff member (staff_id=%s)",
                    self.staff_id,
                )
                await self._safe_followup(interaction, "Failed to fetch the staff member", is_error=True)
                return

        """ Delete the pending entry from the database """
        try:
            await self.bot_db.delete_loa_pending(self.staff_id, interaction.guild.id)
        except Exception:
            logger.exception(
                "LOARejectModal.on_submit: delete_loa_pending failed (staff_id=%s, guild_id=%s)",
                self.staff_id, interaction.guild.id,
            )

        try:
            await staff_member.send(
                embed=loa_reject_embed(interaction.user.id, interaction.guild.name, self.reason.component.value)
            )
        except discord.HTTPException:
            logger.exception(
                "LOARejectModal.on_submit: failed to DM staff member rejection notice (staff_id=%s)",
                self.staff_id,
            )

        await self._safe_followup(interaction, "Successfully rejected LOA!")
        await self.request_view.disable_buttons(self.view_interaction, "reject")

    async def _safe_followup(self, interaction: discord.Interaction, message: str, is_error: bool = False):
        try:
            await interaction.followup.send(
                embed=simple_embed(message, 'cross') if is_error else simple_embed(message),
                ephemeral=True,
            )
        except discord.HTTPException:
            logger.exception(
                "LOARejectModal._safe_followup: failed to send followup (staff_id=%s)",
                self.staff_id,
            )

class LOARequestModal(discord.ui.Modal):
    dummy = discord.ui.TextDisplay("During your LOA All of your staff roles will be stripped of. You will recieve a DM if your LOA got accepted or rejected.")

    days = discord.ui.Label(
        text="Days",
        description="The number of days you need leave for (1d, 22d etc...)",
        component=discord.ui.TextInput(
            style=discord.TextStyle.short,
            max_length=5,
            required=True
        )
    )

    reason = discord.ui.Label(
        text="Reason",
        description="Reason for your leave.",
        component=discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            max_length=4000,
            required=True
        )
    )

    def __init__(self, bot_db: BotGlobalsDatabaseAccess) -> None:
        super().__init__(title="LOA Request")

        self.bot_db = bot_db

    async def on_submit(self, interaction: discord.Interaction) -> None:
        """ Here Let's send an LOA view and then send in an component in loa_request channel """

        assert isinstance(self.days.component, discord.ui.TextInput)
        assert isinstance(self.reason.component, discord.ui.TextInput)
        assert isinstance(interaction.guild, discord.Guild)

        try:
            await interaction.response.defer()
        except discord.HTTPException:
            logger.exception(
                "LOARequestModal.on_submit: failed to defer interaction (user_id=%s)",
                interaction.user.id,
            )
            return

        """ Check if the user already has an LOA requested.   """
        try:
            pending = await self.bot_db.get_loa_pending(interaction.user.id, interaction.guild.id)
        except Exception:
            logger.exception(
                "LOARequestModal.on_submit: get_loa_pending DB call failed (user_id=%s, guild_id=%s)",
                interaction.user.id, interaction.guild.id,
            )
            await self._safe_followup(interaction, "Something went wrong while checking your existing LOA status.", is_error=True)
            return

        if pending is not None:
            return await self._safe_followup(interaction, f"You already have requested an LOA with reason {pending.reason}", is_error=True)

        """ Send the message to the LOA channel """
        try:
            loa_channel_id = self.bot_db.get_channel(interaction.guild.id, "loa_request")
        except Exception:
            logger.exception(
                "LOARequestModal.on_submit: get_channel lookup failed (guild_id=%s)",
                interaction.guild.id,
            )
            await self._safe_followup(interaction, "Couldn't look up the LOA requests channel configuration.", is_error=True)
            return

        if loa_channel_id is None:
            return await self._safe_followup(interaction, "LOA requests channel has not been configured on this server!", is_error=True)

        loa_channel = interaction.guild.get_channel(loa_channel_id)
        if loa_channel is None:
            try:
                loa_channel = await interaction.guild.fetch_channel(loa_channel_id)
            except discord.HTTPException:
                logger.exception(
                    "LOARequestModal.on_submit: failed to fetch LOA requests channel (channel_id=%s, guild_id=%s)",
                    loa_channel_id, interaction.guild.id,
                )
                return await self._safe_followup(interaction, "I cannot fetch LOA requests channel", is_error=True)

        if not isinstance(loa_channel, discord.TextChannel):
            return await self._safe_followup(interaction, "LOA Channel configured must be a text channel", is_error=True)

        try:
            message = await loa_channel.send(
                view=LOARequestView(
                    self.bot_db,
                    interaction.user.id,
                    interaction.guild.id,
                    interaction.user.display_avatar.url,
                    self.reason.component.value,
                    self.days.component.value,
                )
            )
        except discord.HTTPException:
            logger.exception(
                "LOARequestModal.on_submit: failed to send LOA request view to channel (channel_id=%s, user_id=%s)",
                loa_channel.id, interaction.user.id,
            )
            await self._safe_followup(interaction, "Failed to post your LOA request. Please try again later.", is_error=True)
            return

        try:
            await self.bot_db.add_loa_pending(
                interaction.user.id,
                interaction.guild.id,
                message.id,
                self.reason.component.value,
                self.days.component.value
            )
        except Exception:
            logger.exception(
                "LOARequestModal.on_submit: add_loa_pending DB call failed (user_id=%s, guild_id=%s, message_id=%s)",
                interaction.user.id, interaction.guild.id, message.id,
            )
            await self._safe_followup(interaction, "Your LOA request was posted, but saving it failed. Please contact staff.", is_error=True)
            return

        await self._safe_followup(interaction, "Successfully requested LOA for you!")

    async def _safe_followup(self, interaction: discord.Interaction, message: str, is_error: bool = False):
        try:
            await interaction.followup.send(
                embed=simple_embed(message, 'cross') if is_error else simple_embed(message),
                ephemeral=True,
            )
        except discord.HTTPException:
            logger.exception(
                "LOARequestModal._safe_followup: failed to send followup (user_id=%s)",
                interaction.user.id,
            )

class RankConfigureModal(discord.ui.Modal):

    def __init__(
        self,
        db: BotGlobalsDatabaseAccess,
        roles: List[int]
    ) -> None:
        super().__init__(title="Rank Configuration")

        self.bot_db = db
        default_values = []

        for role in roles:
            default_values.append(
                discord.SelectDefaultValue(
                    id=role,
                    type=discord.SelectDefaultValueType.role
                )
            )

        self.text = discord.ui.TextDisplay(
            "Select your ranks, Ranks are decided based on your role hierarchy!. "
            "Also All of the previously configured ranks will be cleared"
        )

        self.rank_display = discord.ui.TextDisplay(
            content=(
                "Current Rank Hierarchy of this server is\n"
                + "\n".join(f"<@&{role}>" for role in roles)
            )
        )

        self.rank_roles = discord.ui.Label(
            text="Rank Roles",
            description="Select your rank roles",
            component=discord.ui.RoleSelect(
                min_values=1,
                max_values=25,
                default_values=default_values
            )
        )

        self.add_item(self.text)
        self.add_item(self.rank_display)
        self.add_item(self.rank_roles)

    async def on_submit(
        self,
        interaction: discord.Interaction
    ) -> None:

        if interaction.guild is None:
            try:
                await interaction.response.send_message("This command can only be executed inside an guild", ephemeral=True)
            except discord.HTTPException:
                logger.exception("RankConfigureModal.on_submit: failed to send guild-only rejection message")
            return

        assert isinstance(self.rank_roles.component, discord.ui.RoleSelect)

        ranks = {
            role.id: role.position
            for role in self.rank_roles.component.values
        }

        try:
            await self.bot_db.rank_setup(
                guild_id=interaction.guild.id,
                role_id=ranks
            )
        except Exception:
            logger.exception(
                "RankConfigureModal.on_submit: rank_setup DB call failed (guild_id=%s, ranks=%s)",
                interaction.guild.id, ranks,
            )
            try:
                await interaction.response.send_message(
                    embed=simple_embed("Failed to save rank configuration due to an internal error.", 'cross'),
                    ephemeral=True
                )
            except discord.HTTPException:
                logger.exception("RankConfigureModal.on_submit: failed to send failure notice")
            return

        try:
            await interaction.response.send_message(
                embed=simple_embed(f"Configured {len(ranks)} staff ranks."),
                ephemeral=True
            )
        except discord.HTTPException:
            logger.exception(
                "RankConfigureModal.on_submit: failed to send success message (guild_id=%s)",
                interaction.guild.id,
            )

class StrikesListView(discord.ui.LayoutView):
    def __init__(
        self,
        user: Tuple[str, str],
        strikes_list_data: Page[Strike],
        db: BotGlobalsDatabaseAccess,
        *,
        guild_id: int,
        staff_id: int,
        elevated: bool
    ) -> None:
        super().__init__(timeout=None)

        self.user = user
        self.strikes_list_data = strikes_list_data
        self.db = db

        self.guild_id = guild_id
        self.staff_id = staff_id
        self.elevated = elevated

        self.channel = None
        self.message: discord.Message | None = None

        self.page = strikes_list_data.page
        self.max_page = strikes_list_data.max_page
        self.total_count = strikes_list_data.total_count
        page_strikes = strikes_list_data.items

        strike_info = discord.ui.Container(
            discord.ui.Section(
                discord.ui.TextDisplay(content=f"# {user[0]}'s Strike List"),
                discord.ui.TextDisplay(content=f"### Total Strikes\n- {self.total_count}"),
                accessory=discord.ui.Thumbnail(
                    media=user[1],
                ),
            ),
        )

        self.back_button = discord.ui.Button(
            style=discord.ButtonStyle.secondary,
            label="Back"
        )

        self.back_button.callback = self.back_button_callback

        strikes: List[discord.ui.Item] = []

        for strike in page_strikes:
            expired = strike.is_expired()
            type: str = strike.type or "Unknown"

            info_button: discord.ui.Button = discord.ui.Button(
                style=discord.ButtonStyle.danger if expired else discord.ButtonStyle.secondary,
                emoji=Configs.emoji["paper_clip"],
                custom_id=str(strike.id),
            )
            info_button.callback = self.strike_info_callback

            status_marker = f"{Configs.emoji['clock']} Expired\n" if expired else ""
            heading = f"### {Configs.emoji['pin']} {type.title()} #{strike.id}"
            if expired:
                heading = f"### ~~{Configs.emoji['pin']} {type.title()} #{strike.id}~~"

            manager = f"<@{strike.issued_by_id}>" if self.elevated else "Hidden"

            strikes.append(
                discord.ui.Section(
                    discord.ui.TextDisplay(
                        content=(
                            f"{heading}\n"
                            f"{status_marker}"
                            f"> {Configs.emoji['shield']} Management: {manager}\n"
                            f"> {Configs.emoji['pencil']} Reason: {strike.reason}"
                        )
                    ),
                    accessory=info_button,
                )
            )

        strikes_list = discord.ui.Container(
            discord.ui.TextDisplay(content="# Strike's Overview"),
            discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
            *strikes,
        )

        self.add_item(strike_info)
        self.add_item(strikes_list)
        self.add_item(self.pagination())

    def pagination(self) -> discord.ui.ActionRow:
        row = discord.ui.ActionRow()

        prev_button: discord.ui.Button = discord.ui.Button(
            style=discord.ButtonStyle.secondary,
            emoji=Configs.emoji["left"],
            disabled=not self.strikes_list_data.has_prev,
        )
        prev_button.callback = self.previous_button_callback
        row.add_item(prev_button)

        page_indicator: discord.ui.Button = discord.ui.Button(
            label=f"Page {self.page}/{self.max_page}",
            style=discord.ButtonStyle.secondary,
            disabled=True,
        )
        row.add_item(page_indicator)

        next_button: discord.ui.Button = discord.ui.Button(
            style=discord.ButtonStyle.secondary,
            emoji=Configs.emoji["right"],
            disabled=not self.strikes_list_data.has_next,
        )
        next_button.callback = self.next_button_callback
        row.add_item(next_button)

        return row

    async def _refresh_page(self, interaction: discord.Interaction, new_page: int) -> None:
        try:
            result = await self.db.fetch_staff_strikes(
                staff_id=self.staff_id,
                guild_id=self.guild_id,
                page=new_page,
            )

            new_view = StrikesListView(
                self.user,
                result,
                self.db,
                guild_id=self.guild_id,
                staff_id=self.staff_id,
                elevated=self.elevated
            )
            new_view.message = self.message
            await interaction.response.edit_message(view=new_view, allowed_mentions=discord.AllowedMentions.none())
        except Exception:
            logger.exception(
                "Failed to refresh strikes list page=%s for guild_id=%s staff_id=%s",
                new_page,
                self.guild_id,
                self.staff_id,
            )
            if not interaction.response.is_done():
                await interaction.response.send_message(embed=simple_embed("Something went wrong while changing pages.", 'cross'), ephemeral=True)
            else:
                await interaction.followup.send(embed=simple_embed("Something went wrong while changing pages.", 'cross'), ephemeral=True)

    async def refresh(self) -> None:
        if self.message is None:
            logger.warning("StrikesListView.refresh called with no stored message (guild_id=%s)", self.guild_id)
            return

        try:
            result = await self.db.fetch_staff_strikes(
                staff_id=self.staff_id,
                guild_id=self.guild_id,
                page=self.page,
            )

            new_view = StrikesListView(
                self.user,
                result,
                self.db,
                guild_id=self.guild_id,
                staff_id=self.staff_id,
                elevated=self.elevated
            )
            new_view.message = self.message

            await self.message.edit(view=new_view, allowed_mentions=discord.AllowedMentions.none())
        except (discord.NotFound, discord.HTTPException):
            logger.exception(
                "Failed to refresh strikes list (guild_id=%s staff_id=%s) — message likely expired",
                self.guild_id,
                self.staff_id,
            )

    async def back_button_callback(self, interaction: discord.Interaction):
        await self._refresh_page(
            interaction,
            self.page
        )

    async def previous_button_callback(self, interaction: discord.Interaction) -> None:
        await self._refresh_page(interaction, self.page - 1)

    async def next_button_callback(self, interaction: discord.Interaction) -> None:
        await self._refresh_page(interaction, self.page + 1)

    async def strike_info_callback(self, interaction: discord.Interaction) -> None:
        strike_id = interaction.custom_id
        if strike_id is None:
            return
        assert interaction.guild is not None
        strike = await self.db.get_strike(int(strike_id), interaction.guild.id)
        if strike is None:
            await interaction.response.send_message(embed=simple_embed("Strike not found.", 'cross'), ephemeral=True)
            return

        issued_by = f"<@{strike.issued_by_id}>" if self.elevated else "Hidden"
        reason = strike.reason or "No reason provided"

        issued_at = strike.issued_at
        date = f"<t:{int(issued_at.timestamp())}:R>" if issued_at else "Unknown"

        is_expired = strike.is_expired()
        expires_at = strike.expires_at

        if expires_at is None:
            expiry = "Never"
        elif is_expired:
            expiry = f"<t:{int(expires_at.timestamp())}:R> (Expired)"
        else:
            expiry = f"<t:{int(expires_at.timestamp())}:R>"

        strike_type = strike.type or "Standard"
        title_prefix = "~~" if is_expired else ""
        title_suffix = "~~ (Expired)" if is_expired else ""

        view = discord.ui.LayoutView(timeout=None).add_item(
            discord.ui.Container(
                discord.ui.Section(
                    discord.ui.TextDisplay(f"## {title_prefix}{Configs.emoji['pin']} {strike_type.title()} | {strike.id}{title_suffix}"),
                    discord.ui.TextDisplay(
                        f"> {Configs.emoji['staff']} Issued by: {issued_by}\n"
                        f"> {Configs.emoji['calender']} Issued On: {date}\n"
                        f"> {Configs.emoji['clock']} Expires: {expiry}\n"
                        f"> {Configs.emoji['pencil']} Reason: {reason}"
                    ),
                    accessory=self.back_button
                )
            )
        )

        await interaction.response.edit_message(
            view=view
        )

class QuotaEvaluator(discord.ui.LayoutView):
    def __init__(self) -> None:
        super().__init__(timeout=360)

class RankUpdateList(discord.ui.LayoutView):
    def __init__(
        self,
        rank_result: Page[RankUpdate],
        *,
        thumbnail_url: str,
        staff_id: int | None = None,
        updated_by: int | None = None,
        update_type: str | None = None,
    ) -> None:
        super().__init__(timeout=None)

        self.page: int = rank_result.page
        self.max_page: int = rank_result.max_page
        self.total_count: int = rank_result.total_count

        self.staff_id = staff_id
        self.updated_by = updated_by
        self.update_type = update_type

        self.pending_staff_id = staff_id
        self.pending_updated_by = updated_by
        self.pending_update_type = update_type

        REASON_MAX = 300
        _TYPE_DISPLAY = {"promotion": "Promoted", "demotion": "Demoted"}

        entries: list[discord.ui.TextDisplay | discord.ui.Separator] = []
        for index, result in enumerate(rank_result.items):
            if index:
                entries.append(
                    discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small)
                )

            old_role = f"<@&{result.old_role_id}>" if result.old_role_id else "*None*"
            new_role = f"<@&{result.new_role_id}>" if result.new_role_id else "*None*"

            reason = discord.utils.escape_markdown(" ".join((result.reason or "").split()))
            if not reason:
                reason = "*No reason provided*"
            elif len(reason) > REASON_MAX:
                reason = reason[: REASON_MAX - 1] + "…"

            occurred_at = result.occurred_at
            timestamp = f"<t:{int(occurred_at.timestamp())}:f>" if occurred_at else "Unknown"

            entries.append(
                discord.ui.TextDisplay(
                    content=(
                        f"### <@{result.updated_by}> {_TYPE_DISPLAY.get(result.update_type, 'Rank Update')} <@{result.staff_id}>\n"
                        f"- Role: {old_role} → {new_role}\n"
                        f"- {emoji['clock']} Timestamp: {timestamp}\n"
                        f"- Reason: {reason}"
                    )
                )
            )

        if not entries:
            entries.append(
                discord.ui.TextDisplay(content="*No rank updates match the current filters.*")
            )

        self.prev_button = discord.ui.Button(
            style=discord.ButtonStyle.secondary,
            emoji=emoji["left"],
            disabled=not rank_result.has_prev,
        )
        self.prev_button.callback = self.on_prev

        self.page_indicator = discord.ui.Button(
            style=discord.ButtonStyle.secondary,
            label=f"{self.page} / {self.max_page}",
            disabled=True,
        )

        self.next_button = discord.ui.Button(
            style=discord.ButtonStyle.secondary,
            emoji=emoji["right"],
            disabled=not rank_result.has_next,
        )
        self.next_button.callback = self.on_next

        self.container = discord.ui.Container(
            discord.ui.Section(
                discord.ui.TextDisplay(content="## Rank Update History"),
                discord.ui.TextDisplay(content="- Displaying all rank updates recorded on this server."),
                discord.ui.TextDisplay(content=f"- Total Updates: {self.total_count}"),
                accessory=discord.ui.Thumbnail(media=thumbnail_url),
            ),
            discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
            *entries,
            discord.ui.ActionRow(self.prev_button, self.page_indicator, self.next_button),
        )

        self.staff_select = discord.ui.UserSelect(
            placeholder="Filter based on Staff Member",
            min_values=0,
            max_values=1,
            default_values=(
                [discord.SelectDefaultValue(id=staff_id, type=discord.SelectDefaultValueType.user)]
                if staff_id is not None
                else []
            ),
        )
        self.staff_select.callback = self.on_staff_select

        self.updated_by_select = discord.ui.UserSelect(
            placeholder="Filter based on Updated By",
            min_values=0,
            max_values=1,
            default_values=(
                [discord.SelectDefaultValue(id=updated_by, type=discord.SelectDefaultValueType.user)]
                if updated_by is not None
                else []
            ),
        )
        self.updated_by_select.callback = self.on_updated_by_select

        self.type_select = discord.ui.Select(
            placeholder="Filter based on Update Type",
            min_values=1,
            max_values=1,
            options=[
                discord.SelectOption(label="All Types", value="__all__", default=update_type is None),
                discord.SelectOption(label="Promotion", value="promotion", default=update_type == "promotion"),
                discord.SelectOption(label="Demotion", value="demotion", default=update_type == "demotion"),
            ],
        )
        self.type_select.callback = self.on_type_select

        self.apply_filter_btn = discord.ui.Button(
            style=discord.ButtonStyle.secondary,
            label="Apply Filter",
        )
        self.apply_filter_btn.callback = self.on_apply_filter

        self.filter_container = discord.ui.Container(
            discord.ui.TextDisplay(content="### Rank Update Filters"),
            discord.ui.ActionRow(self.staff_select),
            discord.ui.ActionRow(self.updated_by_select),
            discord.ui.ActionRow(self.type_select),
            discord.ui.ActionRow(self.apply_filter_btn),
        )

        self.add_item(self.container)
        self.add_item(self.filter_container)

    async def on_prev(self, interaction: discord.Interaction) -> None:
        await self.refresh(
            interaction,
            page=self.page - 1,
            staff_id=self.staff_id,
            updated_by=self.updated_by,
            update_type=self.update_type,
        )

    async def on_next(self, interaction: discord.Interaction) -> None:
        await self.refresh(
            interaction,
            page=self.page + 1,
            staff_id=self.staff_id,
            updated_by=self.updated_by,
            update_type=self.update_type,
        )

    async def on_staff_select(self, interaction: discord.Interaction) -> None:
        values = self.staff_select.values
        self.pending_staff_id = values[0].id if values else None
        await interaction.response.defer()

    async def on_updated_by_select(self, interaction: discord.Interaction) -> None:
        values = self.updated_by_select.values
        self.pending_updated_by = values[0].id if values else None
        await interaction.response.defer()

    async def on_type_select(self, interaction: discord.Interaction) -> None:
        chosen = self.type_select.values[0]
        self.pending_update_type = None if chosen == "__all__" else chosen
        await interaction.response.defer()

    async def on_apply_filter(self, interaction: discord.Interaction) -> None:
        await self.refresh(
            interaction,
            page=1,
            staff_id=self.pending_staff_id,
            updated_by=self.pending_updated_by,
            update_type=self.pending_update_type,
        )

    async def refresh(
        self,
        interaction: discord.Interaction,
        *,
        page: int,
        staff_id: int | None,
        updated_by: int | None,
        update_type: str | None,
    ) -> None:
        bot_db = cast("Lily", interaction.client).db
        assert bot_db is not None
        assert interaction.guild is not None

        try:
            rank_result = await bot_db.get_rank_updates(
                interaction.guild.id,
                staff_id=staff_id,
                updated_by=updated_by,
                update_type=update_type,
                page=page,
                page_size=3,
            )
        except Exception:
            logger.exception(
                "RankUpdateList.refresh: get_rank_updates failed for guild %s (page %s)",
                interaction.guild.id, page
            )
            await interaction.response.send_message(
                embed=simple_embed("Failed to refresh rank update history due to a database error!", 'cross'),
                ephemeral=True,
            )
            return

        new_view = RankUpdateList(
            rank_result,
            thumbnail_url=(
                interaction.guild.icon.url
                if interaction.guild.icon
                else interaction.guild.me.display_avatar.url
            ),
            staff_id=staff_id,
            updated_by=updated_by,
            update_type=update_type,
        )

        try:
            await interaction.response.edit_message(view=new_view, allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            logger.exception(
                "RankUpdateList.refresh: failed to edit message with refreshed rank updates for guild %s",
                interaction.guild.id
            )

class QuotaModal(discord.ui.Modal):
    def __init__(self, view: QuotaView, title: str, quota: StaffQuota | None = None) -> None:
        super().__init__(title=title)
        self.view = view

        self.min_msg: discord.ui.TextInput = discord.ui.TextInput(
            default=str(quota.min_msg or 0) if quota else "0", max_length=9
        )
        self.min_ms: discord.ui.TextInput = discord.ui.TextInput(
            default=str(quota.min_ms or 0) if quota else "0", max_length=9
        )

        current = (quota.check_by if quota else None) or "7d"
        self.check_by: discord.ui.Select = discord.ui.Select(
            options=[
                discord.SelectOption(label=label, value=value, default=value == current)
                for value, label in QuotaList.PERIODS.items()
            ]
        )

    async def numbers(self, interaction: discord.Interaction) -> tuple[int, int] | None:
        try:
            return int(self.min_msg.value), int(self.min_ms.value)
        except ValueError:
            await interaction.response.send_message(
                embed=simple_embed("Minimum values must be whole numbers.", "cross"), ephemeral=True
            )
            return None

class AddQuotaModal(QuotaModal):
    def __init__(self, view: QuotaList) -> None:
        super().__init__(view, "Add Quota")

        self.role_select: discord.ui.RoleSelect = discord.ui.RoleSelect(min_values=1, max_values=1)

        self.add_item(
            discord.ui.Label(
                text="Role",
                description="Select the staff role this quota applies to.",
                component=self.role_select
            )
        )
        self.add_item(
            discord.ui.Label(
                text="Minimum Messages",
                description="Minimum number of messages required to pass the quota.",
                component=self.min_msg
            )
        )
        self.add_item(
            discord.ui.Label(
                text="Minimum Mod Stats",
                description="Minimum moderation actions required to pass the quota.",
                component=self.min_ms
            )
        )
        self.add_item(
            discord.ui.Label(
                text="Check",
                description="Select the period over which staff activity is evaluated.",
                component=self.check_by
            )
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if (values := await self.numbers(interaction)) is None:
            return

        bot_db = cast("Lily", interaction.client).db
        assert bot_db is not None

        try:
            quota = await bot_db.add_staff_quota(
                self.view.guild_id,
                self.role_select.values[0].id,
                *values,
                self.check_by.values[0],
            )
        except LilyError as e:
            await interaction.response.send_message(embed=simple_embed(str(e), "cross"), ephemeral=True)
            return

        await interaction.response.edit_message(
            view=QuotaDetail(self.view.guild_id, self.view.interactor, quota),
            allowed_mentions=discord.AllowedMentions.none(),
        )

class EditQuotaModal(QuotaModal):
    def __init__(self, view: QuotaDetail, quota: StaffQuota) -> None:
        super().__init__(view, f"Edit Quota #{quota.id}", quota)
        self.quota = quota

        self.passed: discord.ui.TextInput = discord.ui.TextInput(
            default=quota.on_quota_passed, required=False, style=discord.TextStyle.short
        )
        self.failed: discord.ui.TextInput = discord.ui.TextInput(
            default=quota.on_quota_failed, required=False, style=discord.TextStyle.short
        )

        self.add_item(discord.ui.Label(
            text="Minimum Messages",
            description="Minimum number of messages required to pass the quota.",
            component=self.min_msg
        ))
        self.add_item(discord.ui.Label(
            text="Minimum Mod Stats",
            description="Minimum moderation actions required to pass the quota.",
            component=self.min_ms
        ))
        self.add_item(discord.ui.Label(
            text="Check",
            description="Time period used to evaluate staff activity.",
            component=self.check_by
        ))
        self.add_item(discord.ui.Label(
            text="On Quota Passed",
            description="Action to perform when the staff member meets the quota.",
            component=self.passed
        ))
        self.add_item(discord.ui.Label(
            text="On Quota Failed",
            description="Action to perform when the staff member fails to meet the quota.",
            component=self.failed
        ))

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if (values := await self.numbers(interaction)) is None:
            return

        bot_db = cast("Lily", interaction.client).db
        assert bot_db is not None

        try:
            await bot_db.edit_staff_quota(
                self.view.guild_id,
                self.quota.id,
                min_msg=values[0],
                min_ms=values[1],
                check_by=self.check_by.values[0],
                on_quota_passed=self.passed.value or None,
                on_quota_failed=self.failed.value or None,
            )
        except LilyError as e:
            await interaction.response.send_message(embed=simple_embed(str(e), "cross"), ephemeral=True)
            return


class EditQuotaChannels(discord.ui.Modal):
    def __init__(self, view: QuotaList) -> None:
        super().__init__(title="Quota Channels")
        self.view = view

        self.channels: discord.ui.ChannelSelect = discord.ui.ChannelSelect(
            channel_types=[
                discord.ChannelType.text,
                discord.ChannelType.public_thread,
                discord.ChannelType.private_thread,
                discord.ChannelType.forum,
            ],
            default_values=[discord.Object(id=c, type=discord.abc.GuildChannel) for c in view.quota_channels],
            min_values=1,
            max_values=25,
            required=True,
        )

        self.add_item(
            discord.ui.Label(
                text="Quota Channels",
                description="Select the channels where staff messages will count towards the quota.",
                component=self.channels,
            )
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        assert interaction.guild is not None

        bot_db = cast("Lily", interaction.client).db
        assert bot_db is not None

        channel_ids = [c.id for c in self.channels.values]

        await bot_db.remove_channel(channel_type="valid_channel", guild_id=interaction.guild.id)
        for channel_id in channel_ids:
            await bot_db.set_channel(interaction.guild.id, channel_id, "valid_channel")

        await interaction.response.edit_message(
            view=QuotaList(self.view.guild_id, self.view.interactor, self.view.quotas, channel_ids, self.view.page),
            allowed_mentions=discord.AllowedMentions.none(),
        )


class QuotaView(discord.ui.LayoutView):
    def __init__(self, guild_id: int, interactor: int) -> None:
        super().__init__(timeout=None)
        self.guild_id = guild_id
        self.interactor = interactor

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.interactor:
            return True
        await interaction.response.send_message(
            embed=simple_embed("Access denied", "cross"), ephemeral=True
        )
        return False

class QuotaList(QuotaView):
    PAGE_SIZE = 3
    PERIODS = {"1d": "Daily", "7d": "Weekly", "30d": "Monthly"}

    def __init__(self, guild_id: int, interactor: int, quotas: list[StaffQuota], quota_channels: list[int],page: int = 1) -> None:
        super().__init__(guild_id, interactor)

        self.quotas = quotas
        self.max_page = max(1, ceil(len(quotas) / self.PAGE_SIZE))
        self.page = min(max(1, page), self.max_page)
        self.quota_channels = quota_channels

        edit_channels = discord.ui.Button(label="Edit", emoji=emoji["paper_clip"])
        edit_channels.callback = self._edit_channels_callback

        start = (self.page - 1) * self.PAGE_SIZE
        container = discord.ui.Container(
            discord.ui.TextDisplay(content="## Staff Quotas"),
            discord.ui.TextDisplay(content=f"Total Quotas: `{len(quotas)}`"),
            discord.ui.Section(
                discord.ui.TextDisplay(
                    content=(
                        "### Quota Messages evaluated on:\n"
                        + (
                            "\n".join(f"<#{channel_id}>" for channel_id in self.quota_channels)
                            if self.quota_channels
                            else "No channels assigned."
                        )
                    )
                ),
                accessory=edit_channels,
            ),
            discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
        )

        if not quotas:
            container.add_item(discord.ui.TextDisplay(content="*No quotas configured yet.*"))

        for quota in quotas[start:start + self.PAGE_SIZE]:
            manage = discord.ui.Button(emoji=emoji["paper_clip"], custom_id=str(quota.id))
            manage.callback = self._manage_callback
            container.add_item(
                discord.ui.Section(
                    discord.ui.TextDisplay(
                        content=(
                            f"### {emoji["pin"]}Quota #{quota.id} • <@&{quota.role_id}>\n"
                            f"> {emoji["member"]} Messages: `{quota.min_msg or 0}` • {emoji["ban_hammer"]} Mod Stats: `{quota.min_ms or 0}`\n"
                            f"> {emoji["clock"]} Check: **{self.PERIODS.get(quota.check_by or '7d', 'Weekly')}**"
                        )
                    ),
                    accessory=manage,
                )
            )

        add = discord.ui.Button(label="Add Quota", emoji=emoji["plus"])
        add.callback = self._add_callback

        container.add_item(discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small))

        if self.max_page > 1:
            prev = discord.ui.Button(emoji=emoji["left"], disabled=self.page <= 1)
            prev.callback = self._prev_callback
            indicator = discord.ui.Button(label=f"Page {self.page}/{self.max_page}", disabled=True)
            next_ = discord.ui.Button(emoji=emoji["right"], disabled=self.page >= self.max_page)
            next_.callback = self._next_callback
            container.add_item(discord.ui.ActionRow(prev, indicator, next_))

        self.add_item(container)
        self.add_item(
            discord.ui.ActionRow(add)
        )

    async def refresh(self, interaction: discord.Interaction) -> None:
        bot_db = cast("Lily", interaction.client).db
        assert bot_db is not None

        quotas = await bot_db.get_quotas(self.guild_id)
        await interaction.response.edit_message(
            view=QuotaList(self.guild_id, self.interactor, quotas, self.quota_channels ,self.page),
            allowed_mentions=discord.AllowedMentions.none(),
        )

    async def _add_callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(AddQuotaModal(self))

    async def _edit_channels_callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(EditQuotaChannels(self))

    async def _manage_callback(self, interaction: discord.Interaction) -> None:
        quota_id = int(interaction.custom_id)  # type: ignore[arg-type]
        quota = next(q for q in self.quotas if q.id == quota_id)
        await interaction.response.edit_message(
            view=QuotaDetail(self.guild_id, self.interactor, quota),
            allowed_mentions=discord.AllowedMentions.none(),
        )

    async def _prev_callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.edit_message(
            view=QuotaList(self.guild_id, self.interactor, self.quotas, self.quota_channels,self.page - 1),
            allowed_mentions=discord.AllowedMentions.none(),
        )

    async def _next_callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.edit_message(
            view=QuotaList(self.guild_id, self.interactor, self.quotas, self.quota_channels,self.page + 1),
            allowed_mentions=discord.AllowedMentions.none(),
        )

class QuotaDetail(QuotaView):
    def __init__(self, guild_id: int, interactor: int, quota: StaffQuota, confirming: bool = False) -> None:
        super().__init__(guild_id, interactor)

        self.quota = quota

        back = discord.ui.Button(label="Back")
        back.callback = self._back_callback

        if confirming:
            confirm = discord.ui.Button(label="Confirm Delete", style=discord.ButtonStyle.danger)
            confirm.callback = self._delete_confirm_callback
            cancel = discord.ui.Button(label="Cancel")
            cancel.callback = self._delete_cancel_callback
            row = discord.ui.ActionRow(confirm, cancel)
        else:
            edit = discord.ui.Button(label="Edit", emoji=emoji["pencil"])
            edit.callback = self._edit_callback
            delete = discord.ui.Button(label="Delete", emoji=emoji["trash"])
            delete.callback = self._delete_callback
            row = discord.ui.ActionRow(edit, delete)

        self.add_item(
            discord.ui.Container(
                discord.ui.Section(
                    discord.ui.TextDisplay(content=f"## {emoji['pin']} Quota #{quota.id}"),
                    discord.ui.TextDisplay(
                        content=(
                            f"> {emoji['shield']}Role: <@&{quota.role_id}>\n"
                            f"> {emoji['pin']} Minimum Messages: `{quota.min_msg or 0}`\n"
                            f"> {emoji['ban_hammer']} Minimum Mod Stats: `{quota.min_ms or 0}`\n"
                            f"> {emoji['clock']} Check: **{QuotaList.PERIODS.get(quota.check_by or '7d', 'Weekly')}**"
                        )
                    ),
                    accessory=back,
                ),
                discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
                discord.ui.TextDisplay(
                    content=(
                        f"### On Quota Passed\n{quota.on_quota_passed or '*Not set*'}\n"
                        f"### On Quota Failed\n{quota.on_quota_failed or '*Not set*'}"
                    )
                ),
                discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
            )
        )

        self.add_item(
            row
        )

    async def refresh(self, interaction: discord.Interaction) -> None:
        bot_db = cast("Lily", interaction.client).db
        assert bot_db is not None

        quotas = await bot_db.get_quotas(self.guild_id, quota_id=self.quota.id)
        if not quotas:
            await self._back_callback(interaction)
            return

        await interaction.response.edit_message(
            view=QuotaDetail(self.guild_id, self.interactor, quotas[0]),
            allowed_mentions=discord.AllowedMentions.none(),
        )

    async def _back_callback(self, interaction: discord.Interaction) -> None:
        bot_db = cast("Lily", interaction.client).db
        assert interaction.guild is not None
        assert bot_db is not None

        quotas = await bot_db.get_quotas(self.guild_id)
        quota_channels = bot_db.get_channels(interaction.guild.id, "valid_channel")
        await interaction.response.edit_message(
            view=QuotaList(self.guild_id, self.interactor, quotas, quota_channels=quota_channels),
            allowed_mentions=discord.AllowedMentions.none(),
        )

    async def _edit_callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(EditQuotaModal(self, self.quota))

    async def _delete_callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.edit_message(
            view=QuotaDetail(self.guild_id, self.interactor, self.quota, confirming=True),
            allowed_mentions=discord.AllowedMentions.none(),
        )

    async def _delete_cancel_callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.edit_message(
            view=QuotaDetail(self.guild_id, self.interactor, self.quota),
            allowed_mentions=discord.AllowedMentions.none(),
        )

    async def _delete_confirm_callback(self, interaction: discord.Interaction) -> None:
        bot_db = cast("Lily", interaction.client).db
        assert bot_db is not None

        try:
            await bot_db.remove_staff_quota(self.guild_id, self.quota.id)
        except LilyError as e:
            await interaction.response.send_message(embed=simple_embed(str(e), "cross"), ephemeral=True)
            return

        await self._back_callback(interaction)
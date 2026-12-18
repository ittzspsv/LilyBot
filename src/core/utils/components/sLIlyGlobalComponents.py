import discord
import logging
from discord.utils import MISSING
import asyncio
import io
import httpx
from PIL import Image, ImageDraw
from src.core.visuals.utils.pillow_utils import load_image
from src.core.configs.bot_details import emoji

from discord.ext import commands
from src.core.database.integrations.bot_globals import BotGlobalsDatabaseAccess, LilyError
from src.core.database.integrations.models import Leaderboard, Role
from src.core.utils.embeds.sLilyEmbed import simple_embed


logger = logging.getLogger("lily")

from typing import List, Optional, cast, TYPE_CHECKING

if TYPE_CHECKING:
    from src.lily import Lily

class CommandInfo(discord.ui.LayoutView):
    def __init__(self, ctx: commands.Context ,cmd_name: str, cmd_usage: List[str]):
        super().__init__()

        self.cmd_name = cmd_name
        self.cmd_usage: List[str] = cmd_usage
        self.bot_db: BotGlobalsDatabaseAccess = ctx.bot.db

        prefix = self.bot_db.get_prefix_member(ctx.author.id, ctx.guild.id) or self.bot_db.get_prefix(ctx.guild.id) or "."

        description = ctx.command.description if ctx.command else "No description available"

        self.formatted_usage: str = "\n".join(f"- {prefix}{cmd}" for cmd in self.cmd_usage)
        self.container = discord.ui.Container(
            discord.ui.Section(
                discord.ui.TextDisplay(content=f"## {self.cmd_name}"),
                discord.ui.TextDisplay(content=f"- {description}"),
                discord.ui.TextDisplay(content=f"### Command Usage\n{self.formatted_usage}"),
                accessory=discord.ui.Thumbnail(
                    media=ctx.me.display_avatar.url,
                ),
            ),
            discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small),
        )

        self.add_item(self.container)

class Avatar(discord.ui.LayoutView):
    def __init__(self, member: discord.Member | discord.User) -> None:
        super().__init__(timeout=120)

        self.member = member

        self.media_gallery = discord.ui.MediaGallery(
            discord.MediaGalleryItem(
                media=member.display_avatar.url,
            ),
        )

        self.with_avatar_deco_btn = discord.ui.Button(
            label="With Profile Deco",
            style=discord.ButtonStyle.secondary
        )

        self.with_avatar_deco_btn.callback = self.on_avatar_deco_button
        
        action_row = discord.ui.ActionRow(
                discord.ui.Button(
                    url=member.display_avatar.url,
                    style=discord.ButtonStyle.link,
                    label="Download",
                ),
                self.with_avatar_deco_btn
        )

        self.add_item(self.media_gallery)
        self.add_item(action_row)

    async def on_avatar_deco_button(self, interaction: discord.Interaction):
        if self.member.avatar_decoration is None:
            await interaction.response.send_message(
                f"{self.member.display_name} doesn't have an avatar decoration.",
                ephemeral=True,
            )
            return

        await interaction.response.defer()

        try:
            async with httpx.AsyncClient(timeout=10) as client:
                avatar_response, deco_response = await asyncio.gather(
                    client.get(self.member.display_avatar.with_static_format("png").url),
                    client.get(self.member.avatar_decoration.url),
                )

            avatar = load_image(avatar_response)
            deco = load_image(deco_response)
        except Exception:
            avatar = deco = None

        if avatar is None or deco is None:
            await interaction.followup.send(
                "Couldn't load the avatar or decoration.", ephemeral=True
            )
            return

        avatar = avatar.convert("RGBA").resize((512, 512), Image.Resampling.LANCZOS)
        deco = deco.convert("RGBA").resize((640, 640), Image.Resampling.LANCZOS)

        mask = Image.new("L", (512, 512), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, 511, 511), fill=255)

        canvas = Image.new("RGBA", (640, 640), (0, 0, 0, 0))
        canvas.paste(avatar, (64, 64), mask)
        canvas.alpha_composite(deco)

        buf = io.BytesIO()
        canvas.save(buf, format="PNG")
        buf.seek(0)

        self.media_gallery.items[0].media = "attachment://avatar_deco.png"
        self.with_avatar_deco_btn.disabled = True

        await interaction.edit_original_response(
            view=self,
            attachments=[discord.File(buf, filename="avatar_deco.png")],
        )

class RoleCustomizationModal(discord.ui.Modal):
    def __init__(self, role_id: int ,db: BotGlobalsDatabaseAccess, role_name: str, role_config: Optional[Role]) -> None:
        super().__init__(title="Role Configuration")

        self.db = db
        self.role_id = role_id
        self.role_name = role_name

        # `role_config` is a Role dataclass, or None if the role was never configured.
        current_type: str | None = role_config.role_type if role_config else None
        current_ban_limit: int = (role_config.ban_limit if role_config and role_config.ban_limit is not None else 45)
        current_ban_queue: bool = bool(role_config.ban_queue) if role_config else False
        current_scope: str = (role_config.role_assignment_scope if role_config else "none") or "none"
        current_assignment_roles = role_config.assignment_roles if role_config else frozenset()

        role_options = {
            "staff_base": {
                "name": "Staff Base",
                "description": "Base staff role automatically assigned when using /add staff."
            },
            "staff_loa": {
                "name": "Staff LOA",
                "description": "Role assigned to staff members while they are on leave of absence."
            },
            "staff": {
                "name": "Staff",
                "description": "Staff role included in the rank hierarchy and assigned automatically."
            },
            "higher_staff": {
                "name": "Higher Staff",
                "description": "Role assigned to staff members holding a higher staff position."
            },
            "quarantine": {
                "name": "Quarantine",
                "description": "Role assigned to members who are placed under quarantine."
            }
        }

        self.role_type = discord.ui.Label(
            text="Role Type",
            description="Select the type of role you want to configure.",
            component=discord.ui.Select(
                min_values=1,
                max_values=1,
                required=True,
                options=[
                    discord.SelectOption(
                        label=option["name"],
                        value=option_type,
                        description=option["description"],
                        default=current_type == option_type
                    )
                    for option_type, option in role_options.items()
                ]
            )
        )

        self.ban_limit = discord.ui.TextInput(
            label='Ban Limit',
            style=discord.TextStyle.short,
            placeholder='Hardcoded Limit that resets 24 hrs',
            required=True,
            max_length=5,
            default=str(current_ban_limit)
        )

        self.ban_queue_option = discord.ui.Label(
            text='Ban Queue',
            description='Should ban`s undergo a validation before action?',
            component=discord.ui.RadioGroup(
                options=[
                    discord.RadioGroupOption(label="Yes", value="1", description="Their bans require approval through /moderation queue before execution.", default=current_ban_queue),
                    discord.RadioGroupOption(label="No", value="0", description="Their bans are executed instantly without queue validation.", default=not current_ban_queue)
                ],
            )
        )

        self.assignment_scope = discord.ui.Label(
            text='Role Assignment Scope',
            description='Choose how broadly this role can assign roles',
            component=discord.ui.RadioGroup(
                options=[
                    discord.RadioGroupOption(
                        label="None",
                        value="none",
                        description="This role cannot assign any roles.",
                        default=current_scope == "none"
                    ),
                    discord.RadioGroupOption(
                        label="All",
                        value="all",
                        description="This role can assign all available roles.",
                        default=current_scope == "all"
                    ),
                    discord.RadioGroupOption(
                        label="Except",
                        value="except",
                        description="This role can assign all roles except selected restricted roles.",
                        default=current_scope == "except"
                    ),
                    discord.RadioGroupOption(
                        label="Specified",
                        value="specific",
                        description="This role can only assign specifically selected roles.",
                        default=current_scope == "specific"
                    ),
                ]
            )
        )

        self.assignment_roles = discord.ui.Label(
            text='Role Assignments',
            description='Select roles allowed under the chosen assignment scope',
            component=discord.ui.RoleSelect(
                min_values=1,
                max_values=25,
                required=False,
                default_values=[
                    discord.Object(id=assigned_id)
                    for assigned_id in current_assignment_roles
                ]
            )
        )

        self.add_item(self.role_type)
        self.add_item(self.ban_limit)
        self.add_item(self.ban_queue_option)
        self.add_item(self.assignment_roles)
        self.add_item(self.assignment_scope)

    async def on_submit(self, interaction: discord.Interaction):
        if not interaction.guild:
            return
        
        await interaction.response.defer()

        assert isinstance(self.ban_limit, discord.ui.TextInput)
        assert isinstance(self.ban_queue_option.component, discord.ui.RadioGroup)
        assert isinstance(self.assignment_scope.component, discord.ui.RadioGroup)
        assert isinstance(self.assignment_roles.component, discord.ui.RoleSelect)
        assert isinstance(self.role_type.component, discord.ui.Select)

        try:
            ban_limit = int(self.ban_limit.value)
        except ValueError:
            await interaction.followup.send(embed=simple_embed("Ban limit must be a whole number.", 'cross'))
            return

        try:
            # configure_role now returns the saved Role and raises on failure.
            role = await self.db.configure_role(
                interaction.guild.id,
                self.role_id,
                ban_limit,
                int(self.ban_queue_option.component.value or "0"),
                self.assignment_scope.component.value or "none",
                {assigned.id for assigned in (self.assignment_roles.component.values or [])},
                self.role_type.component.values[0],
            )
        except LilyError as e:
            await interaction.followup.send(embed=simple_embed(str(e), 'cross'))
            return
        except Exception:
            logger.exception(
                "RoleCustomizationModal.on_submit: configure_role failed for role %s in guild %s",
                self.role_id, interaction.guild.id
            )
            await interaction.followup.send(embed=simple_embed("Failed to configure the role due to an unexpected error!", 'cross'))
            return

        await interaction.followup.send(
            embed=simple_embed(
                f"Successfully configured {role.mention} as `{role.role_type}` "
                f"(ban limit: {role.ban_limit}, scope: `{role.role_assignment_scope}`)."
            )
        )

class LeaderboardView(discord.ui.LayoutView):
    def __init__(
        self,
        guild_name: str,
        leaderboard_data: Leaderboard,
        db: BotGlobalsDatabaseAccess,
        *,
        guild_id: int,
        leaderboard_type: int,
        requester_id: int,
        leaderboard_img_available: bool = False
    ) -> None:
        super().__init__(timeout=None)

        self.guild_name = guild_name
        self.leaderboard_data = leaderboard_data
        self.db = db
        self.leaderboard_img_available = leaderboard_img_available

        self.guild_id = guild_id
        self.leaderboard_type = leaderboard_type
        self.requester_id = requester_id

        self.message: discord.Message | None = None

        # Leaderboard(type, page: Page[LeaderboardEntry], target: LeaderboardEntry | None)
        self.page = leaderboard_data.page.page
        self.total_pages = leaderboard_data.page.max_page
        self.total_count = leaderboard_data.page.total_count
        entries = leaderboard_data.page.items
        target_entry = leaderboard_data.target

        type_label = leaderboard_data.type.title()

        rows: List[discord.ui.Item] = []

        for entry in entries:
            rows.append(
                discord.ui.TextDisplay(
                    content=(
                        f"{entry.rank}. <@{entry.member_id}> — "
                        f"**{entry.count:,}** messages"
                    )
                )
            )

        board = discord.ui.Container(
            discord.ui.TextDisplay(content=f"# {type_label} Leaderboard"),
            discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small)
        )

        if self.leaderboard_img_available:
            board.add_item(
                discord.ui.MediaGallery(
                    discord.MediaGalleryItem(
                            media="attachment://leaderboard.png",
                        ),
                    )
            )

            board.add_item(
                discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small)
            )
        for row in rows:
            board.add_item(
                row
            )

        board.add_item(
            discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small)
        )

        if target_entry is not None:
            board.add_item(
                discord.ui.TextDisplay(
                    content=(
                        f"Your rank: **#{target_entry.rank}** "
                        f"— {target_entry.count:,} messages"
                    )
                )
            )

        self.add_item(board)

        self.add_item(self.pagination())

    def pagination(self) -> discord.ui.ActionRow:
        row = discord.ui.ActionRow()

        prev_button: discord.ui.Button = discord.ui.Button(
            style=discord.ButtonStyle.secondary,
            emoji=emoji["left"],
            disabled=self.page <= 1,
        )
        prev_button.callback = self.previous_button_callback
        row.add_item(prev_button)

        page_indicator: discord.ui.Button = discord.ui.Button(
            label=f"Page {self.page}/{self.total_pages}",
            style=discord.ButtonStyle.secondary,
            disabled=True,
        )
        row.add_item(page_indicator)

        next_button: discord.ui.Button = discord.ui.Button(
            style=discord.ButtonStyle.secondary,
            emoji=emoji["right"],
            disabled=self.page >= self.total_pages,
        )
        next_button.callback = self.next_button_callback
        row.add_item(next_button)

        return row

    async def _refresh_page(self, interaction: discord.Interaction, new_page: int) -> None:
        if interaction.user.id != self.requester_id:
            await interaction.response.send_message(
                embed=simple_embed("You can't control someone else's leaderboard view.", 'cross'),
                ephemeral=True,
            )
            return

        try:
            result = await self.db.leaderboard(
                self.guild_id,
                self.leaderboard_type,
                self.requester_id,
                page=new_page,
            )

            new_view = LeaderboardView(
                self.guild_name,
                result,
                self.db,
                guild_id=self.guild_id,
                leaderboard_type=self.leaderboard_type,
                requester_id=self.requester_id,
                leaderboard_img_available=self.leaderboard_img_available
            )
            new_view.message = self.message
            await interaction.response.edit_message(view=new_view, allowed_mentions=discord.AllowedMentions.none())
        except Exception:
            logger.exception(
                "Failed to refresh leaderboard page=%s for guild_id=%s type=%s",
                new_page,
                self.guild_id,
                self.leaderboard_type,
            )
            if not interaction.response.is_done():
                await interaction.response.send_message(embed=simple_embed("Something went wrong while changing pages.", 'cross'), ephemeral=True)
            else:
                await interaction.followup.send(embed=simple_embed("Something went wrong while changing pages.", 'cross'), ephemeral=True)

    async def refresh(self) -> None:
        if self.message is None:
            logger.warning("LeaderboardView.refresh called with no stored message (guild_id=%s)", self.guild_id)
            return

        try:
            result = await self.db.leaderboard(
                self.guild_id,
                self.leaderboard_type,
                self.requester_id,
                page=self.page,
            )

            new_view = LeaderboardView(
                self.guild_name,
                result,
                self.db,
                guild_id=self.guild_id,
                leaderboard_type=self.leaderboard_type,
                requester_id=self.requester_id,
                leaderboard_img_available=self.leaderboard_img_available
            )
            new_view.message = self.message

            await self.message.edit(view=new_view, allowed_mentions=discord.AllowedMentions.none())
        except (discord.NotFound, discord.HTTPException):
            logger.exception(
                "Failed to refresh leaderboard (guild_id=%s type=%s) — message likely expired",
                self.guild_id,
                self.leaderboard_type,
            )

    async def previous_button_callback(self, interaction: discord.Interaction) -> None:
        await self._refresh_page(interaction, self.page - 1)

    async def next_button_callback(self, interaction: discord.Interaction) -> None:
        await self._refresh_page(interaction, self.page + 1)

class CustomizeBotModal(discord.ui.Modal, title="Customize Bot Profile"):
    bio = discord.ui.Label(
        text="Bio",
        description="Text that appears in the About Me section of the profile.",
        component=discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            required=False,
            max_length=190,
        ),
    )

    avatar = discord.ui.Label(
        text="Avatar",
        description="Upload an image to replace the bot's profile picture. Leave empty to keep it unchanged.",
        component=discord.ui.FileUpload(required=False, min_values=0, max_values=1),
    )

    banner = discord.ui.Label(
        text="Banner",
        description="Upload an image to replace the banner. Leave empty to keep it unchanged",
        component=discord.ui.FileUpload(
            required=False, 
            min_values=0, 
            max_values=1
        ),
    )

    @staticmethod
    def _first_image(upload: discord.ui.FileUpload) -> discord.Attachment | None:
        if not upload.values:
            return None
        attachment = upload.values[0]
        if not (attachment.content_type or "").startswith("image/"):
            raise ValueError(f"`{attachment.filename}` is not an image.")
        return attachment

    async def on_submit(self, interaction: discord.Interaction):
        assert isinstance(self.bio.component, discord.ui.TextInput)
        assert isinstance(self.avatar.component, discord.ui.FileUpload)
        assert isinstance(self.banner.component, discord.ui.FileUpload)

        bio = self.bio.component.value.strip() or None

        try:
            avatar = self._first_image(self.avatar.component)
            banner = self._first_image(self.banner.component)
        except ValueError as e:
            await interaction.response.send_message(embed=simple_embed(str(e), 'cross'), ephemeral=True)
            return

        if bio is None and avatar is None and banner is None:
            await interaction.response.send_message(
                embed=simple_embed("Provide at least one of: bio, avatar, banner.", 'cross'),
                ephemeral=True,
            )
            return

        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message(
                embed=simple_embed("This can only be used in a server.", 'cross'), ephemeral=True
            )
            return

        await interaction.response.defer()
        await guild.me.edit(
            bio=bio if bio is not None else MISSING,
            avatar=await avatar.read() if avatar is not None else MISSING,
            banner=await banner.read() if banner is not None else MISSING,
        )
        await interaction.followup.send(
            embed=simple_embed("Profile Edit Success. Will be updated within few mins.")
        )

    async def on_error(self, interaction: discord.Interaction, error: Exception) -> None:
        logging.exception("[edit_profile] failed", exc_info=error)

        message = simple_embed("An unknown error occurred.")
        if interaction.response.is_done():
            await interaction.followup.send(embed=message)
        else:
            await interaction.response.send_message(embed=message, ephemeral=True)

class SetPermissionModal(discord.ui.Modal, title="Manage App Permissions"):
    def __init__(
        self,
        command: str,
        allowed_roles: list[int],
    ) -> None:
        super().__init__()

        self.command = command
        self.allowed_roles = set(allowed_roles)

        self.roles = discord.ui.Label(
            text="Allowed Roles",
            description="Select the roles that should have access to this command.",
            component=discord.ui.RoleSelect(
                placeholder="Select allowed roles...",
                min_values=0,
                max_values=25,
                required=False,
                default_values=[
                    discord.Object(id=role_id, type=discord.Role)
                    for role_id in allowed_roles
                ],
            ),
        )
        self.add_item(self.roles)

    async def on_submit(self, interaction: discord.Interaction):
        assert interaction.guild is not None
        assert isinstance(self.roles.component, discord.ui.RoleSelect)

        db: BotGlobalsDatabaseAccess = cast("Lily", interaction.client).get_db

        selected_roles = {role.id for role in self.roles.component.values}

        roles_to_add = selected_roles - self.allowed_roles
        roles_to_remove = self.allowed_roles - selected_roles

        if not roles_to_add and not roles_to_remove:
            await interaction.response.send_message(
                embed=simple_embed("No permission changes detected.", "info"),
                ephemeral=True,
            )
            return

        for role_id in roles_to_add:
            await db.set_permission(
                interaction.guild.id,
                role_id,
                self.command,
            )

        for role_id in roles_to_remove:
            await db.remove_permission(
                interaction.guild.id,
                role_id,
                self.command,
            )

        formatted = self.command.replace("_", " ").title()

        await interaction.response.send_message(
            embed=simple_embed(
                f"Successfully updated {formatted} permissions.\n"
                f"**Added:** {len(roles_to_add)} roles\n"
                f"**Removed:** {len(roles_to_remove)} roles\n"
                f"**Total:** {len(selected_roles)} roles",
                "check",
            ),
            ephemeral=True,
        )


class RoleCustomizeModal(discord.ui.Modal, title="Customize role"):
    def __init__(self, role: discord.Role):
        super().__init__()

        self.role = role
        guild_features = role.guild.features

        self.name_label = discord.ui.Label(
            text="Role name",
            component=discord.ui.TextInput(
                default=role.name,
                max_length=100,
                required=False,
            ),
        )

        self.style_label: discord.ui.Label | None = None
        if "ENHANCED_ROLE_COLORS" in guild_features:
            current_style = (
                "holographic" if role.tertiary_colour is not None
                else "gradient" if role.secondary_colour is not None
                else "solid"
            )

            self.style_label = discord.ui.Label(
                text="Color style",
                description="Holographic is a fixed preset and ignores the colors below",
                component=discord.ui.Select(
                    options=[
                        discord.SelectOption(
                            label=label,
                            value=value,
                            default=value == current_style,
                        )
                        for label, value in (
                            ("Solid", "solid"),
                            ("Gradient", "gradient"),
                            ("Holographic", "holographic"),
                        )
                    ],
                ),
            )

        self.primary_label = discord.ui.Label(
            text="Primary color",
            component=discord.ui.ColorPicker(default=role.colour),
        )

        self.secondary_label = discord.ui.Label(
            text="Secondary color",
            description="Only used with the gradient style",
            component=discord.ui.ColorPicker(
                default=role.secondary_colour or role.colour,
                required=False,
            ),
        )

        self.icon_label: discord.ui.Label | None = None
        if "ROLE_ICONS" in guild_features:
            self.icon_label = discord.ui.Label(
                text="Role icon",
                description="PNG or JPEG, max 256 KB",
                component=discord.ui.FileUpload(
                    required=False,
                    min_values=0,
                    max_values=1,
                ),
            )

        for label in (
            self.name_label,
            self.style_label,
            self.primary_label,
            self.secondary_label,
            self.icon_label,
        ):
            if label is not None:
                self.add_item(label)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        role = self.role
        guild = role.guild

        if role >= guild.me.top_role:
            return await interaction.followup.send(
                embed=simple_embed("I can't edit a role that is above me", "cross"),
                ephemeral=True,
            )

        name_input = self.name_label.component
        primary_picker = self.primary_label.component
        secondary_picker = self.secondary_label.component

        assert isinstance(name_input, discord.ui.TextInput)
        assert isinstance(primary_picker, discord.ui.ColorPicker)
        assert isinstance(secondary_picker, discord.ui.ColorPicker)

        style = "solid"
        if self.style_label:
            assert isinstance(self.style_label.component, discord.ui.Select)
            style = self.style_label.component.values[0]

        primary = primary_picker.value or role.colour
        secondary = secondary_picker.value

        if style == "gradient" and secondary is None:
            return await interaction.followup.send(
                embed=simple_embed("The gradient style needs a secondary color", "cross"),
                ephemeral=True,
            )

        match style:
            case "holographic":
                target_colors = (
                    discord.Colour(11127295),
                    discord.Colour(16759788),
                    discord.Colour(16761760),
                )
            case "gradient":
                target_colors = (primary, secondary, None)
            case _:
                target_colors = (primary, None, None)

        parameters = {}

        new_name = name_input.value.strip()
        if new_name and new_name != role.name:
            parameters["name"] = new_name

        current_colors = (
            role.colour,
            role.secondary_colour,
            role.tertiary_colour,
        )

        if target_colors != current_colors:
            (
                parameters["colour"],
                parameters["secondary_colour"],
                parameters["tertiary_colour"],
            ) = target_colors

        if self.icon_label:
            assert isinstance(self.icon_label.component, discord.ui.FileUpload)

            if self.icon_label.component.values:
                icon = self.icon_label.component.values[0]

                if icon.content_type not in ("image/png", "image/jpeg"):
                    return await interaction.followup.send(
                        embed=simple_embed("Role icons must be PNG or JPEG", "cross"),
                        ephemeral=True,
                    )

                if icon.size > 256 * 1024:
                    return await interaction.followup.send(
                        embed=simple_embed("Role icons must be 256 KB or smaller", "cross"),
                        ephemeral=True,
                    )

                parameters["display_icon"] = await icon.read()

        if not parameters:
            return await interaction.followup.send(
                embed=simple_embed("Nothing to change", "cross"),
                ephemeral=True,
            )

        try:
            await role.edit(
                **parameters,
                reason=f"Role customized by {interaction.user}",
            )
        except discord.Forbidden:
            return await interaction.followup.send(
                embed=simple_embed("I'm missing the Manage Roles permission", "cross"),
                ephemeral=True,
            )
        except (discord.HTTPException, ValueError) as error:
            return await interaction.followup.send(
                embed=simple_embed(f"Discord rejected the edit: {error}", "cross"),
                ephemeral=True,
            )

        await interaction.followup.send(
            embed=simple_embed("Successfully updated role!"),
            ephemeral=True,
        )

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        logger.exception("Role customize modal failed", exc_info=error)

        embed = simple_embed("Something went wrong", "cross")

        if interaction.response.is_done():
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            await interaction.response.send_message(embed=embed, ephemeral=True)
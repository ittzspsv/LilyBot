import discord
from discord import app_commands

from src.core.features.permissions.lily_permissions import app_permission
from src.core.features.management.types.staff_management_types import QuotaCheckBy
from src.core.features.management.components.staff_management_components import QuotaList
from src.core.features.management.controller import lily_management_controller as controller

from typing import cast, TYPE_CHECKING

if TYPE_CHECKING:
    from src.lily import Lily


class QuotaCommands(app_commands.Group):
    def __init__(self):
        super().__init__(name="quota", description="Quota management commands")

    @app_commands.command(name="check", description="Check quota for a given staff")
    @app_permission(command_name="quota_check", permissions={"moderate_members"})
    @app_commands.guild_only()
    async def check(self, interaction: discord.Interaction, staff: discord.Member | None = None):
        staff_member = staff or interaction.user
        await controller.check_staff_quota(interaction, staff_member)

    @app_commands.command(name="evaluate", description="Evaluates Staff quota and updates the results")
    @app_permission(
        command_name="quota_evaluate",
        permissions={"kick_members", "ban_members", "manage_guild"},
        match="any",
    )
    @app_commands.guild_only()
    async def evaluate(self, interaction: discord.Interaction, role: discord.Role):
        await controller.evaluate_staff_quota(interaction, role)

    @app_commands.command(name="manage", description="Manage staff quotas on your server")
    @app_permission(
        command_name="quota_manage",
        permissions={"manage_guild"},
        match="all"
    )
    @app_commands.guild_only()
    async def quota_manage(self, interaction: discord.Interaction):
        assert interaction.guild is not None

        bot_db = cast("Lily", interaction.client).db
        assert bot_db is not None

        quotas = await bot_db.get_quotas(interaction.guild.id)
        quota_channels = bot_db.get_channels(interaction.guild.id, "valid_channel")
        await interaction.response.send_message(
            view=QuotaList(interaction.guild.id, interaction.user.id, quotas, quota_channels),
            allowed_mentions=discord.AllowedMentions.none(),
            ephemeral=True,
        )
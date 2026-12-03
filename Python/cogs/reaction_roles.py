import discord
from discord import app_commands
from discord.ext import commands

from database import Database


class ReactionRoles(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    reaction_roles = app_commands.Group(name="reaction-roles", description="Manage reaction roles")

    @reaction_roles.command(name="add", description="Add a reaction role")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def add(self, interaction: discord.Interaction, message_id: str, emoji: str, role: discord.Role,
                  channel: discord.TextChannel | None = None):
        guild = interaction.guild
        member = interaction.user
        if guild is None or not isinstance(member, discord.Member):
            return
        if role.is_default() or role.managed:
            await interaction.response.send_message(
                "The @everyone role and integration-managed roles cannot be assigned.",
                ephemeral=True,
            )
            return
        if guild.me is None or role >= guild.me.top_role:
            await interaction.response.send_message("My role must be above that role.", ephemeral=True)
            return
        is_owner = member.id == guild.owner_id
        if not is_owner and not member.guild_permissions.manage_roles:
            await interaction.response.send_message("You need Manage Roles to configure role assignments.",
                                                    ephemeral=True)
            return
        if not is_owner and role >= member.top_role:
            await interaction.response.send_message("The role must be below your highest role.", ephemeral=True)
            return
        with Database.get_connection() as db:
            db.execute(
                "INSERT INTO reaction_roles(guild_id,message_id,emoji,role_id,channel_id) "
                "VALUES(?,?,?,?,?) ON CONFLICT(guild_id,message_id,emoji) DO UPDATE "
                "SET role_id=excluded.role_id, channel_id=excluded.channel_id",
                (str(interaction.guild_id), message_id, emoji, str(role.id),
                 str(channel.id if channel else interaction.channel_id)),
            )
        target_channel = channel or interaction.channel
        if isinstance(target_channel, discord.TextChannel):
            try:
                message = await target_channel.fetch_message(int(message_id))
                await message.add_reaction(emoji)
            except (discord.HTTPException, ValueError):
                pass
        await interaction.response.send_message("Reaction role added.", ephemeral=True)

    @reaction_roles.command(name="remove", description="Remove reaction roles")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def remove(self, interaction: discord.Interaction, message_id: str, emoji: str | None = None):
        with Database.get_connection() as db:
            if emoji:
                db.execute("DELETE FROM reaction_roles WHERE guild_id=? AND message_id=? AND emoji=?",
                           (str(interaction.guild_id), message_id, emoji))
            else:
                db.execute("DELETE FROM reaction_roles WHERE guild_id=? AND message_id=?",
                           (str(interaction.guild_id), message_id))
        await interaction.response.send_message("Reaction role removed.", ephemeral=True)

    @reaction_roles.command(name="list", description="List reaction roles")
    @app_commands.guild_only()
    async def list_roles(self, interaction: discord.Interaction):
        with Database.get_connection() as db:
            rows = db.execute("SELECT * FROM reaction_roles WHERE guild_id=?",
                              (str(interaction.guild_id),)).fetchall()
        if not rows:
            await interaction.response.send_message("No reaction roles.", ephemeral=True)
            return
        await interaction.response.send_message("\n".join(
            f"{row['emoji']} · message `{row['message_id']}` · <@&{row['role_id']}>" for row in rows
        ), ephemeral=True)

    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent):
        if payload.member is None or payload.member.bot:
            return
        with Database.get_connection() as db:
            row = db.execute(
                "SELECT role_id FROM reaction_roles WHERE guild_id=? AND message_id=? AND emoji=?",
                (str(payload.guild_id), str(payload.message_id), str(payload.emoji)),
            ).fetchone()
        if row:
            role = payload.member.guild.get_role(int(row["role_id"]))
            if role:
                await payload.member.add_roles(role, reason="Reaction role")

    @commands.Cog.listener()
    async def on_raw_reaction_remove(self, payload: discord.RawReactionActionEvent):
        guild = self.bot.get_guild(payload.guild_id) if payload.guild_id else None
        member = guild.get_member(payload.user_id) if guild else None
        if member is None or member.bot:
            return
        with Database.get_connection() as db:
            row = db.execute(
                "SELECT role_id FROM reaction_roles WHERE guild_id=? AND message_id=? AND emoji=?",
                (str(payload.guild_id), str(payload.message_id), str(payload.emoji)),
            ).fetchone()
        if row:
            role = guild.get_role(int(row["role_id"]))
            if role:
                await member.remove_roles(role, reason="Reaction role")


async def setup(bot: commands.Bot):
    await bot.add_cog(ReactionRoles(bot))

import discord
from discord import app_commands
from discord.ext import commands

from database import Database


class RolePanels(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    rolepanel = app_commands.Group(name="rolepanel", description="Manage role panels")

    @rolepanel.command(name="create", description="Create a role panel")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def create(self, interaction: discord.Interaction, name: str, title: str,
                     description: str, role: discord.Role,
                     label: str | None = None, emoji: str | None = None):
        with Database.get_connection() as db:
            cursor = db.execute(
                "INSERT INTO role_panels(guild_id,name,title,description) VALUES(?,?,?,?)",
                (str(interaction.guild_id), name, title, description),
            )
            db.execute(
                "INSERT INTO role_panel_roles(panel_id,position,role_id,label,emoji) "
                "VALUES(?,?,?,?,?)",
                (cursor.lastrowid, 0, str(role.id), label or role.name, emoji),
            )
        await interaction.response.send_message(f"Created role panel `{name}`.", ephemeral=True)

    @rolepanel.command(name="list", description="List role panels")
    @app_commands.guild_only()
    async def list_panels(self, interaction: discord.Interaction):
        with Database.get_connection() as db:
            rows = db.execute("SELECT name,title,channel_id,message_id FROM role_panels WHERE guild_id=?",
                              (str(interaction.guild_id),)).fetchall()
        if not rows:
            await interaction.response.send_message("No role panels.", ephemeral=True)
            return
        await interaction.response.send_message("\n".join(
            f"`{row['name']}` — {row['title'] or 'Untitled'}"
            + (f" · <#{row['channel_id']}>" if row["channel_id"] else "")
            for row in rows
        ), ephemeral=True)

    @rolepanel.command(name="edit", description="Edit a role panel")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def edit(self, interaction: discord.Interaction, name: str, title: str | None = None,
                   description: str | None = None, style: str | None = None,
                   mode: str | None = None):
        updates = []
        values = []
        for column, value in (("title", title), ("description", description),
                              ("style", style.upper() if style else None),
                              ("mode", mode.upper() if mode else None)):
            if value is not None:
                updates.append(f"{column}=?")
                values.append(value)
        if not updates:
            await interaction.response.send_message("No changes supplied.", ephemeral=True)
            return
        values.extend((str(interaction.guild_id), name))
        with Database.get_connection() as db:
            db.execute(f"UPDATE role_panels SET {','.join(updates)} WHERE guild_id=? AND name=?",
                       tuple(values))
        await interaction.response.send_message(f"Updated role panel `{name}`.", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(RolePanels(bot))

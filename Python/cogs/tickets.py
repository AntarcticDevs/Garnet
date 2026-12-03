import discord
from discord import app_commands
from discord.ext import commands

from database import Database


class Tickets(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    ticket = app_commands.Group(name="ticket", description="Manage support tickets")

    ticket_panel = app_commands.Group(name="panel", description="Manage ticket panels", parent=ticket)

    @ticket_panel.command(name="create", description="Create a ticket panel")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def panel_create(self, interaction: discord.Interaction, name: str, content: str | None = None):
        with Database.get_connection() as db:
            db.execute(
                "INSERT INTO ticket_panels(guild_id,name,content,button_label,button_style) "
                "VALUES(?,?,?,?,?)",
                (str(interaction.guild_id), name, content, "Create Ticket", "PRIMARY"),
            )
        await interaction.response.send_message(f"Created ticket panel `{name}`.", ephemeral=True)

    @ticket_panel.command(name="list", description="List ticket panels")
    @app_commands.guild_only()
    async def panel_list(self, interaction: discord.Interaction):
        with Database.get_connection() as db:
            rows = db.execute("SELECT name,channel_id,message_id,disabled FROM ticket_panels WHERE guild_id=?",
                              (str(interaction.guild_id),)).fetchall()
        if not rows:
            await interaction.response.send_message("No ticket panels.", ephemeral=True)
            return
        await interaction.response.send_message("\n".join(
            f"`{row['name']}` {'disabled' if row['disabled'] else 'enabled'}"
            + (f" · <#{row['channel_id']}>" if row["channel_id"] else "")
            for row in rows
        ), ephemeral=True)

    @ticket_panel.command(name="enable", description="Enable a ticket panel")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def panel_enable(self, interaction: discord.Interaction, name: str):
        with Database.get_connection() as db:
            db.execute("UPDATE ticket_panels SET disabled=0 WHERE guild_id=? AND name=?",
                       (str(interaction.guild_id), name))
        await interaction.response.send_message(f"Enabled ticket panel `{name}`.", ephemeral=True)

    @ticket_panel.command(name="disable", description="Disable a ticket panel")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def panel_disable(self, interaction: discord.Interaction, name: str, message: str | None = None):
        with Database.get_connection() as db:
            db.execute("UPDATE ticket_panels SET disabled=1,disabled_message=? WHERE guild_id=? AND name=?",
                       (message, str(interaction.guild_id), name))
        await interaction.response.send_message(f"Disabled ticket panel `{name}`.", ephemeral=True)

    @ticket.command(name="close", description="Close the current ticket")
    @app_commands.guild_only()
    async def close(self, interaction: discord.Interaction):
        with Database.get_connection() as db:
            db.execute("UPDATE tickets SET state='CLOSED' WHERE channel_id=?", (str(interaction.channel_id),))
        await interaction.response.send_message("Ticket closed.", ephemeral=True)

    @ticket.command(name="reopen", description="Reopen the current ticket")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def reopen(self, interaction: discord.Interaction):
        with Database.get_connection() as db:
            db.execute("UPDATE tickets SET state='OPEN' WHERE channel_id=?", (str(interaction.channel_id),))
        await interaction.response.send_message("Ticket reopened.", ephemeral=True)

    @ticket.command(name="claim", description="Claim the current ticket")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def claim(self, interaction: discord.Interaction):
        with Database.get_connection() as db:
            db.execute("UPDATE tickets SET claimer_id=?,claim_state='CLAIMED' WHERE channel_id=?",
                       (str(interaction.user.id), str(interaction.channel_id)))
        await interaction.response.send_message("Ticket claimed.", ephemeral=True)

    @ticket.command(name="unclaim", description="Unclaim the current ticket")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def unclaim(self, interaction: discord.Interaction):
        with Database.get_connection() as db:
            db.execute("UPDATE tickets SET claimer_id=NULL,claim_state=NULL WHERE channel_id=?",
                       (str(interaction.channel_id),))
        await interaction.response.send_message("Ticket unclaimed.", ephemeral=True)

    @ticket.command(name="delete", description="Delete the current ticket")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def delete_ticket(self, interaction: discord.Interaction):
        if not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message("This command only works in a ticket channel.",
                                                    ephemeral=True)
            return
        await interaction.response.send_message("Deleting ticket...", ephemeral=True)
        await interaction.channel.delete(reason="Ticket deleted")


async def setup(bot: commands.Bot):
    await bot.add_cog(Tickets(bot))

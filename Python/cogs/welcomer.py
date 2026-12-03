import discord
from discord import app_commands
from discord.ext import commands

from database import Database


class Welcomer(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    welcomer = app_commands.Group(name="welcomer", description="Configure welcome messages")

    @welcomer.command(name="setchannel", description="Set the welcome channel")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def setchannel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        with Database.get_connection() as db:
            db.execute("INSERT INTO welcomer(guild_id,channel_id) VALUES(?,?) "
                       "ON CONFLICT(guild_id) DO UPDATE SET channel_id=excluded.channel_id",
                       (str(interaction.guild_id), str(channel.id)))
        await interaction.response.send_message(f"Welcome channel set to {channel.mention}.", ephemeral=True)

    @welcomer.command(name="ping", description="Mention new members")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def ping(self, interaction: discord.Interaction, enabled: bool):
        with Database.get_connection() as db:
            db.execute("INSERT INTO welcomer(guild_id,ping) VALUES(?,?) "
                       "ON CONFLICT(guild_id) DO UPDATE SET ping=excluded.ping",
                       (str(interaction.guild_id), int(enabled)))
        await interaction.response.send_message(f"Welcome mentions {'enabled' if enabled else 'disabled'}.",
                                                ephemeral=True)

    @welcomer.command(name="enable", description="Enable welcome messages")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def enable(self, interaction: discord.Interaction):
        with Database.get_connection() as db:
            db.execute("INSERT INTO welcomer(guild_id,enabled) VALUES(?,1) "
                       "ON CONFLICT(guild_id) DO UPDATE SET enabled=1", (str(interaction.guild_id),))
        await interaction.response.send_message("Welcome messages enabled.", ephemeral=True)

    @welcomer.command(name="disable", description="Disable welcome messages")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def disable(self, interaction: discord.Interaction):
        with Database.get_connection() as db:
            db.execute("INSERT INTO welcomer(guild_id,enabled) VALUES(?,0) "
                       "ON CONFLICT(guild_id) DO UPDATE SET enabled=0", (str(interaction.guild_id),))
        await interaction.response.send_message("Welcome messages disabled.", ephemeral=True)

    @welcomer.command(name="test", description="Send a test welcome message")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def test(self, interaction: discord.Interaction, user: discord.Member | None = None):
        target = user or interaction.user
        await self.send_welcome(target)
        await interaction.response.send_message("Test welcome sent.", ephemeral=True)

    async def send_welcome(self, member: discord.Member):
        with Database.get_connection() as db:
            row = db.execute("SELECT * FROM welcomer WHERE guild_id=?", (str(member.guild.id),)).fetchone()
        if not row or not row["enabled"] or not row["channel_id"]:
            return
        channel = member.guild.get_channel(int(row["channel_id"]))
        if not isinstance(channel, discord.TextChannel):
            return
        content = member.mention if row["ping"] else None
        await channel.send(content=content,
                           embed=discord.Embed(title=f"Welcome to {member.guild.name}",
                                               description=f"Welcome, {member.mention}!"))

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        await self.send_welcome(member)


async def setup(bot: commands.Bot):
    await bot.add_cog(Welcomer(bot))

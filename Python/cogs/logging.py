import logging

import discord
from discord import app_commands
from discord.ext import commands

from database import Database

log = logging.getLogger(__name__)
CATEGORIES = ("tickets", "members", "moderation", "server", "voice")


class Logging(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    logs = app_commands.Group(name="logs", description="Configure server logging")

    @logs.command(name="channel", description="Set or disable the log channel")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def channel(self, interaction: discord.Interaction, channel: discord.TextChannel | None = None):
        with Database.get_connection() as db:
            db.execute(
                "INSERT INTO log_settings(guild_id,channel_id) VALUES(?,?) "
                "ON CONFLICT(guild_id) DO UPDATE SET channel_id=excluded.channel_id",
                (str(interaction.guild_id), str(channel.id) if channel else None),
            )
        await interaction.response.send_message(
            f"Logging channel set to {channel.mention}." if channel else "Logging disabled.",
            ephemeral=True,
        )

    @logs.command(name="toggle", description="Enable or disable a log category")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.choices(category=[app_commands.Choice(name=c.title(), value=c) for c in CATEGORIES])
    async def toggle(self, interaction: discord.Interaction, category: app_commands.Choice[str],
                     enabled: bool):
        with Database.get_connection() as db:
            row = db.execute("SELECT disabled_categories FROM log_settings WHERE guild_id=?",
                             (str(interaction.guild_id),)).fetchone()
            disabled = set((row["disabled_categories"] or "").split(",")) if row else set()
            if enabled:
                disabled.discard(category.value)
            else:
                disabled.add(category.value)
            db.execute(
                "INSERT INTO log_settings(guild_id,disabled_categories) VALUES(?,?) "
                "ON CONFLICT(guild_id) DO UPDATE SET disabled_categories=excluded.disabled_categories",
                (str(interaction.guild_id), ",".join(sorted(disabled))),
            )
        await interaction.response.send_message(
            f"{category.value.title()} logs {'enabled' if enabled else 'disabled'}.",
            ephemeral=True,
        )

    @logs.command(name="status", description="Show logging settings")
    @app_commands.guild_only()
    async def status(self, interaction: discord.Interaction):
        with Database.get_connection() as db:
            row = db.execute("SELECT * FROM log_settings WHERE guild_id=?",
                             (str(interaction.guild_id),)).fetchone()
        if not row:
            await interaction.response.send_message("Logging is not configured.", ephemeral=True)
        else:
            disabled = set((row["disabled_categories"] or "").split(","))
            enabled = [category for category in CATEGORIES if category not in disabled]
            channel = f"<#{row['channel_id']}>" if row["channel_id"] else "disabled"
            await interaction.response.send_message(
                f"Channel: {channel}\nEnabled: {', '.join(enabled) or 'none'}",
                ephemeral=True,
            )

    async def send(self, guild: discord.Guild, embed: discord.Embed, category: str):
        with Database.get_connection() as db:
            row = db.execute("SELECT channel_id,disabled_categories FROM log_settings WHERE guild_id=?",
                             (str(guild.id),)).fetchone()
        if not row or not row["channel_id"]:
            return
        disabled = set((row["disabled_categories"] or "").split(","))
        if category in disabled:
            return
        channel = guild.get_channel(int(row["channel_id"]))
        if isinstance(channel, discord.TextChannel):
            try:
                await channel.send(embed=embed)
            except discord.HTTPException:
                log.exception("Couldn't post a %s log for guild %s.", category, guild.id)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        embed = discord.Embed(title="Member joined", description=f"{member.mention} ({member.id})")
        await self.send(member.guild, embed, "members")

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        embed = discord.Embed(title="Member left", description=f"{member.mention} ({member.id})")
        await self.send(member.guild, embed, "members")


async def setup(bot: commands.Bot):
    await bot.add_cog(Logging(bot))

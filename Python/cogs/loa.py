import time
import discord
from discord import app_commands
from discord.ext import commands

from database import Database


def parse_duration(text: str) -> int | None:
    import re
    total = 0
    found = False
    for amount, unit in re.findall(r"(\d+)\s*([wdh])", text.lower()):
        found = True
        total += int(amount) * {"w": 604800, "d": 86400, "h": 3600}[unit]
    return total if found else None


class Loa(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    loa = app_commands.Group(name="loa", description="Manage leave of absence requests")

    @loa.command(name="request", description="Request leave of absence")
    @app_commands.guild_only()
    async def request(self, interaction: discord.Interaction, reason: str, duration: str,
                      ign: str | None = None, rank: str | None = None):
        seconds = parse_duration(duration)
        if seconds is None or seconds <= 0:
            await interaction.response.send_message("Use a duration such as `3d`, `1w` or `1w 2d`.",
                                                    ephemeral=True)
            return
        now = int(time.time())
        with Database.get_connection() as db:
            cursor = db.execute(
                "INSERT INTO loa_requests(guild_id,user_id,reason,ign,rank,duration_ms,status,"
                "created_at,ends_at,ended) VALUES(?,?,?,?,?,?,?,?,?,0)",
                (str(interaction.guild_id), str(interaction.user.id), reason, ign, rank,
                 seconds * 1000, "PENDING", now, (now + seconds) * 1000),
            )
        await interaction.response.send_message(
            f"LOA request **#{cursor.lastrowid}** submitted for {duration}.",
            ephemeral=True,
        )

    @loa.command(name="cancel", description="Cancel or end your leave")
    @app_commands.guild_only()
    async def cancel(self, interaction: discord.Interaction):
        with Database.get_connection() as db:
            db.execute("UPDATE loa_requests SET status='CANCELLED', ended=1 "
                       "WHERE guild_id=? AND user_id=? AND status='PENDING'",
                       (str(interaction.guild_id), str(interaction.user.id)))
            db.execute("UPDATE loa_requests SET status='ENDED', ended=1 "
                       "WHERE guild_id=? AND user_id=? AND status='APPROVED'",
                       (str(interaction.guild_id), str(interaction.user.id)))
        await interaction.response.send_message("Your LOA was cancelled or ended.", ephemeral=True)

    @loa.command(name="list", description="List pending leave requests")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def list_requests(self, interaction: discord.Interaction):
        with Database.get_connection() as db:
            rows = db.execute("SELECT id,user_id,reason,duration_ms FROM loa_requests "
                              "WHERE guild_id=? AND status='PENDING' ORDER BY id",
                              (str(interaction.guild_id),)).fetchall()
        if not rows:
            await interaction.response.send_message("No pending LOA requests.", ephemeral=True)
            return
        await interaction.response.send_message("\n".join(
            f"`#{row['id']}` <@{row['user_id']}> — {row['reason']} "
            f"(~{row['duration_ms'] // 86400000}d)"
            for row in rows
        ), ephemeral=True)

    @loa.command(name="setup", description="Configure leave of absence")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def setup(self, interaction: discord.Interaction, channel: discord.TextChannel,
                    loa_role: discord.Role | None = None,
                    min_reason: app_commands.Range[int, 1] = 30,
                    max_days: app_commands.Range[int, 1] = 90):
        with Database.get_connection() as db:
            db.execute(
                "INSERT INTO loa_settings(guild_id,channel_id,role_id,min_reason,max_days) "
                "VALUES(?,?,?,?,?) ON CONFLICT(guild_id) DO UPDATE SET "
                "channel_id=excluded.channel_id,role_id=excluded.role_id,"
                "min_reason=excluded.min_reason,max_days=excluded.max_days",
                (str(interaction.guild_id), str(channel.id),
                 str(loa_role.id) if loa_role else None, min_reason, max_days),
            )
        await interaction.response.send_message("LOA settings updated.", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Loa(bot))

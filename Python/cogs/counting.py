import discord
from discord import app_commands
from discord.ext import commands

from database import Database


class Counting(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._settings_cache: dict[str, dict | None] = {}

    def _settings_for(self, guild_id: str) -> dict | None:
        if guild_id not in self._settings_cache:
            with Database.get_connection() as db:
                row = db.execute("SELECT * FROM counting_settings WHERE guild_id=?",
                                 (guild_id,)).fetchone()
            self._settings_cache[guild_id] = dict(row) if row else None
        return self._settings_cache[guild_id]

    counting = app_commands.Group(name="counting", description="Manage the counting game")

    @counting.command(name="setup", description="Set the counting channel")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def setup(self, interaction: discord.Interaction, channel: discord.TextChannel,
                     reset_on_mistake: bool = False, allow_double: bool = False):
        with Database.get_connection() as db:
            db.execute(
                "INSERT INTO counting_settings (guild_id, channel_id, reset_on_mistake, allow_double) "
                "VALUES (?, ?, ?, ?) ON CONFLICT(guild_id) DO UPDATE SET "
                "channel_id=excluded.channel_id, reset_on_mistake=excluded.reset_on_mistake, "
                "allow_double=excluded.allow_double",
                (str(interaction.guild_id), str(channel.id), int(reset_on_mistake), int(allow_double)),
            )
        self._settings_cache.pop(str(interaction.guild_id), None)
        await interaction.response.send_message(f"Counting is now set to {channel.mention}.", ephemeral=True)

    @counting.command(name="status", description="Show the current count")
    @app_commands.guild_only()
    async def status(self, interaction: discord.Interaction):
        with Database.get_connection() as db:
            row = db.execute("SELECT current, high FROM counting_settings WHERE guild_id=?",
                              (str(interaction.guild_id),)).fetchone()
        if row is None:
            await interaction.response.send_message("Counting has not been set up.", ephemeral=True)
        else:
            await interaction.response.send_message(
                f"Current count: **{row['current']}** · High score: **{row['high']}**",
                ephemeral=True,
            )

    @counting.command(name="leaderboard", description="Show the top counters")
    @app_commands.guild_only()
    async def leaderboard(self, interaction: discord.Interaction):
        with Database.get_connection() as db:
            rows = db.execute(
                "SELECT user_id, correct FROM counting_users WHERE guild_id=? ORDER BY correct DESC LIMIT 10",
                (str(interaction.guild_id),),
            ).fetchall()
        if not rows:
            await interaction.response.send_message("No counters yet.", ephemeral=True)
            return
        await interaction.response.send_message(
            "\n".join(f"{i}. <@{row['user_id']}> — **{row['correct']}**" for i, row in enumerate(rows, 1)),
            ephemeral=True,
        )

    @counting.command(name="reset", description="Reset the count")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def reset(self, interaction: discord.Interaction):
        with Database.get_connection() as db:
            db.execute("UPDATE counting_settings SET current=0, last_user_id=NULL WHERE guild_id=?",
                       (str(interaction.guild_id),))
        settings = self._settings_for(str(interaction.guild_id))
        if settings is not None:
            settings["current"] = 0
            settings["last_user_id"] = None
        await interaction.response.send_message("Count reset.", ephemeral=True)

    @counting.command(name="set-number", description="Set the current count")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def set_number(self, interaction: discord.Interaction, number: app_commands.Range[int, 0]):
        with Database.get_connection() as db:
            db.execute("UPDATE counting_settings SET current=? WHERE guild_id=?",
                       (number, str(interaction.guild_id)))
        settings = self._settings_for(str(interaction.guild_id))
        if settings is not None:
            settings["current"] = number
        await interaction.response.send_message(f"Count set to **{number}**.", ephemeral=True)

    @counting.command(name="disable", description="Disable counting")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def disable(self, interaction: discord.Interaction):
        with Database.get_connection() as db:
            db.execute("DELETE FROM counting_settings WHERE guild_id=?", (str(interaction.guild_id),))
        self._settings_cache[str(interaction.guild_id)] = None
        await interaction.response.send_message("Counting disabled.", ephemeral=True)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or message.guild is None:
            return
        try:
            number = int(message.content.strip())
        except ValueError:
            return

        guild_id = str(message.guild.id)
        settings = self._settings_for(guild_id)
        if settings is None or str(message.channel.id) != settings["channel_id"]:
            return

        updated = dict(settings)
        action: str | None = None
        with Database.get_connection() as db:
            expected = settings["current"] + 1
            if number == expected and (settings["allow_double"] or settings["last_user_id"] != str(message.author.id)):
                high = max(settings["high"], number)
                db.execute("UPDATE counting_settings SET current=?, high=?, last_user_id=? WHERE guild_id=?",
                           (number, high, str(message.author.id), guild_id))
                db.execute(
                    "INSERT INTO counting_users(guild_id,user_id,correct,ruined) VALUES(?,?,1,0) "
                    "ON CONFLICT(guild_id,user_id) DO UPDATE SET correct=correct+1",
                    (guild_id, str(message.author.id)),
                )
                updated.update(current=number, high=high, last_user_id=str(message.author.id))
                action = "react"
            else:
                db.execute("UPDATE counting_settings SET current=?, last_user_id=NULL WHERE guild_id=?",
                           (0 if settings["reset_on_mistake"] else settings["current"], guild_id))
                db.execute(
                    "INSERT INTO counting_users(guild_id,user_id,correct,ruined) VALUES(?,?,0,1) "
                    "ON CONFLICT(guild_id,user_id) DO UPDATE SET ruined=ruined+1",
                    (guild_id, str(message.author.id)),
                )
                updated.update(
                    current=0 if settings["reset_on_mistake"] else settings["current"],
                    last_user_id=None,
                )
                action = "delete"
        self._settings_cache[guild_id] = updated

        if action == "react":
            await message.add_reaction("✅")
        elif action == "delete":
            await message.delete()


async def setup(bot: commands.Bot):
    await bot.add_cog(Counting(bot))

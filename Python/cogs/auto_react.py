import discord
from discord import app_commands
from discord.ext import commands

from database import Database


class AutoReact(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._rules_cache: dict[str, list[dict]] = {}

    def _rules_for(self, guild_id: str) -> list[dict]:
        if guild_id not in self._rules_cache:
            with Database.get_connection() as db:
                rows = db.execute("SELECT * FROM autoreact_rules WHERE guild_id=?",
                                  (guild_id,)).fetchall()
            self._rules_cache[guild_id] = [dict(row) for row in rows]
        return self._rules_cache[guild_id]

    autoreact = app_commands.Group(name="autoreact", description="Manage automatic reactions")

    @autoreact.command(name="add", description="Add an automatic reaction rule")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def add(self, interaction: discord.Interaction, emojis: str,
                  channel: discord.TextChannel | None = None,
                  keyword: str | None = None, include_bots: bool = False):
        if interaction.guild is None:
            return
        emoji_list = emojis.split()[:5]
        if not emoji_list:
            await interaction.response.send_message("Provide at least one emoji.", ephemeral=True)
            return
        keyword = keyword.strip().lower() if keyword else None
        if keyword == "":
            await interaction.response.send_message("A keyword cannot be blank.", ephemeral=True)
            return
        kind = "KEYWORD" if keyword else "ALL"
        with Database.get_connection() as db:
            count = db.execute("SELECT COUNT(*) FROM autoreact_rules WHERE guild_id=?",
                               (str(interaction.guild.id),)).fetchone()[0]
            if count >= 25:
                await interaction.response.send_message("This server already has 25 rules.", ephemeral=True)
                return
            cursor = db.execute(
                "INSERT INTO autoreact_rules(guild_id,channel_id,emojis,kind,keyword,include_bots) "
                "VALUES(?,?,?,?,?,?)",
                (str(interaction.guild.id), str(channel.id) if channel else None,
                 " ".join(emoji_list), kind, keyword, int(include_bots)),
            )
        self._rules_cache.pop(str(interaction.guild.id), None)
        await interaction.response.send_message(f"Created rule **#{cursor.lastrowid}**.", ephemeral=True)

    @autoreact.command(name="list", description="List automatic reaction rules")
    @app_commands.guild_only()
    async def list_rules(self, interaction: discord.Interaction):
        with Database.get_connection() as db:
            rows = db.execute("SELECT id, emojis, kind, keyword FROM autoreact_rules WHERE guild_id=?",
                              (str(interaction.guild_id),)).fetchall()
        if not rows:
            await interaction.response.send_message("No auto-reaction rules.", ephemeral=True)
        else:
            await interaction.response.send_message("\n".join(
                f"`#{row['id']}` {row['emojis']} · {row['kind'].lower()}"
                + (f" · {row['keyword']}" if row["keyword"] else "")
                for row in rows
            ), ephemeral=True)

    @autoreact.command(name="remove", description="Remove an automatic reaction rule")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def remove(self, interaction: discord.Interaction, rule_id: int):
        with Database.get_connection() as db:
            db.execute("DELETE FROM autoreact_rules WHERE id=? AND guild_id=?",
                       (rule_id, str(interaction.guild_id)))
        self._rules_cache.pop(str(interaction.guild_id), None)
        await interaction.response.send_message(f"Removed rule **#{rule_id}**.", ephemeral=True)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.guild is None:
            return
        rows = self._rules_for(str(message.guild.id))
        for row in rows:
            if row["channel_id"] and row["channel_id"] != str(message.channel.id):
                continue
            if message.author.bot and not row["include_bots"]:
                continue
            if row["kind"] == "KEYWORD" and row["keyword"] not in message.content.lower():
                continue
            for emoji in row["emojis"].split()[:5]:
                try:
                    await message.add_reaction(emoji)
                except discord.HTTPException:
                    continue


async def setup(bot: commands.Bot):
    await bot.add_cog(AutoReact(bot))

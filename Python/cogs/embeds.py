import discord
from discord import app_commands
from discord.ext import commands

from database import Database
from config.configManager import default_embed_colour


class Embeds(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    embed = app_commands.Group(name="embed", description="Manage saved embeds")

    @embed.command(name="create", description="Create a saved embed")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def create(self, interaction: discord.Interaction, name: str, title: str,
                     description: str, footer: str | None = None):
        with Database.get_connection() as db:
            cursor = db.execute(
                "INSERT INTO embeds(guild_id,name,title,description,footer_text,colour) "
                "VALUES(?,?,?,?,?,?)",
                (str(interaction.guild_id), name, title, description, footer,
                 default_embed_colour()),
            )
        await interaction.response.send_message(f"Created embed `{name}` (#{cursor.lastrowid}).",
                                                ephemeral=True)

    @embed.command(name="send", description="Send a saved embed")
    @app_commands.guild_only()
    async def send(self, interaction: discord.Interaction, name: str,
                   channel: discord.TextChannel | None = None):
        with Database.get_connection() as db:
            row = db.execute("SELECT * FROM embeds WHERE guild_id=? AND name=?",
                             (str(interaction.guild_id), name)).fetchone()
            fields = db.execute("SELECT * FROM embed_fields WHERE embed_id=? ORDER BY field_position",
                                (row["id"],)).fetchall() if row else []
        if not row:
            await interaction.response.send_message("Embed not found.", ephemeral=True)
            return
        colour = discord.Colour.from_str(row["colour"]) if row["colour"] else discord.Colour.blurple()
        embed = discord.Embed(title=row["title"], description=row["description"], colour=colour)
        if row["footer_text"]:
            embed.set_footer(text=row["footer_text"])
        if row["image_url"]:
            embed.set_image(url=row["image_url"])
        if row["thumbnail_url"]:
            embed.set_thumbnail(url=row["thumbnail_url"])
        for field in fields:
            embed.add_field(name=field["field_name"], value=field["field_value"],
                            inline=bool(field["is_inline"]))
        if channel:
            await channel.send(embed=embed)
            await interaction.response.send_message(f"Sent embed `{name}` to {channel.mention}.", ephemeral=True)
        else:
            await interaction.response.send_message(embed=embed)

    @embed.command(name="delete", description="Delete a saved embed")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def delete(self, interaction: discord.Interaction, name: str):
        with Database.get_connection() as db:
            db.execute("DELETE FROM embeds WHERE guild_id=? AND name=?",
                       (str(interaction.guild_id), name))
        await interaction.response.send_message(f"Deleted embed `{name}`.", ephemeral=True)


class Rules(commands.Cog):
    rules = app_commands.Group(name="rules", description="Manage server rules")

    @rules.command(name="select", description="Select saved embeds as the rules")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def select(self, interaction: discord.Interaction, first: str, second: str | None = None,
                     third: str | None = None, fourth: str | None = None, fifth: str | None = None):
        names = [name for name in (first, second, third, fourth, fifth) if name]
        with Database.get_connection() as db:
            db.execute("DELETE FROM guild_rule_embeds WHERE guild_id=?", (str(interaction.guild_id),))
            db.execute("DELETE FROM guild_rules WHERE guild_id=?", (str(interaction.guild_id),))
            for position, name in enumerate(names, 1):
                row = db.execute("SELECT id FROM embeds WHERE guild_id=? AND name=?",
                                 (str(interaction.guild_id), name)).fetchone()
                if row:
                    db.execute(
                        "INSERT INTO guild_rule_embeds(guild_id,position,embed_id) VALUES(?,?,?)",
                        (str(interaction.guild_id), position, row["id"]),
                    )
        await interaction.response.send_message("Server rules updated.", ephemeral=True)


class DirectMessages(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="dm", description="Send a private message to a member")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def dm(self, interaction: discord.Interaction, user: discord.Member,
                 message: str | None = None, embed_name: str | None = None):
        content = message
        embed = None
        if embed_name:
            with Database.get_connection() as db:
                row = db.execute("SELECT title,description,colour FROM embeds WHERE guild_id=? AND name=?",
                                 (str(interaction.guild_id), embed_name)).fetchone()
            if not row:
                await interaction.response.send_message("Embed not found.", ephemeral=True)
                return
            embed = discord.Embed(title=row["title"], description=row["description"],
                                  color=discord.Colour.from_str(row["colour"]) if row["colour"] else discord.Colour.blurple())
        if not content and embed is None:
            await interaction.response.send_message("Provide a message or embed.", ephemeral=True)
            return
        try:
            await user.send(content=content, embed=embed)
        except discord.HTTPException:
            await interaction.response.send_message("Couldn't send that DM.", ephemeral=True)
            return
        await interaction.response.send_message(f"Sent a DM to {user.mention}.", ephemeral=True)

    @app_commands.command(name="dm-announcement", description="DM every non-bot member")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def dm_announcement(self, interaction: discord.Interaction, message: str | None = None,
                              embed_name: str | None = None):
        guild = interaction.guild
        assert guild is not None
        embed = None
        if embed_name:
            with Database.get_connection() as db:
                row = db.execute("SELECT title,description,colour FROM embeds WHERE guild_id=? AND name=?",
                                 (str(guild.id), embed_name)).fetchone()
            if not row:
                await interaction.response.send_message("Embed not found.", ephemeral=True)
                return
            embed = discord.Embed(title=row["title"], description=row["description"],
                                  color=discord.Colour.from_str(row["colour"]) if row["colour"] else discord.Colour.blurple())
        if not message and embed is None:
            await interaction.response.send_message("Provide a message or embed.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        sent = 0
        for member in guild.members:
            if member.bot:
                continue
            try:
                await member.send(content=message, embed=embed)
                sent += 1
            except discord.HTTPException:
                pass
        await interaction.followup.send(f"Sent DM announcements to **{sent}** members.", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Embeds(bot))
    await bot.add_cog(Rules(bot))
    await bot.add_cog(DirectMessages(bot))

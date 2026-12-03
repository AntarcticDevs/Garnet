import discord
from discord import app_commands
from discord.ext import commands
import sqlite3

from database import Database


class Tags(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    tag = app_commands.Group(name="tag", description="Manage custom tags")

    @tag.command(name="list", description="List tags")
    @app_commands.guild_only()
    async def list_tags(self, interaction: discord.Interaction):
        with Database.get_connection() as db:
            rows = db.execute("SELECT name, uses FROM tags WHERE guild_id=? ORDER BY name",
                              (str(interaction.guild_id),)).fetchall()
        if not rows:
            await interaction.response.send_message("No tags have been created.", ephemeral=True)
            return
        await interaction.response.send_message(
            "\n".join(f"`{row['name']}` — {row['uses']} uses" for row in rows),
            ephemeral=True,
        )

    @tag.command(name="use", description="Use a tag")
    @app_commands.guild_only()
    @app_commands.describe(name="The tag name")
    async def use_tag(self, interaction: discord.Interaction, name: str):
        with Database.get_connection() as db:
            row = db.execute("SELECT content FROM tags WHERE guild_id=? AND lower(name)=lower(?)",
                             (str(interaction.guild_id), name)).fetchone()
            if row:
                db.execute("UPDATE tags SET uses=uses+1 WHERE guild_id=? AND lower(name)=lower(?)",
                           (str(interaction.guild_id), name))
        if not row:
            await interaction.response.send_message("Tag not found.", ephemeral=True)
        else:
            await interaction.response.send_message(row["content"] or "This tag has no text.")

    @tag.command(name="create", description="Create a tag")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def create(self, interaction: discord.Interaction, name: str, content: str):
        with Database.get_connection() as db:
            try:
                db.execute(
                    "INSERT INTO tags(guild_id,name,content,uses,created_by,created_at) "
                    "VALUES(?,?,?,?,?,?)",
                    (str(interaction.guild_id), name.lower(), content, 0, str(interaction.user.id),
                     int(discord.utils.utcnow().timestamp())),
                )
            except sqlite3.IntegrityError:
                await interaction.response.send_message("A tag with that name already exists.", ephemeral=True)
                return
        await interaction.response.send_message(f"Created tag `{name.lower()}`.", ephemeral=True)

    @tag.command(name="delete", description="Delete a tag")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def delete(self, interaction: discord.Interaction, name: str):
        with Database.get_connection() as db:
            db.execute("DELETE FROM tags WHERE guild_id=? AND lower(name)=lower(?)",
                       (str(interaction.guild_id), name))
        await interaction.response.send_message(f"Deleted tag `{name.lower()}`.", ephemeral=True)

    @tag.command(name="prefix", description="Show or change the prefix")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def prefix(self, interaction: discord.Interaction, prefix: str | None = None):
        if prefix is None:
            with Database.get_connection() as db:
                row = db.execute("SELECT prefix FROM tag_settings WHERE guild_id=?",
                                 (str(interaction.guild_id),)).fetchone()
            await interaction.response.send_message(f"Tag prefix: `{row['prefix'] if row and row['prefix'] else '!'}`",
                                                    ephemeral=True)
            return
        if len(prefix) > 16:
            await interaction.response.send_message("The prefix must be 16 characters or fewer.", ephemeral=True)
            return
        with Database.get_connection() as db:
            db.execute("INSERT INTO tag_settings(guild_id,prefix) VALUES(?,?) "
                       "ON CONFLICT(guild_id) DO UPDATE SET prefix=excluded.prefix",
                       (str(interaction.guild_id), prefix))
        await interaction.response.send_message(f"Tag prefix set to `{prefix}`.", ephemeral=True)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or message.guild is None:
            return
        with Database.get_connection() as db:
            row = db.execute("SELECT prefix FROM tag_settings WHERE guild_id=?",
                             (str(message.guild.id),)).fetchone()
        prefix = row["prefix"] if row and row["prefix"] else "!"
        if not message.content.startswith(prefix):
            return
        name = message.content[len(prefix):].strip().split(maxsplit=1)[0].lower()
        if not name:
            return
        with Database.get_connection() as db:
            tag = db.execute("SELECT content FROM tags WHERE guild_id=? AND name=?",
                             (str(message.guild.id), name)).fetchone()
            if tag:
                db.execute("UPDATE tags SET uses=uses+1 WHERE guild_id=? AND name=?",
                           (str(message.guild.id), name))
        if tag:
            await message.reply(tag["content"] or "This tag has no text()", mention_author=False)


async def setup(bot: commands.Bot):
    await bot.add_cog(Tags(bot))

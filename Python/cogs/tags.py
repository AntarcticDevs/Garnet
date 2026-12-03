import logging
import re
import sqlite3
import time

import discord
from discord import app_commands
from discord.ext import commands

from database import Database

log = logging.getLogger(__name__)
TAG_NAME = re.compile(r"^[a-z0-9_-]{1,32}$")
TAG_PREFIX_DEFAULT = "!"


class Tags(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._prefix_cache: dict[str, str] = {}

    async def cog_load(self):
        with Database.get_connection() as db:
            rows = db.execute("SELECT guild_id,prefix FROM tag_settings").fetchall()
        self._prefix_cache = {
            row["guild_id"]: row["prefix"] or TAG_PREFIX_DEFAULT
            for row in rows
        }

    tag = app_commands.Group(name="tag", description="Manage custom tags")

    @staticmethod
    def _format_text(text: str | None, guild: discord.Guild, member: discord.Member) -> str | None:
        if text is None:
            return None
        return (
            text.replace("{user}", member.display_name)
            .replace("{username}", member.name)
            .replace("{user_mention}", member.mention)
            .replace("{server}", guild.name)
            .replace("{member_count}", str(guild.member_count or 0))
        )

    @classmethod
    def _render_embed(
        cls,
        embed_id: int,
        guild: discord.Guild,
        member: discord.Member,
    ) -> discord.Embed | None:
        with Database.get_connection() as db:
            row = db.execute(
                "SELECT * FROM embeds WHERE id=? AND guild_id=?",
                (embed_id, str(guild.id)),
            ).fetchone()
            if row is None:
                return None
            fields = db.execute(
                "SELECT * FROM embed_fields WHERE embed_id=? ORDER BY field_position",
                (embed_id,),
            ).fetchall()

        try:
            colour = discord.Colour.from_str(row["colour"]) if row["colour"] else discord.Colour.blurple()
        except ValueError:
            log.warning("Saved embed %s has an invalid colour; using the default.", embed_id)
            colour = discord.Colour.blurple()

        embed = discord.Embed(
            title=cls._format_text(row["title"], guild, member),
            description=cls._format_text(row["description"], guild, member),
            colour=colour,
        )
        if row["footer_text"]:
            embed.set_footer(
                text=cls._format_text(row["footer_text"], guild, member),
                icon_url=row["footer_image"] or None,
            )
        if row["author_text"]:
            embed.set_author(
                name=cls._format_text(row["author_text"], guild, member),
                icon_url=row["author_image"] or None,
            )
        if row["image_url"]:
            embed.set_image(url=row["image_url"])
        if row["thumbnail_url"]:
            embed.set_thumbnail(url=row["thumbnail_url"])
        for field in fields:
            embed.add_field(
                name=cls._format_text(field["field_name"], guild, member) or "\u200b",
                value=cls._format_text(field["field_value"], guild, member) or "\u200b",
                inline=bool(field["is_inline"]),
            )
        return embed

    @staticmethod
    def _has_required_role(member: discord.Member, tag_row: sqlite3.Row) -> bool:
        required_role_id = tag_row["required_role_id"]
        return not required_role_id or any(
            str(role.id) == str(required_role_id) for role in member.roles
        )

    async def _send_tag(
        self,
        guild: discord.Guild,
        member: discord.Member,
        tag_row: sqlite3.Row,
        *,
        interaction: discord.Interaction | None = None,
        message: discord.Message | None = None,
    ) -> None:
        content = self._format_text(tag_row["content"], guild, member)
        embed = self._render_embed(tag_row["embed_id"], guild, member) if tag_row["embed_id"] else None
        if not content and embed is None:
            if interaction is not None:
                await interaction.response.send_message(
                    "This tag has no available text or saved embed.",
                    ephemeral=True,
                )
            elif message is not None:
                await message.reply("This tag has no available text or saved embed.", mention_author=False)
            return
        if interaction is not None:
            await interaction.response.send_message(
                content=content,
                embed=embed,
                allowed_mentions=discord.AllowedMentions(
                    users=[member],
                    roles=False,
                    everyone=False,
                ),
            )
        elif message is not None:
            await message.reply(
                content=content,
                embed=embed,
                allowed_mentions=discord.AllowedMentions(
                    users=[member],
                    roles=False,
                    everyone=False,
                ),
                mention_author=False,
            )

    @tag.command(name="create", description="Create a tag with text, a saved embed, or both")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def create(
        self,
        interaction: discord.Interaction,
        name: str,
        content: app_commands.Range[str, 1, 2000] | None = None,
        embed_name: str | None = None,
        required_role: discord.Role | None = None,
    ):
        assert interaction.guild_id is not None
        normalized_name = name.lower()
        if not TAG_NAME.fullmatch(normalized_name):
            await interaction.response.send_message(
                "Tag names must be 1-32 characters: letters, numbers, `_` or `-`.",
                ephemeral=True,
            )
            return

        embed_id = None
        if embed_name:
            with Database.get_connection() as db:
                embed_row = db.execute(
                    "SELECT id FROM embeds WHERE guild_id=? AND name=? ORDER BY id LIMIT 1",
                    (str(interaction.guild_id), embed_name),
                ).fetchone()
            if embed_row is None:
                await interaction.response.send_message("Saved embed not found.", ephemeral=True)
                return
            embed_id = embed_row["id"]
        if not content and embed_id is None:
            await interaction.response.send_message(
                "Provide tag text, a saved embed, or both.",
                ephemeral=True,
            )
            return

        try:
            with Database.get_connection() as db:
                db.execute(
                    """
                    INSERT INTO tags
                        (guild_id,name,content,embed_id,required_role_id,created_by,created_at)
                    VALUES (?,?,?,?,?,?,?)
                    """,
                    (
                        str(interaction.guild_id),
                        normalized_name,
                        content,
                        embed_id,
                        str(required_role.id) if required_role else None,
                        str(interaction.user.id),
                        int(time.time()),
                    ),
                )
        except sqlite3.IntegrityError:
            await interaction.response.send_message(
                f"A tag named `{normalized_name}` already exists.",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(f"Created tag `{normalized_name}`.", ephemeral=True)

    @tag.command(name="edit", description="Edit a tag's text, embed, or access role")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def edit(
        self,
        interaction: discord.Interaction,
        name: str,
        content: app_commands.Range[str, 1, 2000] | None = None,
        embed_name: str | None = None,
        required_role: discord.Role | None = None,
        clear_text: bool = False,
        clear_embed: bool = False,
        clear_required_role: bool = False,
    ):
        assert interaction.guild_id is not None
        with Database.get_connection() as db:
            tag_row = db.execute(
                "SELECT * FROM tags WHERE guild_id=? AND name=?",
                (str(interaction.guild_id), name.lower()),
            ).fetchone()
        if tag_row is None:
            await interaction.response.send_message("Tag not found.", ephemeral=True)
            return
        if clear_embed and embed_name:
            await interaction.response.send_message(
                "Choose either a saved embed or clear_embed, not both.",
                ephemeral=True,
            )
            return
        if clear_required_role and required_role:
            await interaction.response.send_message(
                "Choose either a role or clear_required_role, not both.",
                ephemeral=True,
            )
            return

        embed_id = tag_row["embed_id"]
        if clear_embed:
            embed_id = None
        elif embed_name:
            with Database.get_connection() as db:
                embed_row = db.execute(
                    "SELECT id FROM embeds WHERE guild_id=? AND name=? ORDER BY id LIMIT 1",
                    (str(interaction.guild_id), embed_name),
                ).fetchone()
            if embed_row is None:
                await interaction.response.send_message("Saved embed not found.", ephemeral=True)
                return
            embed_id = embed_row["id"]

        updated_content = None if clear_text else (content if content is not None else tag_row["content"])
        if not updated_content and embed_id is None:
            await interaction.response.send_message(
                "A tag must contain text, a saved embed, or both.",
                ephemeral=True,
            )
            return

        required_role_id = tag_row["required_role_id"]
        if clear_required_role:
            required_role_id = None
        elif required_role:
            required_role_id = str(required_role.id)

        with Database.get_connection() as db:
            db.execute(
                """
                UPDATE tags SET content=?,embed_id=?,required_role_id=?
                WHERE guild_id=? AND name=?
                """,
                (
                    updated_content,
                    embed_id,
                    required_role_id,
                    str(interaction.guild_id),
                    name.lower(),
                ),
            )
        await interaction.response.send_message(f"Updated tag `{name.lower()}`.", ephemeral=True)

    @tag.command(name="delete", description="Delete a tag")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def delete(self, interaction: discord.Interaction, name: str):
        assert interaction.guild_id is not None
        with Database.get_connection() as db:
            cursor = db.execute(
                "DELETE FROM tags WHERE guild_id=? AND name=?",
                (str(interaction.guild_id), name.lower()),
            )
        if cursor.rowcount == 0:
            await interaction.response.send_message("Tag not found.", ephemeral=True)
            return
        await interaction.response.send_message(f"Deleted tag `{name.lower()}`.", ephemeral=True)

    @tag.command(name="use", description="Use a tag")
    @app_commands.guild_only()
    async def use(self, interaction: discord.Interaction, name: str):
        assert interaction.guild is not None
        member = interaction.user
        if not isinstance(member, discord.Member):
            await interaction.response.send_message("This command is only available to server members.", ephemeral=True)
            return
        with Database.get_connection() as db:
            row = db.execute(
                "SELECT * FROM tags WHERE guild_id=? AND name=?",
                (str(interaction.guild.id), name.lower()),
            ).fetchone()
        if row is None:
            await interaction.response.send_message("Tag not found.", ephemeral=True)
            return
        if not self._has_required_role(member, row):
            await interaction.response.send_message(
                "You don't have the role required to use this tag.",
                ephemeral=True,
            )
            return
        with Database.get_connection() as db:
            db.execute("UPDATE tags SET uses=uses+1 WHERE id=?", (row["id"],))
        await self._send_tag(interaction.guild, member, row, interaction=interaction)

    @tag.command(name="list", description="List this server's tags")
    @app_commands.guild_only()
    async def list_tags(self, interaction: discord.Interaction):
        assert interaction.guild_id is not None
        with Database.get_connection() as db:
            rows = db.execute(
                "SELECT name,content,embed_id,required_role_id FROM tags "
                "WHERE guild_id=? ORDER BY name LIMIT 25",
                (str(interaction.guild_id),),
            ).fetchall()
        if not rows:
            await interaction.response.send_message("No tags are configured.", ephemeral=True)
            return
        lines = [
            f"`{row['name']}` — "
            f"{'text + embed' if row['content'] and row['embed_id'] else 'embed' if row['embed_id'] else 'text'}"
            + (f" · <@&{row['required_role_id']}>" if row["required_role_id"] else "")
            for row in rows
        ]
        await interaction.response.send_message(
            "\n".join(lines),
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @tag.command(name="prefix", description="Set this server's text-tag prefix")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def set_prefix(
        self,
        interaction: discord.Interaction,
        prefix: app_commands.Range[str, 1, 8],
    ):
        assert interaction.guild_id is not None
        with Database.get_connection() as db:
            db.execute(
                """
                INSERT INTO tag_settings(guild_id,prefix) VALUES(?,?)
                ON CONFLICT(guild_id) DO UPDATE SET prefix=excluded.prefix
                """,
                (str(interaction.guild_id), prefix),
            )
        self._prefix_cache[str(interaction.guild_id)] = prefix
        await interaction.response.send_message(f"Tag prefix set to `{prefix}`.", ephemeral=True)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.guild is None or message.author.bot or not isinstance(message.author, discord.Member):
            return
        prefix = self._prefix_cache.get(str(message.guild.id), TAG_PREFIX_DEFAULT)
        if message.content.startswith(prefix):
            body = message.content[len(prefix):].strip()
            if not body:
                return
            name = body.split(maxsplit=1)[0].lower()
        else:
            return
        with Database.get_connection() as db:
            row = db.execute(
                "SELECT * FROM tags WHERE guild_id=? AND name=?",
                (str(message.guild.id), name),
            ).fetchone()
            if row is None:
                return
            if self._has_required_role(message.author, row):
                db.execute("UPDATE tags SET uses=uses+1 WHERE id=?", (row["id"],))
            else:
                row = None

        if row is None:
            return
        await self._send_tag(message.guild, message.author, row, message=message)


async def setup(bot: commands.Bot):
    await bot.add_cog(Tags(bot))

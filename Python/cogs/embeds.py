import asyncio
import logging
import sqlite3

import discord
from discord import app_commands
from discord.ext import commands

from database import Database
from config.configManager import default_embed_colour

log = logging.getLogger(__name__)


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
            duplicate = db.execute(
                "SELECT 1 FROM embeds WHERE guild_id=? AND name=? LIMIT 1",
                (str(interaction.guild_id), name),
            ).fetchone()
            cursor = None
            if not duplicate:
                cursor = db.execute(
                    "INSERT INTO embeds(guild_id,name,title,description,footer_text,colour) "
                    "VALUES(?,?,?,?,?,?)",
                    (str(interaction.guild_id), name, title, description, footer,
                     default_embed_colour()),
                )
        if duplicate:
            await interaction.response.send_message(
                f"An embed named `{name}` already exists. Delete it before creating another.",
                ephemeral=True,
            )
            return
        assert cursor is not None
        await interaction.response.send_message(f"Created embed `{name}` (#{cursor.lastrowid}).",
                                                ephemeral=True)

    @embed.command(name="send", description="Send a saved embed")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def send(self, interaction: discord.Interaction, name: str,
                   channel: discord.TextChannel | None = None):
        with Database.get_connection() as db:
            row = db.execute("SELECT * FROM embeds WHERE guild_id=? AND name=? ORDER BY id LIMIT 1",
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
            row = db.execute("SELECT id FROM embeds WHERE guild_id=? AND name=? ORDER BY id LIMIT 1",
                             (str(interaction.guild_id), name)).fetchone()
            if row:
                db.execute("DELETE FROM embeds WHERE id=?", (row["id"],))
        if not row:
            await interaction.response.send_message("Embed not found.", ephemeral=True)
            return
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
        missing_name = None
        with Database.get_connection() as db:
            embed_ids = []
            for name in names:
                row = db.execute("SELECT id FROM embeds WHERE guild_id=? AND name=?",
                                 (str(interaction.guild_id), name)).fetchone()
                if not row:
                    missing_name = name
                    break
                embed_ids.append(row["id"])
            if missing_name is None:
                db.execute("DELETE FROM guild_rule_embeds WHERE guild_id=?", (str(interaction.guild_id),))
                db.execute("DELETE FROM guild_rules WHERE guild_id=?", (str(interaction.guild_id),))
                for position, embed_id in enumerate(embed_ids, 1):
                    db.execute(
                        "INSERT INTO guild_rule_embeds(guild_id,position,embed_id) VALUES(?,?,?)",
                        (str(interaction.guild_id), position, embed_id),
                    )
        if missing_name is not None:
            await interaction.response.send_message(
                f"Saved embed `{missing_name}` was not found. Existing rules were not changed.",
                ephemeral=True,
            )
            return
        await interaction.response.send_message("Server rules updated.", ephemeral=True)


class DirectMessages(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        try:
            Database.set_dm_consent(str(member.guild.id), str(member.id), False)
        except sqlite3.Error:
            log.exception("Couldn't clear DM consent for a departed member")

    @app_commands.command(name="dm-consent", description="Opt in or out of server DMs")
    @app_commands.guild_only()
    async def dm_consent(self, interaction: discord.Interaction, enabled: bool):
        assert interaction.guild_id is not None
        try:
            Database.set_dm_consent(str(interaction.guild_id), str(interaction.user.id), enabled)
        except sqlite3.Error:
            log.exception("Couldn't save member DM consent")
            await interaction.response.send_message(
                "Couldn't save your DM preference. Please try again.",
                ephemeral=True,
            )
            return
        state = "opted in to" if enabled else "opted out of"
        await interaction.response.send_message(
            f"You have {state} server DMs. You can change this setting at any time.",
            ephemeral=True,
        )

    @app_commands.command(name="dm", description="Send a private message to a member")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def dm(self, interaction: discord.Interaction, user: discord.Member,
                 message: str | None = None, embed_name: str | None = None):
        assert interaction.guild_id is not None
        try:
            has_consent = Database.has_dm_consent(str(interaction.guild_id), str(user.id))
        except sqlite3.Error:
            log.exception("Couldn't verify member DM consent")
            await interaction.response.send_message(
                "Couldn't verify the member's DM preference, so no message was sent.",
                ephemeral=True,
            )
            return
        if not has_consent:
            await interaction.response.send_message(
                f"{user.mention} has not opted in to server DMs.",
                ephemeral=True,
            )
            return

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
            audit_id = Database.start_dm_audit(
                str(interaction.guild_id),
                str(interaction.user.id),
                "DIRECT",
                1,
                str(user.id),
            )
        except sqlite3.Error:
            log.exception("Couldn't create DM audit record")
            await interaction.response.send_message(
                "Couldn't record the DM audit entry, so no message was sent.",
                ephemeral=True,
            )
            return
        try:
            await user.send(content=content, embed=embed)
        except discord.HTTPException:
            audit_updated = self._record_attempt(audit_id, False)
            response = "Couldn't send that DM."
            if not audit_updated:
                response += " Its audit status could not be updated."
            await interaction.response.send_message(response, ephemeral=True)
            return
        audit_updated = self._record_attempt(audit_id, True)
        response = f"Sent a DM to {user.mention}."
        if not audit_updated:
            response += " Its audit status could not be updated."
        await interaction.response.send_message(response, ephemeral=True)

    @app_commands.command(name="dm-announcement", description="Message opted-in members after confirmation")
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
        try:
            opted_in_ids = Database.opted_in_dm_user_ids(str(guild.id))
        except sqlite3.Error:
            log.exception("Couldn't load opted-in members")
            await interaction.response.send_message(
                "Couldn't verify member preferences, so no messages were sent.",
                ephemeral=True,
            )
            return
        recipients = [
            member for member in guild.members
            if not member.bot and str(member.id) in opted_in_ids
        ]
        if not recipients:
            await interaction.response.send_message(
                "No non-bot members have opted in to server DMs.",
                ephemeral=True,
            )
            return

        async def confirm(confirmation: discord.Interaction):
            try:
                current_opted_in_ids = Database.opted_in_dm_user_ids(str(guild.id))
            except sqlite3.Error:
                log.exception("Couldn't recheck opted-in members")
                await confirmation.followup.send(
                    "Couldn't verify member preferences, so no DMs were sent.",
                    ephemeral=True,
                )
                return
            confirmed_recipients = [
                member for member in recipients
                if str(member.id) in current_opted_in_ids
                and guild.get_member(member.id) is not None
            ]
            if not confirmed_recipients:
                await confirmation.followup.send(
                    "No members remain opted in, so no DMs were sent.",
                    ephemeral=True,
                )
                return

            try:
                audit_id = Database.start_dm_audit(
                    str(guild.id),
                    str(confirmation.user.id),
                    "ANNOUNCEMENT",
                    len(confirmed_recipients),
                )
            except sqlite3.Error:
                log.exception("Couldn't create DM announcement audit record")
                await confirmation.followup.send(
                    "Couldn't record the audit entry, so no DMs were sent.",
                    ephemeral=True,
                )
                return

            await confirmation.followup.send(
                f"Announcement started for **{len(confirmed_recipients)}** opted-in members. "
                "Delivery results are recorded in the audit log.",
                ephemeral=True,
            )
            task = asyncio.create_task(
                self._send_announcement(confirmed_recipients, message, embed, audit_id)
            )
            task.add_done_callback(self._log_announcement_failure)

        view = AnnouncementConfirmationView(interaction.user.id, confirm)
        await interaction.response.send_message(
            f"This will DM **{len(recipients)}** opted-in non-bot members. Confirm to proceed.",
            view=view,
            ephemeral=True,
        )

    @staticmethod
    async def _send_announcement(
        recipients: list[discord.Member],
        message: str | None,
        embed: discord.Embed | None,
        audit_id: int,
    ) -> None:
        delivered = 0
        failed = 0
        for member in recipients:
            try:
                await member.send(content=message, embed=embed)
            except discord.HTTPException:
                failed += 1
                DirectMessages._record_attempt(audit_id, False)
            else:
                delivered += 1
                DirectMessages._record_attempt(audit_id, True)
        log.info(
            "DM announcement audit %s completed: delivered=%s failed=%s",
            audit_id,
            delivered,
            failed,
        )

    @staticmethod
    def _record_attempt(audit_id: int, delivered: bool) -> bool:
        try:
            Database.complete_dm_audit_attempt(audit_id, delivered)
            return True
        except sqlite3.Error:
            log.exception("Couldn't update DM audit entry %s", audit_id)
            return False

    @staticmethod
    def _log_announcement_failure(task: asyncio.Task[None]) -> None:
        if task.cancelled():
            log.error("DM announcement background task was cancelled")
        elif exception := task.exception():
            log.error("DM announcement background task failed", exc_info=exception)


class AnnouncementConfirmationView(discord.ui.View):
    def __init__(self, owner_id: int, confirm_callback):
        super().__init__(timeout=120)
        self.owner_id = owner_id
        self.confirm_callback = confirm_callback

    @discord.ui.button(label="Confirm announcement", style=discord.ButtonStyle.danger)
    async def confirm(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                "Only the administrator who started this announcement can confirm it.",
                ephemeral=True,
            )
            return
        self.stop()
        await interaction.response.edit_message(
            content="Announcement confirmed. Starting delivery...",
            view=None,
        )
        await self.confirm_callback(interaction)


async def setup(bot: commands.Bot):
    await bot.add_cog(Embeds(bot))
    await bot.add_cog(Rules(bot))
    await bot.add_cog(DirectMessages(bot))

import logging
import re
import sqlite3
import time

import discord
from discord import app_commands
from discord.ext import commands, tasks

from database import Database

log = logging.getLogger(__name__)
_DURATION_PARTS = re.compile(r"(\d{1,6})\s*([mhdw])")
_DURATION_WHOLE = re.compile(r"^(?:\s*\d{1,6}\s*[mhdw]\s*)+$")
_PENDING = "PENDING"
_APPROVED = "APPROVED"
_DENIED = "DENIED"
_CANCELLED = "CANCELLED"
_GREY = discord.Colour(0x99AAB5)


def format_duration(seconds: int) -> str:
    parts = []
    for unit, size in (("week", 604800), ("day", 86400), ("hour", 3600), ("minute", 60)):
        amount, seconds = divmod(seconds, size)
        if amount:
            parts.append(f"{amount} {unit}{'' if amount == 1 else 's'}")
    return " ".join(parts) or "less than a minute"


def parse_duration(text: str) -> int | None:
    value = text.lower().strip()
    if not _DURATION_WHOLE.fullmatch(value):
        return None
    total = 0
    units = {"m": 60, "h": 3600, "d": 86400, "w": 604800}
    for amount_text, unit in _DURATION_PARTS.findall(value):
        total += int(amount_text) * units[unit]
        if total > (2**63 - 1) // 1000:
            return None
    return total


class LoaReviewView(discord.ui.View):
    def __init__(self, cog: "Loa", request_id: int):
        super().__init__(timeout=None)
        self.cog = cog
        self.request_id = request_id
        approve = discord.ui.Button(
            label="Approve",
            style=discord.ButtonStyle.success,
            custom_id=f"loa:approve:{request_id}",
        )
        deny = discord.ui.Button(
            label="Deny",
            style=discord.ButtonStyle.danger,
            custom_id=f"loa:deny:{request_id}",
        )
        approve.callback = self.approve
        deny.callback = self.deny
        self.add_item(approve)
        self.add_item(deny)

    async def approve(self, interaction: discord.Interaction):
        await self.cog._approve(interaction, self.request_id)

    async def deny(self, interaction: discord.Interaction):
        await self.cog._open_deny_modal(interaction, self.request_id)


class LoaDenyModal(discord.ui.Modal, title="Deny LOA request"):
    reason = discord.ui.TextInput(
        label="Reason (optional)",
        style=discord.TextStyle.paragraph,
        required=False,
        max_length=500,
        placeholder="Why the request was denied",
    )

    def __init__(self, cog: "Loa", request_id: int):
        super().__init__(custom_id=f"loa:deny-modal:{request_id}")
        self.cog = cog
        self.request_id = request_id

    async def on_submit(self, interaction: discord.Interaction):
        await self.cog._deny(interaction, self.request_id, str(self.reason.value).strip() or None)


class Loa(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    loa = app_commands.Group(name="loa", description="Manage leave of absence requests")

    async def cog_load(self):
        with Database.get_connection() as db:
            rows = db.execute(
                "SELECT id,channel_id,message_id FROM loa_requests "
                "WHERE status='PENDING' AND channel_id IS NOT NULL AND message_id IS NOT NULL"
            ).fetchall()
        for row in rows:
            self.bot.add_view(LoaReviewView(self, row["id"]), message_id=int(row["message_id"]))
        self._expire_approved.start()

    def cog_unload(self):
        self._expire_approved.cancel()

    @staticmethod
    def _settings(guild_id: str):
        with Database.get_connection() as db:
            return db.execute(
                "SELECT * FROM loa_settings WHERE guild_id=?",
                (guild_id,),
            ).fetchone()

    @staticmethod
    def _request(guild_id: str, request_id: int):
        with Database.get_connection() as db:
            return db.execute(
                "SELECT * FROM loa_requests WHERE guild_id=? AND id=?",
                (guild_id, request_id),
            ).fetchone()

    @staticmethod
    def _is_reviewer(member: discord.Member, settings) -> bool:
        if member.guild_permissions.manage_guild:
            return True
        reviewer_roles = set(filter(None, (settings["reviewer_roles"] or "").split(",")))
        return any(str(role.id) in reviewer_roles for role in member.roles)

    @staticmethod
    def _embed(request, settings, guild: discord.Guild, status: str | None = None,
               reviewer_id: str | None = None, denial_reason: str | None = None):
        colours = {
            _PENDING: discord.Colour.yellow(),
            _APPROVED: discord.Colour.green(),
            _DENIED: discord.Colour.red(),
            _CANCELLED: _GREY,
            "ENDED": _GREY,
        }
        state = status or request["status"]
        embed = discord.Embed(
            title=f"Leave request #{request['id']} · {state.title()}",
            colour=colours.get(state, _GREY),
        )
        embed.add_field(name="Member", value=f"<@{request['user_id']}>", inline=True)
        embed.add_field(
            name="Duration",
            value=format_duration(int(request["duration_ms"]) // 1000),
            inline=True,
        )
        embed.add_field(name="Reason", value=(request["reason"] or "No reason provided")[:1024], inline=False)
        if request["ign"]:
            embed.add_field(name="In-game name", value=request["ign"][:1024], inline=True)
        if request["rank"]:
            embed.add_field(name="Rank", value=request["rank"][:1024], inline=True)
        if reviewer_id:
            embed.add_field(name="Reviewed by", value=f"<@{reviewer_id}>", inline=True)
        if denial_reason:
            embed.add_field(name="Denial reason", value=denial_reason[:1024], inline=False)
        embed.set_footer(text=settings["display_name"] or guild.name)
        return embed

    async def _reply_db_error(self, interaction: discord.Interaction):
        response = interaction.response
        if response.is_done():
            await interaction.followup.send("Something went wrong with the LOA database.", ephemeral=True)
        else:
            await response.send_message("Something went wrong with the LOA database.", ephemeral=True)

    @loa.command(name="request", description="Request leave of absence")
    @app_commands.guild_only()
    async def request(
        self,
        interaction: discord.Interaction,
        reason: app_commands.Range[str, 1, 1000],
        duration: app_commands.Range[str, 1, 30],
        ign: app_commands.Range[str, 1, 60] | None = None,
        rank: app_commands.Range[str, 1, 60] | None = None,
    ):
        guild = interaction.guild
        member = interaction.user
        if guild is None or not isinstance(member, discord.Member):
            await interaction.response.send_message("This command can only be used in a server.", ephemeral=True)
            return
        settings = self._settings(str(guild.id))
        if settings is None or not settings["channel_id"] or not settings["role_id"]:
            await interaction.response.send_message(
                "LOA isn't set up yet. Ask an administrator to run `/loa setup`.",
                ephemeral=True,
            )
            return
        reason = reason.strip()
        min_reason = int(settings["min_reason"])
        if len(reason) < min_reason:
            await interaction.response.send_message(
                f"Your reason must be at least {min_reason} characters long.",
                ephemeral=True,
            )
            return
        seconds = parse_duration(duration)
        if seconds is None or seconds < 3600:
            await interaction.response.send_message(
                "Use a duration of at least one hour, such as `12h`, `3d` or `1w 2d`.",
                ephemeral=True,
            )
            return
        max_days = int(settings["max_days"])
        if max_days > 0 and seconds > max_days * 86400:
            await interaction.response.send_message(f"An LOA can be at most {max_days} days.", ephemeral=True)
            return
        now = int(time.time())
        if seconds > (2**63 - 1) // 1000 - now:
            await interaction.response.send_message("That duration is too long to store safely.", ephemeral=True)
            return
        with Database.get_connection() as db:
            existing = db.execute(
                "SELECT status FROM loa_requests WHERE guild_id=? AND user_id=? "
                "AND (status='PENDING' OR (status='APPROVED' AND ended=0)) ORDER BY id DESC LIMIT 1",
                (str(guild.id), str(member.id)),
            ).fetchone()
        if existing:
            notice = "You already have an LOA request waiting for review." if existing["status"] == _PENDING \
                else "You are already on an approved leave."
            await interaction.response.send_message(notice, ephemeral=True)
            return
        channel = guild.get_channel(int(settings["channel_id"]))
        role = guild.get_role(int(settings["role_id"]))
        if not isinstance(channel, discord.TextChannel) or role is None:
            await interaction.response.send_message(
                "The configured LOA review channel or role no longer exists. Ask an administrator to update setup.",
                ephemeral=True,
            )
            return
        try:
            with Database.get_connection() as db:
                cursor = db.execute(
                    "INSERT INTO loa_requests(guild_id,user_id,reason,ign,rank,duration_ms,status,"
                    "created_at,ends_at,ended) VALUES(?,?,?,?,?,?,?,?,?,0)",
                    (
                        str(guild.id), str(member.id), reason, ign, rank, seconds * 1000,
                        _PENDING, now, (now + seconds) * 1000,
                    ),
                )
                request_id = cursor.lastrowid
                request = db.execute(
                    "SELECT * FROM loa_requests WHERE id=?",
                    (request_id,),
                ).fetchone()
        except sqlite3.Error:
            await self._reply_db_error(interaction)
            return

        ping_ids = set(filter(None, (settings["ping_roles"] or "").split(",")))
        allowed_mentions = discord.AllowedMentions(everyone=False, users=False, roles=True)
        content = " ".join(f"<@&{role_id}>" for role_id in ping_ids if guild.get_role(int(role_id))) \
            + f" New leave request from {member.mention} needs review."
        try:
            await interaction.response.defer(ephemeral=True, thinking=True)
            review_message = await channel.send(
                content,
                embed=self._embed(request, settings, guild),
                view=LoaReviewView(self, request_id),
                allowed_mentions=allowed_mentions,
            )
            with Database.get_connection() as db:
                db.execute(
                    "UPDATE loa_requests SET channel_id=?,message_id=? WHERE id=? AND status='PENDING'",
                    (str(channel.id), str(review_message.id), request_id),
                )
            self.bot.add_view(LoaReviewView(self, request_id), message_id=review_message.id)
        except (discord.HTTPException, sqlite3.Error):
            with Database.get_connection() as db:
                db.execute(
                    "UPDATE loa_requests SET status='CANCELLED',ended=1 WHERE id=? AND status='PENDING'",
                    (request_id,),
                )
            await interaction.followup.send(
                "I couldn't send the request to the review channel; it was cancelled. Please tell an administrator.",
                ephemeral=True,
            )
            return
        await interaction.followup.send(
            f"Request **#{request_id}** was sent to staff for review.",
            ephemeral=True,
        )

    @loa.command(name="cancel", description="Withdraw your request or end your approved leave")
    @app_commands.guild_only()
    async def cancel(self, interaction: discord.Interaction):
        guild = interaction.guild
        member = interaction.user
        if guild is None or not isinstance(member, discord.Member):
            await interaction.response.send_message("This command can only be used in a server.", ephemeral=True)
            return
        with Database.get_connection() as db:
            request = db.execute(
                "SELECT * FROM loa_requests WHERE guild_id=? AND user_id=? "
                "AND (status='PENDING' OR (status='APPROVED' AND ended=0)) ORDER BY id DESC LIMIT 1",
                (str(guild.id), str(member.id)),
            ).fetchone()
        if request is None:
            await interaction.response.send_message("You have no pending request or running leave.", ephemeral=True)
            return
        if request["status"] == _PENDING:
            with Database.get_connection() as db:
                db.execute(
                    "UPDATE loa_requests SET status='CANCELLED',ended=1 WHERE id=? AND status='PENDING'",
                    (request["id"],),
                )
            await interaction.response.send_message("Your LOA request was withdrawn.", ephemeral=True)
            return
        settings = self._settings(str(guild.id))
        role = guild.get_role(int(settings["role_id"])) if settings and settings["role_id"] else None
        try:
            if role and member.get_role(role.id):
                await member.remove_roles(role, reason="Member ended their LOA")
            with Database.get_connection() as db:
                db.execute(
                    "UPDATE loa_requests SET ended=1 WHERE id=? AND status='APPROVED' AND ended=0",
                    (request["id"],),
                )
        except (discord.HTTPException, sqlite3.Error):
            await interaction.response.send_message("Couldn't end your leave. Please contact an administrator.",
                                                    ephemeral=True)
            return
        await interaction.response.send_message("Your leave has ended and the LOA role was removed.", ephemeral=True)

    @loa.command(name="list", description="List active leaves and requests waiting for review")
    @app_commands.guild_only()
    async def list_requests(self, interaction: discord.Interaction):
        guild = interaction.guild
        member = interaction.user
        if guild is None or not isinstance(member, discord.Member):
            await interaction.response.send_message("This command can only be used in a server.", ephemeral=True)
            return
        settings = self._settings(str(guild.id))
        if settings is None or not self._is_reviewer(member, settings):
            await interaction.response.send_message("Only configured LOA reviewers can view this list.",
                                                    ephemeral=True)
            return
        with Database.get_connection() as db:
            active = db.execute(
                "SELECT user_id,ends_at FROM loa_requests WHERE guild_id=? AND status='APPROVED' AND ended=0 "
                "ORDER BY ends_at",
                (str(guild.id),),
            ).fetchall()
            pending = db.execute(
                "SELECT id,user_id,duration_ms,channel_id,message_id FROM loa_requests "
                "WHERE guild_id=? AND status='PENDING' ORDER BY id",
                (str(guild.id),),
            ).fetchall()
        lines = ["**On leave**"]
        lines.extend(
            f"• <@{row['user_id']}> back <t:{row['ends_at'] // 1000}:R>"
            for row in active
        )
        if not active:
            lines.append("*nobody*")
        lines.append("\n**Waiting for review**")
        lines.extend(
            f"• <@{row['user_id']}> for ~{row['duration_ms'] // 86400000}d "
            + (f"· [review](https://discord.com/channels/{guild.id}/{row['channel_id']}/{row['message_id']})"
               if row["channel_id"] and row["message_id"] else "")
            for row in pending
        )
        if not pending:
            lines.append("*nothing*")
        await interaction.response.send_message(
            "\n".join(lines)[:1900],
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @loa.command(name="end", description="End a member's approved leave")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def end(self, interaction: discord.Interaction, member: discord.Member):
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message("This command can only be used in a server.", ephemeral=True)
            return
        settings = self._settings(str(guild.id))
        if settings is None or not self._is_reviewer(interaction.user, settings):
            await interaction.response.send_message("Only configured LOA reviewers can end a leave.", ephemeral=True)
            return
        with Database.get_connection() as db:
            request = db.execute(
                "SELECT * FROM loa_requests WHERE guild_id=? AND user_id=? "
                "AND status='APPROVED' AND ended=0 ORDER BY id DESC LIMIT 1",
                (str(guild.id), str(member.id)),
            ).fetchone()
        if request is None:
            await interaction.response.send_message(f"{member.mention} is not on leave.", ephemeral=True)
            return
        role = guild.get_role(int(settings["role_id"])) if settings["role_id"] else None
        try:
            if role and member.get_role(role.id):
                await member.remove_roles(role, reason=f"LOA ended by {interaction.user}")
            with Database.get_connection() as db:
                db.execute("UPDATE loa_requests SET ended=1 WHERE id=? AND ended=0", (request["id"],))
        except (discord.HTTPException, sqlite3.Error):
            await interaction.response.send_message("Couldn't end that leave.", ephemeral=True)
            return
        await interaction.response.send_message(f"Ended {member.mention}'s leave.", ephemeral=True)

    @loa.command(name="stats", description="Show LOA reviewer approval and denial counts")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def stats(self, interaction: discord.Interaction, reviewer: discord.Member | None = None):
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message("This command can only be used in a server.", ephemeral=True)
            return
        settings = self._settings(str(guild.id))
        if settings is None or not self._is_reviewer(interaction.user, settings):
            await interaction.response.send_message("Only configured LOA reviewers can view statistics.",
                                                    ephemeral=True)
            return
        with Database.get_connection() as db:
            rows = db.execute(
                "SELECT reviewer_id, SUM(status='APPROVED') AS approved, SUM(status='DENIED') AS denied "
                "FROM loa_requests WHERE guild_id=? AND reviewer_id IS NOT NULL "
                "AND status IN ('APPROVED','DENIED') GROUP BY reviewer_id ORDER BY (approved+denied) DESC",
                (str(guild.id),),
            ).fetchall()
        counts = {row["reviewer_id"]: (row["approved"], row["denied"]) for row in rows}
        if reviewer is not None:
            approved, denied = counts.get(str(reviewer.id), (0, 0))
            await interaction.response.send_message(
                f"{reviewer.mention} approved **{approved}** and denied **{denied}** requests.",
                ephemeral=True,
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return
        if not counts:
            await interaction.response.send_message("Nobody has reviewed a request yet.", ephemeral=True)
            return
        text = "\n".join(
            f"• <@{reviewer_id}> approved {approved}, denied {denied}"
            for reviewer_id, (approved, denied) in list(counts.items())[:15]
        )
        await interaction.response.send_message(
            f"**LOA review statistics**\n{text}",
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @loa.command(name="setup", description="Configure LOA review and leave rules")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def setup(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        loa_role: discord.Role,
        reviewer_role: discord.Role | None = None,
        ping_role: discord.Role | None = None,
        min_reason: app_commands.Range[int, 1, 1000] = 30,
        max_days: app_commands.Range[int, 1, 3650] = 90,
    ):
        with Database.get_connection() as db:
            db.execute(
                "INSERT INTO loa_settings(guild_id,channel_id,role_id,reviewer_roles,ping_roles,min_reason,max_days) "
                "VALUES(?,?,?,?,?,?,?) ON CONFLICT(guild_id) DO UPDATE SET "
                "channel_id=excluded.channel_id,role_id=excluded.role_id,"
                "reviewer_roles=excluded.reviewer_roles,ping_roles=excluded.ping_roles,"
                "min_reason=excluded.min_reason,max_days=excluded.max_days",
                (
                    str(interaction.guild_id),
                    str(channel.id),
                    str(loa_role.id),
                    str(reviewer_role.id) if reviewer_role else None,
                    str(ping_role.id) if ping_role else None,
                    min_reason,
                    max_days,
                ),
            )
        await interaction.response.send_message(
            "LOA settings updated. Manage Server users can review requests; "
            "the configured reviewer role can also approve or deny.",
            ephemeral=True,
        )

    async def _approve(self, interaction: discord.Interaction, request_id: int):
        guild = interaction.guild
        reviewer = interaction.user
        if guild is None or not isinstance(reviewer, discord.Member):
            await interaction.response.send_message("This request can only be reviewed in a server.", ephemeral=True)
            return
        settings = self._settings(str(guild.id))
        request = self._request(str(guild.id), request_id)
        if settings is None or request is None or not self._is_reviewer(reviewer, settings):
            await interaction.response.send_message("Only configured reviewers can approve this request.",
                                                    ephemeral=True)
            return
        if request["user_id"] == str(reviewer.id):
            await interaction.response.send_message("You can't review your own request.", ephemeral=True)
            return
        if request["status"] != _PENDING:
            await interaction.response.send_message("This request has already been reviewed.", ephemeral=True)
            return
        role = guild.get_role(int(settings["role_id"])) if settings["role_id"] else None
        if role is None or guild.me is None or not guild.me.guild_permissions.manage_roles \
                or role >= guild.me.top_role:
            await interaction.response.send_message(
                "I need Manage Roles and a role above the configured LOA role to approve requests.",
                ephemeral=True,
            )
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            applicant = guild.get_member(int(request["user_id"])) or await guild.fetch_member(int(request["user_id"]))
        except discord.NotFound:
            await interaction.followup.send("That member left the server; the request can be denied instead.",
                                             ephemeral=True)
            return
        except discord.HTTPException:
            log.exception("Couldn't fetch applicant for LOA request %s", request_id)
            await interaction.followup.send("Couldn't find the member to approve this request.", ephemeral=True)
            return
        already_had_role = applicant.get_role(role.id) is not None
        ends_at = int(time.time() * 1000) + int(request["duration_ms"])
        try:
            with Database.get_connection() as db:
                cursor = db.execute(
                    "UPDATE loa_requests SET status='APPROVED',reviewer_id=?,reviewed_at=?,ends_at=? "
                    "WHERE id=? AND status='PENDING'",
                    (str(reviewer.id), int(time.time()), ends_at, request_id),
                )
        except sqlite3.Error:
            log.exception("Couldn't save approval for LOA request %s", request_id)
            await self._reply_db_error(interaction)
            return
        if cursor.rowcount == 0:
            await interaction.followup.send("Someone already handled this request.", ephemeral=True)
            return

        if not already_had_role:
            try:
                await applicant.add_roles(role, reason=f"LOA approved by {reviewer}")
            except discord.HTTPException:
                log.exception("Couldn't assign LOA role for request %s", request_id)
                rollback_failed = False
                try:
                    with Database.get_connection() as db:
                        db.execute(
                            "UPDATE loa_requests SET status='PENDING',reviewer_id=NULL,reviewed_at=NULL,ends_at=? "
                            "WHERE id=? AND status='APPROVED' AND reviewer_id=?",
                            (request["ends_at"], request_id, str(reviewer.id)),
                        )
                except sqlite3.Error:
                    log.exception("Couldn't restore pending LOA request %s", request_id)
                    rollback_failed = True
                if applicant.get_role(role.id):
                    try:
                        await applicant.remove_roles(role, reason="LOA role assignment failed")
                    except discord.HTTPException:
                        log.exception("Couldn't remove LOA role after failed approval %s", request_id)
                        rollback_failed = True
                response = "Couldn't assign the LOA role; the request was returned to pending."
                if rollback_failed:
                    response += " Its status or role may need administrator attention."
                await interaction.followup.send(response, ephemeral=True)
                return
        updated = self._request(str(guild.id), request_id)
        if interaction.message:
            await interaction.message.edit(
                content=f"Leave approved by {reviewer.mention}.",
                embed=self._embed(updated, settings, guild, _APPROVED, str(reviewer.id)),
                view=None,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        try:
            await applicant.send(
                f"Your LOA request was approved. Your leave ends <t:{ends_at // 1000}:F>."
            )
        except discord.Forbidden:
            pass
        await interaction.followup.send("LOA request approved.", ephemeral=True)

    async def _open_deny_modal(self, interaction: discord.Interaction, request_id: int):
        guild = interaction.guild
        reviewer = interaction.user
        settings = self._settings(str(guild.id)) if guild else None
        request = self._request(str(guild.id), request_id) if guild else None
        if not isinstance(reviewer, discord.Member) or settings is None or request is None \
                or not self._is_reviewer(reviewer, settings) or request["status"] != _PENDING \
                or request["user_id"] == str(reviewer.id):
            await interaction.response.send_message("You can't review this request.", ephemeral=True)
            return
        await interaction.response.send_modal(LoaDenyModal(self, request_id))

    async def _deny(self, interaction: discord.Interaction, request_id: int, reason: str | None):
        guild = interaction.guild
        reviewer = interaction.user
        if guild is None or not isinstance(reviewer, discord.Member):
            await interaction.response.send_message("This request can only be reviewed in a server.", ephemeral=True)
            return
        settings = self._settings(str(guild.id))
        request = self._request(str(guild.id), request_id)
        if settings is None or request is None or not self._is_reviewer(reviewer, settings) \
                or request["status"] != _PENDING or request["user_id"] == str(reviewer.id):
            await interaction.response.send_message("You can't review this request.", ephemeral=True)
            return
        try:
            with Database.get_connection() as db:
                cursor = db.execute(
                    "UPDATE loa_requests SET status='DENIED',reviewer_id=?,reviewed_at=?,deny_reason=? "
                    "WHERE id=? AND status='PENDING'",
                    (str(reviewer.id), int(time.time()), reason, request_id),
                )
        except sqlite3.Error:
            log.exception("Couldn't save denial for LOA request %s", request_id)
            await self._reply_db_error(interaction)
            return
        if cursor.rowcount == 0:
            await interaction.response.send_message("Someone already handled this request.", ephemeral=True)
            return
        updated = self._request(str(guild.id), request_id)
        await interaction.response.edit_message(
            content=f"Leave denied by {reviewer.mention}.",
            embed=self._embed(updated, settings, guild, _DENIED, str(reviewer.id), reason),
            view=None,
            allowed_mentions=discord.AllowedMentions.none(),
        )
        applicant = guild.get_member(int(request["user_id"]))
        if applicant is not None:
            try:
                await applicant.send(
                    "Your LOA request was denied." + (f" Reason: {reason}" if reason else "")
                )
            except discord.Forbidden:
                pass

    @tasks.loop(minutes=1)
    async def _expire_approved(self):
        now = int(time.time() * 1000)
        with Database.get_connection() as db:
            requests = db.execute(
                "SELECT * FROM loa_requests WHERE status='APPROVED' AND ended=0 AND ends_at<=?",
                (now,),
            ).fetchall()
        for request in requests:
            guild = self.bot.get_guild(int(request["guild_id"]))
            if guild is None:
                continue
            settings = self._settings(str(guild.id))
            try:
                member = guild.get_member(int(request["user_id"])) or await guild.fetch_member(
                    int(request["user_id"])
                )
            except discord.NotFound:
                member = None
            except discord.HTTPException:
                log.exception("Couldn't fetch member for expiring LOA request %s", request["id"])
                continue
            role = guild.get_role(int(settings["role_id"])) if settings and settings["role_id"] else None
            try:
                if member and role and member.get_role(role.id):
                    await member.remove_roles(role, reason="LOA duration ended")
                with Database.get_connection() as db:
                    db.execute(
                        "UPDATE loa_requests SET ended=1 WHERE id=? AND status='APPROVED' AND ended=0",
                        (request["id"],),
                    )
                if member:
                    try:
                        await member.send("Your scheduled LOA has ended.")
                    except discord.Forbidden:
                        pass
            except (discord.HTTPException, sqlite3.Error):
                log.exception("Couldn't expire LOA request %s", request["id"])

    @_expire_approved.before_loop
    async def _before_expiry(self):
        await self.bot.wait_until_ready()


async def setup(bot: commands.Bot):
    await bot.add_cog(Loa(bot))

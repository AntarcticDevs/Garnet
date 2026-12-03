import io
import re
import sqlite3

import discord
from discord import app_commands
from discord.ext import commands

from database import Database


class TicketPanelView(discord.ui.View):
    def __init__(self, cog: "Tickets", panel_id: int, label: str, disabled: bool = False):
        super().__init__(timeout=None)
        button = discord.ui.Button(
            label=label or "Create Ticket",
            style=discord.ButtonStyle.primary,
            custom_id=f"ticket:create:{panel_id}",
            disabled=disabled,
        )
        button.callback = self.create_ticket
        self.add_item(button)
        self.cog = cog
        self.panel_id = panel_id

    async def create_ticket(self, interaction: discord.Interaction):
        await self.cog._create_ticket(interaction, self.panel_id)


class TicketControlsView(discord.ui.View):
    def __init__(self, cog: "Tickets"):
        super().__init__(timeout=None)
        self.cog = cog
        close_button = discord.ui.Button(
            label="Close ticket",
            style=discord.ButtonStyle.danger,
            custom_id="ticket:close",
        )
        close_button.callback = self.close_ticket
        self.add_item(close_button)

    async def close_ticket(self, interaction: discord.Interaction):
        await self.cog._close_ticket(interaction)


class Tickets(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    ticket = app_commands.Group(name="ticket", description="Manage support tickets")
    ticket_panel = app_commands.Group(name="panel", description="Manage ticket panels", parent=ticket)

    async def cog_load(self):
        self.bot.add_view(TicketControlsView(self))
        with Database.get_connection() as db:
            rows = db.execute(
                "SELECT id,name,button_label,disabled,message_id FROM ticket_panels "
                "WHERE message_id IS NOT NULL"
            ).fetchall()
        for row in rows:
            self.bot.add_view(
                TicketPanelView(self, row["id"], row["button_label"], bool(row["disabled"])),
                message_id=int(row["message_id"]),
            )

    async def _log_action(self, interaction: discord.Interaction, title: str):
        logging_cog = self.bot.get_cog("Logging")
        if logging_cog is None or interaction.guild is None:
            return
        channel = interaction.channel
        embed = discord.Embed(
            title=title,
            description=f"{channel.mention if channel else 'Unknown channel'} by {interaction.user.mention}.",
        )
        await logging_cog.send(interaction.guild, embed, "tickets")

    @staticmethod
    def _panel(guild_id: str, name: str):
        with Database.get_connection() as db:
            return db.execute(
                "SELECT * FROM ticket_panels WHERE guild_id=? AND name=?",
                (guild_id, name),
            ).fetchone()

    @staticmethod
    def _ticket(channel_id: str):
        with Database.get_connection() as db:
            return db.execute(
                "SELECT * FROM tickets WHERE channel_id=?",
                (channel_id,),
            ).fetchone()

    def _is_ticket_staff(self, member: discord.Member, ticket) -> bool:
        if member.guild_permissions.administrator or member.guild_permissions.manage_guild \
                or member.guild_permissions.manage_channels:
            return True
        panel_id = ticket["panel_id"]
        if panel_id is None:
            return False
        with Database.get_connection() as db:
            role_ids = db.execute(
                "SELECT role_id FROM ticket_panel_staff_roles WHERE panel_id=?",
                (panel_id,),
            ).fetchall()
        return any(member.get_role(int(row["role_id"])) for row in role_ids)

    def _can_manage_ticket(self, member: discord.Member, ticket) -> bool:
        return str(member.id) == ticket["creator_id"] or self._is_ticket_staff(member, ticket)

    async def _refresh_panel_message(self, guild: discord.Guild, panel) -> bool:
        if panel is None or not panel["message_id"] or not panel["channel_id"]:
            return True
        channel = guild.get_channel(int(panel["channel_id"]))
        if not isinstance(channel, discord.TextChannel):
            return False
        try:
            message = await channel.fetch_message(int(panel["message_id"]))
            view = TicketPanelView(
                self,
                panel["id"],
                panel["button_label"],
                bool(panel["disabled"]),
            )
            await message.edit(view=view)
        except discord.HTTPException:
            return False
        return True

    async def _create_ticket(self, interaction: discord.Interaction, panel_id: int):
        guild = interaction.guild
        member = interaction.user
        if guild is None or not isinstance(member, discord.Member):
            await interaction.response.send_message("Tickets can only be opened in a server.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)

        panel = None
        open_count = 0
        staff_role_ids: list[str] = []
        ping_role_ids: list[str] = []
        with Database.get_connection() as db:
            panel = db.execute(
                "SELECT * FROM ticket_panels WHERE id=? AND guild_id=?",
                (panel_id, str(guild.id)),
            ).fetchone()
            if panel is not None:
                limit = int(panel["ticket_limit"] or 0)
            else:
                limit = 0
            if panel is not None and limit:
                open_count = db.execute(
                    "SELECT COUNT(*) FROM tickets WHERE panel_id=? AND creator_id=? AND state='OPEN'",
                    (panel_id, str(member.id)),
                ).fetchone()[0]
            if panel is not None:
                staff_role_ids = [
                    row["role_id"] for row in db.execute(
                        "SELECT role_id FROM ticket_panel_staff_roles WHERE panel_id=?",
                        (panel_id,),
                    ).fetchall()
                ]
                ping_role_ids = [
                    row["role_id"] for row in db.execute(
                        "SELECT role_id FROM ticket_panel_ping_roles WHERE panel_id=?",
                        (panel_id,),
                    ).fetchall()
                ]
        if panel is None:
            await interaction.followup.send("This ticket panel is no longer available.", ephemeral=True)
            return
        if panel["disabled"]:
            await interaction.followup.send(
                panel["disabled_message"] or "Ticket creation is temporarily disabled.",
                ephemeral=True,
            )
            return
        if limit and open_count >= limit:
            await interaction.followup.send(
                f"You already have the maximum of {limit} open ticket(s) for this panel.",
                ephemeral=True,
            )
            return

        category = guild.get_channel(int(panel["ticket_category_id"])) if panel["ticket_category_id"] else None
        if panel["ticket_category_id"] and not isinstance(category, discord.CategoryChannel):
            await interaction.followup.send("The configured ticket category no longer exists.", ephemeral=True)
            return
        bot_member = guild.me
        if bot_member is None:
            await interaction.followup.send("I couldn't resolve my server member permissions.", ephemeral=True)
            return

        safe_name = re.sub(r"[^a-z0-9-]", "-", member.display_name.lower()).strip("-") or "member"
        channel_name = f"ticket-{safe_name[:70]}-{str(member.id)[-4:]}"
        private_access = discord.PermissionOverwrite(
            view_channel=True,
            send_messages=True,
            read_message_history=True,
            attach_files=True,
            embed_links=True,
        )
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            member: private_access,
            bot_member: discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
                manage_channels=True,
                attach_files=True,
                embed_links=True,
            ),
        }
        for role_id in set(staff_role_ids):
            role = guild.get_role(int(role_id))
            if role is not None and role != guild.default_role:
                overwrites[role] = private_access

        try:
            channel = await guild.create_text_channel(
                channel_name,
                category=category if isinstance(category, discord.CategoryChannel) else None,
                overwrites=overwrites,
                reason=f"Ticket opened by {member} from panel {panel['name']}",
            )
        except discord.HTTPException:
            await interaction.followup.send(
                "Couldn't create the private ticket channel. Check my channel permissions and category limits.",
                ephemeral=True,
            )
            return

        try:
            with Database.get_connection() as db:
                cursor = db.execute(
                    "INSERT INTO tickets(channel_id,creator_id,state,claim_state,category_name,panel_id) "
                    "VALUES(?,?, 'OPEN', 'UNCLAIMED', ?, ?)",
                    (str(channel.id), str(member.id), panel["name"], panel_id),
                )
                ticket_id = cursor.lastrowid
            ping = " ".join(f"<@&{role_id}>" for role_id in ping_role_ids)
            await channel.send(
                f"{ping} {member.mention} opened a ticket. A staff member will be with you soon.".strip(),
                view=TicketControlsView(self),
            )
        except (sqlite3.Error, discord.HTTPException):
            with Database.get_connection() as db:
                db.execute("DELETE FROM tickets WHERE channel_id=?", (str(channel.id),))
            await channel.delete(reason="Ticket setup failed")
            await interaction.followup.send(
                "Couldn't save the ticket record or initialize the channel; no ticket was created.",
                ephemeral=True,
            )
            return

        await self._log_action(interaction, "Ticket created")
        await interaction.followup.send(
            f"Your ticket has been created: {channel.mention} (ticket #{ticket_id}).",
            ephemeral=True,
        )

    async def _transcript_file(self, channel: discord.TextChannel) -> discord.File:
        lines = [
            f"Transcript for #{channel.name} ({channel.id})",
            "Includes the most recent 1000 messages.",
            "",
        ]
        messages = [message async for message in channel.history(limit=1000, oldest_first=True)]
        for message in messages:
            content = message.clean_content or "[no text]"
            lines.append(f"[{message.created_at.isoformat()}] {message.author} ({message.author.id}): {content}")
            lines.extend(f"  Attachment: {attachment.url}" for attachment in message.attachments)
        data = "\n".join(lines).encode("utf-8")
        return discord.File(io.BytesIO(data), filename=f"{channel.name}-transcript.txt")

    async def _send_configured_transcript(self, channel: discord.TextChannel, ticket):
        panel_id = ticket["panel_id"]
        if panel_id is None:
            return False
        with Database.get_connection() as db:
            row = db.execute(
                "SELECT transcript_channel_id FROM ticket_panels WHERE id=?",
                (panel_id,),
            ).fetchone()
        if row is None or not row["transcript_channel_id"]:
            return False
        destination = channel.guild.get_channel(int(row["transcript_channel_id"]))
        if not isinstance(destination, discord.TextChannel):
            raise RuntimeError("The configured transcript channel no longer exists.")
        await destination.send(
            f"Transcript for ticket #{ticket['id']} (`{channel.name}`)",
            file=await self._transcript_file(channel),
        )
        return True

    async def _close_ticket(self, interaction: discord.Interaction):
        if not isinstance(interaction.channel, discord.TextChannel) or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("This action only works in a ticket channel.", ephemeral=True)
            return
        ticket = self._ticket(str(interaction.channel_id))
        if ticket is None:
            await interaction.response.send_message("This channel is not a ticket.", ephemeral=True)
            return
        if not self._can_manage_ticket(interaction.user, ticket):
            await interaction.response.send_message(
                "Only the ticket creator or configured staff can close this ticket.",
                ephemeral=True,
            )
            return
        if ticket["state"] == "CLOSED":
            await interaction.response.send_message("This ticket is already closed.", ephemeral=True)
            return
        with Database.get_connection() as db:
            db.execute("UPDATE tickets SET state='CLOSED' WHERE channel_id=?", (str(interaction.channel_id),))
        creator = interaction.guild.get_member(int(ticket["creator_id"])) if interaction.guild else None
        if creator is not None:
            await interaction.channel.set_permissions(creator, send_messages=False)
        transcript_result = "Ticket closed."
        try:
            if await self._send_configured_transcript(interaction.channel, ticket):
                transcript_result += " A transcript was sent to the configured channel."
        except (discord.HTTPException, RuntimeError, sqlite3.Error):
            transcript_result += " The transcript could not be sent; staff can retry with `/ticket transcript`."
        await self._log_action(interaction, "Ticket closed")
        await interaction.response.send_message(transcript_result, ephemeral=True)

    @ticket_panel.command(name="create", description="Create a ticket panel")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def panel_create(
        self,
        interaction: discord.Interaction,
        name: str,
        content: str | None = None,
        category: discord.CategoryChannel | None = None,
        transcript_channel: discord.TextChannel | None = None,
        staff_role: discord.Role | None = None,
    ):
        try:
            with Database.get_connection() as db:
                cursor = db.execute(
                    "INSERT INTO ticket_panels(guild_id,name,content,button_label,button_style,"
                    "ticket_category_id,transcript_channel_id) VALUES(?,?,?,?,?,?,?)",
                    (
                        str(interaction.guild_id),
                        name,
                        content,
                        "Create Ticket",
                        "PRIMARY",
                        str(category.id) if category else None,
                        str(transcript_channel.id) if transcript_channel else None,
                    ),
                )
                if staff_role is not None:
                    db.execute(
                        "INSERT INTO ticket_panel_staff_roles(panel_id,role_id,position) VALUES(?,?,0)",
                        (cursor.lastrowid, str(staff_role.id)),
                    )
        except sqlite3.IntegrityError:
            await interaction.response.send_message(
                f"A ticket panel named `{name}` already exists.",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            f"Created ticket panel `{name}`. Publish it with `/ticket panel post`.",
            ephemeral=True,
        )

    @ticket_panel.command(name="post", description="Publish a ticket panel in a channel")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def panel_post(self, interaction: discord.Interaction, name: str, channel: discord.TextChannel):
        await interaction.response.defer(ephemeral=True, thinking=True)
        panel = self._panel(str(interaction.guild_id), name)
        if panel is None:
            await interaction.followup.send("Ticket panel not found.", ephemeral=True)
            return
        view = TicketPanelView(self, panel["id"], panel["button_label"], bool(panel["disabled"]))
        content = panel["content"] or "Need help? Click below to open a private support ticket."
        try:
            message = await channel.send(content, view=view)
            with Database.get_connection() as db:
                db.execute(
                    "UPDATE ticket_panels SET channel_id=?,message_id=? WHERE id=?",
                    (str(channel.id), str(message.id), panel["id"]),
                )
            self.bot.add_view(view, message_id=message.id)
        except (discord.HTTPException, sqlite3.Error):
            await interaction.followup.send(
                "Couldn't publish or save the ticket panel. Check the bot's channel permissions.",
                ephemeral=True,
            )
            return
        if panel["message_id"] and panel["channel_id"]:
            old_channel = interaction.guild.get_channel(int(panel["channel_id"]))
            if isinstance(old_channel, discord.TextChannel):
                try:
                    old_message = await old_channel.fetch_message(int(panel["message_id"]))
                    if old_message.id != message.id:
                        await old_message.delete()
                except discord.NotFound:
                    pass
        await interaction.followup.send(f"Published `{name}` in {channel.mention}.", ephemeral=True)

    @ticket_panel.command(name="list", description="List ticket panels")
    @app_commands.guild_only()
    async def panel_list(self, interaction: discord.Interaction):
        with Database.get_connection() as db:
            rows = db.execute(
                "SELECT name,channel_id,message_id,disabled FROM ticket_panels WHERE guild_id=?",
                (str(interaction.guild_id),),
            ).fetchall()
        if not rows:
            await interaction.response.send_message("No ticket panels.", ephemeral=True)
            return
        await interaction.response.send_message("\n".join(
            f"`{row['name']}` {'disabled' if row['disabled'] else 'enabled'}"
            + (f" · <#{row['channel_id']}>" if row["channel_id"] else " · not published")
            for row in rows
        ), ephemeral=True)

    @ticket_panel.command(name="enable", description="Enable a ticket panel")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def panel_enable(self, interaction: discord.Interaction, name: str):
        with Database.get_connection() as db:
            cursor = db.execute(
                "UPDATE ticket_panels SET disabled=0 WHERE guild_id=? AND name=?",
                (str(interaction.guild_id), name),
            )
        if cursor.rowcount == 0:
            await interaction.response.send_message("Ticket panel not found.", ephemeral=True)
            return
        panel = self._panel(str(interaction.guild_id), name)
        guild = interaction.guild
        assert guild is not None
        updated = await self._refresh_panel_message(guild, panel)
        await interaction.response.send_message(
            f"Enabled ticket panel `{name}`."
            + ("" if updated else " The saved setting changed, but I couldn't refresh its published button."),
            ephemeral=True,
        )

    @ticket_panel.command(name="disable", description="Disable a ticket panel")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def panel_disable(self, interaction: discord.Interaction, name: str, message: str | None = None):
        with Database.get_connection() as db:
            cursor = db.execute(
                "UPDATE ticket_panels SET disabled=1,disabled_message=? WHERE guild_id=? AND name=?",
                (message, str(interaction.guild_id), name),
            )
        if cursor.rowcount == 0:
            await interaction.response.send_message("Ticket panel not found.", ephemeral=True)
            return
        panel = self._panel(str(interaction.guild_id), name)
        guild = interaction.guild
        assert guild is not None
        updated = await self._refresh_panel_message(guild, panel)
        await interaction.response.send_message(
            f"Disabled ticket panel `{name}`."
            + ("" if updated else " The saved setting changed, but I couldn't refresh its published button."),
            ephemeral=True,
        )

    @ticket.command(name="close", description="Close the current ticket")
    @app_commands.guild_only()
    async def close(self, interaction: discord.Interaction):
        await self._close_ticket(interaction)

    @ticket.command(name="reopen", description="Reopen the current ticket")
    @app_commands.guild_only()
    async def reopen(self, interaction: discord.Interaction):
        if not isinstance(interaction.channel, discord.TextChannel) or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("This action only works in a ticket channel.", ephemeral=True)
            return
        ticket = self._ticket(str(interaction.channel_id))
        if ticket is None or not self._can_manage_ticket(interaction.user, ticket):
            await interaction.response.send_message(
                "Only the ticket creator or configured staff can reopen a ticket.",
                ephemeral=True,
            )
            return
        if ticket["state"] != "CLOSED":
            await interaction.response.send_message("This ticket is already open.", ephemeral=True)
            return
        with Database.get_connection() as db:
            db.execute("UPDATE tickets SET state='OPEN' WHERE channel_id=?", (str(interaction.channel_id),))
        creator = interaction.guild.get_member(int(ticket["creator_id"])) if interaction.guild else None
        if creator is not None:
            await interaction.channel.set_permissions(
                creator,
                view_channel=True,
                send_messages=True,
                read_message_history=True,
                attach_files=True,
                embed_links=True,
            )
        await self._log_action(interaction, "Ticket reopened")
        await interaction.response.send_message("Ticket reopened.", ephemeral=True)

    @ticket.command(name="claim", description="Claim the current ticket")
    @app_commands.guild_only()
    async def claim(self, interaction: discord.Interaction):
        await self._set_claim(interaction, True)

    @ticket.command(name="unclaim", description="Unclaim the current ticket")
    @app_commands.guild_only()
    async def unclaim(self, interaction: discord.Interaction):
        await self._set_claim(interaction, False)

    async def _set_claim(self, interaction: discord.Interaction, claimed: bool):
        if not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("This command can only be used in a server.", ephemeral=True)
            return
        ticket = self._ticket(str(interaction.channel_id))
        if ticket is None or not self._is_ticket_staff(interaction.user, ticket):
            await interaction.response.send_message("Only configured ticket staff can manage claims.", ephemeral=True)
            return
        with Database.get_connection() as db:
            db.execute(
                "UPDATE tickets SET claimer_id=?,claim_state=? WHERE channel_id=?",
                (
                    str(interaction.user.id) if claimed else None,
                    "CLAIMED" if claimed else "UNCLAIMED",
                    str(interaction.channel_id),
                ),
            )
        await self._log_action(interaction, "Ticket claimed" if claimed else "Ticket unclaimed")
        await interaction.response.send_message(
            "Ticket claimed." if claimed else "Ticket unclaimed.",
            ephemeral=True,
        )

    @ticket.command(name="transcript", description="Create a text transcript of this ticket")
    @app_commands.guild_only()
    async def transcript(self, interaction: discord.Interaction):
        if not isinstance(interaction.channel, discord.TextChannel) or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("This command only works in a ticket channel.", ephemeral=True)
            return
        ticket = self._ticket(str(interaction.channel_id))
        if ticket is None or not self._is_ticket_staff(interaction.user, ticket):
            await interaction.response.send_message("Only configured ticket staff can create transcripts.",
                                                    ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            sent_to_channel = await self._send_configured_transcript(interaction.channel, ticket)
            if sent_to_channel:
                await interaction.followup.send("Transcript sent to the configured transcript channel.",
                                                 ephemeral=True)
            else:
                await interaction.followup.send(
                    "No transcript channel is configured; here's the transcript.",
                    file=await self._transcript_file(interaction.channel),
                    ephemeral=True,
                )
        except (discord.HTTPException, RuntimeError, sqlite3.Error):
            await interaction.followup.send("Couldn't create or deliver the transcript.", ephemeral=True)

    @ticket.command(name="delete", description="Delete the current ticket")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def delete_ticket(self, interaction: discord.Interaction):
        if not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message("This command only works in a ticket channel.",
                                                    ephemeral=True)
            return
        ticket = self._ticket(str(interaction.channel_id))
        if ticket is None:
            await interaction.response.send_message("This channel is not a ticket.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            await self._send_configured_transcript(interaction.channel, ticket)
        except (discord.HTTPException, RuntimeError, sqlite3.Error):
            await interaction.followup.send(
                "The configured transcript failed, so the ticket was not deleted.",
                ephemeral=True,
            )
            return
        await self._log_action(interaction, "Ticket deleted")
        try:
            await interaction.channel.delete(reason="Ticket deleted")
            with Database.get_connection() as db:
                db.execute("DELETE FROM tickets WHERE channel_id=?", (str(interaction.channel_id),))
        except (discord.HTTPException, sqlite3.Error):
            await interaction.followup.send("Couldn't delete the ticket or its record.", ephemeral=True)
            return
        await interaction.followup.send("Ticket deleted.", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Tickets(bot))

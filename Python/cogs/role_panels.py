import logging
import sqlite3

import discord
from discord import app_commands
from discord.ext import commands

from database import Database

log = logging.getLogger(__name__)


class RolePanelView(discord.ui.View):
    def __init__(self, cog: "RolePanels", panel, roles):
        super().__init__(timeout=None)
        self.cog = cog
        panel_id = panel["id"]
        if panel["style"] == "SELECT":
            options = [
                discord.SelectOption(
                    label=(role["label"] or role["name"])[:100],
                    value=str(role["role_id"]),
                    description=(role["description"] or "")[:100] or None,
                    emoji=role["emoji"] or None,
                )
                for role in roles
            ]
            select = discord.ui.Select(
                custom_id=f"rolepanel:select:{panel_id}",
                placeholder="Choose your roles",
                min_values=0,
                max_values=max(1, len(options)),
                options=options,
            )
            select.callback = self.select_roles
            self.add_item(select)
            return

        styles = {
            "PRIMARY": discord.ButtonStyle.primary,
            "SECONDARY": discord.ButtonStyle.secondary,
            "SUCCESS": discord.ButtonStyle.success,
            "DANGER": discord.ButtonStyle.danger,
        }
        for index, role in enumerate(roles):
            button = discord.ui.Button(
                label=(role["label"] or role["name"])[:80],
                emoji=role["emoji"] or None,
                style=styles.get(role["button_style"], discord.ButtonStyle.secondary),
                custom_id=f"rolepanel:toggle:{panel_id}:{role['role_id']}",
                row=index // 5,
            )
            button.callback = self.toggle_role
            self.add_item(button)

    async def toggle_role(self, interaction: discord.Interaction):
        data = interaction.data
        if data is None:
            await interaction.response.send_message("That role panel control is invalid.", ephemeral=True)
            return
        custom_id = data.get("custom_id")
        if not isinstance(custom_id, str):
            await interaction.response.send_message("That role panel control is invalid.", ephemeral=True)
            return
        try:
            _, _, panel_id, role_id = custom_id.split(":", maxsplit=3)
            await self.cog._toggle_role(interaction, int(panel_id), role_id)
        except (ValueError, KeyError):
            await interaction.response.send_message("That role panel control is invalid.", ephemeral=True)

    async def select_roles(self, interaction: discord.Interaction):
        data = interaction.data
        if data is None:
            await interaction.response.send_message("That role panel control is invalid.", ephemeral=True)
            return
        custom_id = data.get("custom_id")
        if not isinstance(custom_id, str):
            await interaction.response.send_message("That role panel control is invalid.", ephemeral=True)
            return
        try:
            panel_id = int(custom_id.rsplit(":", maxsplit=1)[1])
        except (ValueError, IndexError):
            await interaction.response.send_message("That role panel control is invalid.", ephemeral=True)
            return
        values = data.get("values", [])
        if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
            await interaction.response.send_message("That role panel selection is invalid.", ephemeral=True)
            return
        await self.cog._select_roles(interaction, panel_id, set(values))


class RolePanels(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    rolepanel = app_commands.Group(name="rolepanel", description="Manage role panels")

    async def cog_load(self):
        with Database.get_connection() as db:
            panels = db.execute(
                "SELECT * FROM role_panels WHERE message_id IS NOT NULL"
            ).fetchall()
        for panel in panels:
            guild = self.bot.get_guild(int(panel["guild_id"]))
            if guild is None:
                continue
            roles = self._roles_with_names(guild, panel["id"])
            if roles:
                self.bot.add_view(RolePanelView(self, panel, roles), message_id=int(panel["message_id"]))

    @staticmethod
    def _roles_with_names(guild: discord.Guild, panel_id: int):
        with Database.get_connection() as db:
            role_rows = db.execute(
                "SELECT * FROM role_panel_roles WHERE panel_id=? ORDER BY position",
                (panel_id,),
            ).fetchall()
        roles = []
        for row in role_rows:
            role = guild.get_role(int(row["role_id"]))
            if role is not None:
                values = dict(row)
                values["name"] = role.name
                roles.append(values)
        return roles

    @rolepanel.command(name="create", description="Create a role panel")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def create(self, interaction: discord.Interaction, name: str, title: str,
                     description: str, role: discord.Role,
                     label: str | None = None, emoji: str | None = None):
        guild = interaction.guild
        member = interaction.user
        if guild is None or not isinstance(member, discord.Member):
            await interaction.response.send_message("This command can only be used in a server.", ephemeral=True)
            return
        if role.is_default() or role.managed:
            await interaction.response.send_message(
                "The @everyone role and integration-managed roles cannot be offered.",
                ephemeral=True,
            )
            return
        if guild.me is None or role >= guild.me.top_role:
            await interaction.response.send_message("My role must be above the offered role.", ephemeral=True)
            return
        is_owner = member.id == guild.owner_id
        if not is_owner and not member.guild_permissions.manage_roles:
            await interaction.response.send_message("You need Manage Roles to offer roles.", ephemeral=True)
            return
        if not is_owner and role >= member.top_role:
            await interaction.response.send_message("The offered role must be below your highest role.",
                                                    ephemeral=True)
            return
        try:
            with Database.get_connection() as db:
                cursor = db.execute(
                    "INSERT INTO role_panels(guild_id,name,title,description) VALUES(?,?,?,?)",
                    (str(interaction.guild_id), name, title, description),
                )
                db.execute(
                    "INSERT INTO role_panel_roles(panel_id,position,role_id,label,emoji) "
                    "VALUES(?,?,?,?,?)",
                    (cursor.lastrowid, 0, str(role.id), label or role.name, emoji),
                )
        except sqlite3.IntegrityError:
            await interaction.response.send_message(
                f"A role panel named `{name}` already exists.",
                ephemeral=True,
            )
            return
        await interaction.response.send_message(f"Created role panel `{name}`.", ephemeral=True)

    def _validate_role(self, interaction: discord.Interaction, role: discord.Role) -> str | None:
        guild = interaction.guild
        member = interaction.user
        if guild is None or not isinstance(member, discord.Member):
            return "This command can only be used in a server."
        if role.is_default() or role.managed:
            return "The @everyone role and integration-managed roles cannot be offered."
        if guild.me is None or role >= guild.me.top_role:
            return "My role must be above the offered role."
        if member.id != guild.owner_id and not member.guild_permissions.manage_roles:
            return "You need Manage Roles to offer roles."
        if member.id != guild.owner_id and role >= member.top_role:
            return "The offered role must be below your highest role."
        return None

    @rolepanel.command(name="add-role", description="Add a role to a panel")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def add_role(
        self,
        interaction: discord.Interaction,
        name: str,
        role: discord.Role,
        label: str | None = None,
        emoji: str | None = None,
        description: str | None = None,
    ):
        if error := self._validate_role(interaction, role):
            await interaction.response.send_message(error, ephemeral=True)
            return
        message = None
        with Database.get_connection() as db:
            panel = db.execute(
                "SELECT id FROM role_panels WHERE guild_id=? AND name=?",
                (str(interaction.guild_id), name),
            ).fetchone()
            if panel is None:
                message = "Role panel not found."
            else:
                count = db.execute(
                    "SELECT COUNT(*) FROM role_panel_roles WHERE panel_id=?",
                    (panel["id"],),
                ).fetchone()[0]
                if count >= 25:
                    message = "A role panel can contain at most 25 roles."
                else:
                    try:
                        db.execute(
                            "INSERT INTO role_panel_roles(panel_id,position,role_id,label,emoji,description) "
                            "VALUES(?,?,?,?,?,?)",
                            (
                                panel["id"],
                                count,
                                str(role.id),
                                label or role.name,
                                emoji,
                                description,
                            ),
                        )
                    except sqlite3.IntegrityError:
                        message = "That role is already in this panel."
        if message:
            await interaction.response.send_message(message, ephemeral=True)
            return
        await interaction.response.send_message(f"Added {role.mention} to `{name}`.", ephemeral=True)

    @rolepanel.command(name="remove-role", description="Remove a role from a panel")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def remove_role(self, interaction: discord.Interaction, name: str, role: discord.Role):
        message = None
        with Database.get_connection() as db:
            panel = db.execute(
                "SELECT id FROM role_panels WHERE guild_id=? AND name=?",
                (str(interaction.guild_id), name),
            ).fetchone()
            if panel is None:
                message = "Role panel not found."
                removed = False
            else:
                cursor = db.execute(
                    "DELETE FROM role_panel_roles WHERE panel_id=? AND role_id=?",
                    (panel["id"], str(role.id)),
                )
                removed = cursor.rowcount > 0
        await interaction.response.send_message(
            message or (f"Removed {role.mention} from `{name}`." if removed else "That role isn't in the panel."),
            ephemeral=True,
        )

    @rolepanel.command(name="publish", description="Publish a role panel in a channel")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def publish(self, interaction: discord.Interaction, name: str, channel: discord.TextChannel):
        await interaction.response.defer(ephemeral=True, thinking=True)
        with Database.get_connection() as db:
            panel = db.execute(
                "SELECT * FROM role_panels WHERE guild_id=? AND name=?",
                (str(interaction.guild_id), name),
            ).fetchone()
        if panel is None:
            await interaction.followup.send("Role panel not found.", ephemeral=True)
            return
        guild = interaction.guild
        assert guild is not None
        roles = self._roles_with_names(guild, panel["id"])
        if not roles:
            await interaction.followup.send("Add at least one valid role before publishing.", ephemeral=True)
            return
        if len(roles) > 25:
            await interaction.followup.send("A role panel can contain at most 25 roles.", ephemeral=True)
            return
        try:
            colour = discord.Colour.from_str(panel["colour"]) if panel["colour"] else discord.Colour.blurple()
        except ValueError:
            log.warning("Role panel %s has an invalid colour; using the default.", panel["id"])
            colour = discord.Colour.blurple()
        embed = discord.Embed(
            title=panel["title"] or "Choose your roles",
            description=panel["description"] or "Use the controls below to update your roles.",
            colour=colour,
        )
        if panel["footer_text"]:
            embed.set_footer(text=panel["footer_text"])
        if panel["image_url"]:
            embed.set_image(url=panel["image_url"])
        if panel["thumbnail_url"]:
            embed.set_thumbnail(url=panel["thumbnail_url"])
        view = RolePanelView(self, panel, roles)
        try:
            message = await channel.send(embed=embed, view=view)
            with Database.get_connection() as db:
                db.execute(
                    "UPDATE role_panels SET channel_id=?,message_id=? WHERE id=?",
                    (str(channel.id), str(message.id), panel["id"]),
                )
            self.bot.add_view(view, message_id=message.id)
        except (discord.HTTPException, sqlite3.Error):
            await interaction.followup.send(
                "Couldn't publish or save the role panel. Check the bot's channel permissions.",
                ephemeral=True,
            )
            return
        if panel["message_id"] and panel["channel_id"]:
            old_channel = guild.get_channel(int(panel["channel_id"]))
            if isinstance(old_channel, discord.TextChannel):
                try:
                    old_message = await old_channel.fetch_message(int(panel["message_id"]))
                    if old_message.id != message.id:
                        await old_message.delete()
                except discord.NotFound:
                    pass
        await interaction.followup.send(f"Published `{name}` in {channel.mention}.", ephemeral=True)

    def _panel_with_roles(self, guild: discord.Guild, panel_id: int):
        with Database.get_connection() as db:
            panel = db.execute(
                "SELECT * FROM role_panels WHERE id=? AND guild_id=?",
                (panel_id, str(guild.id)),
            ).fetchone()
            rows = db.execute(
                "SELECT * FROM role_panel_roles WHERE panel_id=? ORDER BY position",
                (panel_id,),
            ).fetchall()
        roles = []
        for row in rows:
            role = guild.get_role(int(row["role_id"]))
            if role is not None:
                value = dict(row)
                value["name"] = role.name
                roles.append(value)
        return panel, roles

    async def _panel_interaction(self, interaction: discord.Interaction, panel_id: int):
        guild = interaction.guild
        member = interaction.user
        if guild is None or not isinstance(member, discord.Member):
            await interaction.response.send_message("Role panels can only be used in a server.", ephemeral=True)
            return None
        panel, roles = self._panel_with_roles(guild, panel_id)
        if panel is None or panel["disabled"]:
            await interaction.response.send_message(
                panel["disabled_message"] if panel and panel["disabled"] else "This role panel is unavailable.",
                ephemeral=True,
            )
            return None
        required_role_id = panel["required_role_id"]
        blocked_role_id = panel["blocked_role_id"]
        if required_role_id and member.get_role(int(required_role_id)) is None:
            await interaction.response.send_message("You don't have the required role for this panel.",
                                                    ephemeral=True)
            return None
        if blocked_role_id and member.get_role(int(blocked_role_id)) is not None:
            await interaction.response.send_message("You can't use this panel with your current roles.",
                                                    ephemeral=True)
            return None
        bot_member = guild.me
        if bot_member is None or not bot_member.guild_permissions.manage_roles:
            await interaction.response.send_message("I need Manage Roles to assign panel roles.", ephemeral=True)
            return None
        role_ids = {str(role["role_id"]) for role in roles}
        invalid = False
        for panel_role in roles:
            role = guild.get_role(int(panel_role["role_id"]))
            if (
                role is None
                or role.is_default()
                or role.managed
                or not bot_member.top_role > role
            ):
                invalid = True
                break
        if invalid:
            await interaction.response.send_message(
                "A configured role is no longer assignable. Ask a server administrator to update the panel.",
                ephemeral=True,
            )
            return None
        return guild, member, panel, roles, role_ids

    async def _toggle_role(self, interaction: discord.Interaction, panel_id: int, role_id: str):
        result = await self._panel_interaction(interaction, panel_id)
        if result is None:
            return
        guild, member, panel, roles, role_ids = result
        if role_id not in role_ids:
            await interaction.response.send_message("That role is no longer part of this panel.", ephemeral=True)
            return
        role = guild.get_role(int(role_id))
        if role is None:
            await interaction.response.send_message("That role is no longer available.", ephemeral=True)
            return
        current = []
        for item in roles:
            current_role = guild.get_role(int(item["role_id"]))
            if current_role is not None and member.get_role(current_role.id):
                current.append(current_role)
        if member.get_role(role.id):
            to_remove = [role]
            to_add = []
        else:
            to_remove = current if panel["mode"] == "EXCLUSIVE" else []
            maximum = int(panel["max_roles"] or 0)
            if maximum and len(current) >= maximum and not to_remove:
                await interaction.response.send_message(
                    f"You can select at most {maximum} role(s) from this panel.",
                    ephemeral=True,
                )
                return
            to_add = [role]
        try:
            if to_remove:
                await member.remove_roles(*to_remove, reason="Role panel selection")
            if to_add:
                await member.add_roles(*to_add, reason="Role panel selection")
        except discord.HTTPException:
            await interaction.response.send_message("I couldn't update your roles. Check role permissions.",
                                                    ephemeral=True)
            return
        await interaction.response.send_message(
            f"Removed {role.mention}." if to_remove and not to_add else f"Added {role.mention}.",
            ephemeral=True,
        )

    async def _select_roles(self, interaction: discord.Interaction, panel_id: int, selected_ids: set[str]):
        result = await self._panel_interaction(interaction, panel_id)
        if result is None:
            return
        guild, member, panel, roles, role_ids = result
        if not selected_ids.issubset(role_ids):
            await interaction.response.send_message("This panel contains a role that is no longer available.",
                                                    ephemeral=True)
            return
        maximum = int(panel["max_roles"] or 0)
        if maximum and len(selected_ids) > maximum:
            await interaction.response.send_message(
                f"You can select at most {maximum} role(s) from this panel.",
                ephemeral=True,
            )
            return
        if panel["mode"] == "EXCLUSIVE" and len(selected_ids) > 1:
            await interaction.response.send_message("This panel allows one role at a time.", ephemeral=True)
            return
        selected: list[discord.Role] = []
        for role_id in selected_ids:
            role = guild.get_role(int(role_id))
            if role is None:
                await interaction.response.send_message("A selected role is no longer available.", ephemeral=True)
                return
            selected.append(role)
        panel_roles = []
        for item in roles:
            role = guild.get_role(int(item["role_id"]))
            if role is not None:
                panel_roles.append(role)
        held = [role for role in panel_roles if member.get_role(role.id)]
        selected_role_ids = {role.id for role in selected}
        to_remove = [role for role in held if role.id not in selected_role_ids]
        to_add = [role for role in selected if member.get_role(role.id) is None]
        try:
            if to_remove:
                await member.remove_roles(*to_remove, reason="Role panel selection")
            if to_add:
                await member.add_roles(*to_add, reason="Role panel selection")
        except discord.HTTPException:
            await interaction.response.send_message("I couldn't update your roles. Check role permissions.",
                                                    ephemeral=True)
            return
        await interaction.response.send_message("Your role selections were updated.", ephemeral=True)

    @rolepanel.command(name="list", description="List role panels")
    @app_commands.guild_only()
    async def list_panels(self, interaction: discord.Interaction):
        with Database.get_connection() as db:
            rows = db.execute("SELECT name,title,channel_id,message_id FROM role_panels WHERE guild_id=?",
                              (str(interaction.guild_id),)).fetchall()
        if not rows:
            await interaction.response.send_message("No role panels.", ephemeral=True)
            return
        await interaction.response.send_message("\n".join(
            f"`{row['name']}` — {row['title'] or 'Untitled'}"
            + (f" · <#{row['channel_id']}>" if row["channel_id"] else "")
            for row in rows
        ), ephemeral=True)

    @rolepanel.command(name="edit", description="Edit a role panel")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def edit(self, interaction: discord.Interaction, name: str, title: str | None = None,
                   description: str | None = None, style: str | None = None,
                   mode: str | None = None, max_roles: app_commands.Range[int, 0, 25] | None = None):
        if style and style.upper() not in {"BUTTONS", "SELECT"}:
            await interaction.response.send_message("Style must be `BUTTONS` or `SELECT`.", ephemeral=True)
            return
        if mode and mode.upper() not in {"TOGGLE", "EXCLUSIVE"}:
            await interaction.response.send_message("Mode must be `TOGGLE` or `EXCLUSIVE`.", ephemeral=True)
            return
        updates = []
        values = []
        for column, value in (("title", title), ("description", description),
                              ("style", style.upper() if style else None),
                              ("mode", mode.upper() if mode else None),
                              ("max_roles", max_roles)):
            if value is not None:
                updates.append(f"{column}=?")
                values.append(value)
        if not updates:
            await interaction.response.send_message("No changes supplied.", ephemeral=True)
            return
        values.extend((str(interaction.guild_id), name))
        with Database.get_connection() as db:
            cursor = db.execute(
                f"UPDATE role_panels SET {','.join(updates)} WHERE guild_id=? AND name=?",
                tuple(values),
            )
        await interaction.response.send_message(
            f"Updated role panel `{name}`. Republish it to apply the updated controls."
            if cursor.rowcount else "Role panel not found.",
            ephemeral=True,
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(RolePanels(bot))

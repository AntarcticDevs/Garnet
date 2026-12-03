import inspect
from dataclasses import dataclass

import discord
from discord import app_commands
from discord.ext import commands

from config import configManager, modules

MENU_ID = "help:page"
OVERVIEW = "overview"
ACCENT = discord.Colour(0x5865F2)


def _b(text: str) -> str:
    return inspect.cleandoc(text)


@dataclass(frozen=True)
class Page:
    module: str
    key: str
    emoji: str
    title: str
    summary: str
    body: str


PAGES = [
    Page("information", "information", "ℹ️", "Information", "Latency, server, user and avatar info",
         "`/ping` Shows latency. `/info` Shows server information. `/userinfo [user]` and `/avatar [user]` show member details."),
    Page("activity", "activity", "🎮", "Activity", "Set or reset the bot's presence",
         "`/activity set type text [url]` Sets the bot's activity. `/activity reset` Clears it. *Admins only.*"),
    Page("moderation", "moderation", "🛡️", "Moderation", "Ban, kick and clean up messages",
         "`/purge amount` Deletes recent messages. `/kick user [reason]` Kicks a member. `/ban user [reason]` Bans a user."),
    Page("reaction-roles", "reaction-roles", "🎭", "Reaction roles", "Give members roles with reactions or buttons",
         "`/reaction-roles add/remove/list` Manage persistent reaction and button roles. *Needs Manage Server.*"),
    Page("role-panels", "role-panels", "🎛️", "Role panels", "Posted messages where members pick roles",
         "`/rolepanel create/edit/list` Create role menus with buttons, dropdowns or reactions."),
    Page("tickets", "tickets", "🎫", "Tickets", "Panels, private channels and transcripts",
         "`/ticket panel ...` Configure panels. `/ticket close/reopen/claim/unclaim/transcript/delete` Manage tickets."),
    Page("welcomer", "welcomer", "👋", "Welcomer", "Greets new members",
         "`/welcomer setchannel/setembed/ping/enable/disable/test` Configure welcome messages."),
    Page("embeds", "embeds", "🧩", "Embeds & rules", "Build custom embeds and set rules",
         "`/embed create/edit/send/delete` Build embeds. `/rules select` chooses the server rules."),
    Page("loa", "loa", "🏖️", "Leave of absence", "Members request leave; staff review it",
         "`/loa request/cancel/list/end/stats/setup` Manage leave of absence requests."),
    Page("tags", "tags", "🏷️", "Tags", "Custom commands that reply with text or embeds",
         "`/tag list/use/create/edit/delete/prefix` Manage custom tags."),
    Page("counting", "counting", "🔢", "Counting", "A channel where everyone counts upward",
         "`/counting status/leaderboard/setup/reset/set-number/disable` Manage the counting game."),
    Page("auto-react", "autoreact", "😀", "Auto-reactions", "React to messages automatically",
         "`/autoreact add/list/remove` Manage automatic reaction rules."),
    Page("logging", "logging", "📜", "Logging", "Logs tickets, members, moderation and server events",
         "`/logs channel/toggle/status` Configure server logging."),
]


def enabled_pages() -> list[Page]:
    return [page for page in PAGES if modules.is_enabled(page.module)]


class HelpView(discord.ui.LayoutView):
    def __init__(self, bot: commands.Bot, requested: str = OVERVIEW):
        super().__init__(timeout=900)
        self.bot = bot
        bot_name = configManager.get_bot_name()
        pages = enabled_pages()
        current = next((p for p in pages if p.key == requested), None)
        thumbnail_url = configManager.get_string("help-thumbnail-url")
        if thumbnail_url is None and bot.user is not None:
            thumbnail_url = bot.user.display_avatar.url

        heading = discord.ui.TextDisplay(
            f"# {bot_name} Help\n"
            + ("Pick a feature from the menu to see its commands."
               if current is None else f"{current.emoji} **{current.title}**")
        )
        container = discord.ui.Container(accent_colour=ACCENT)
        if thumbnail_url:
            container.add_item(discord.ui.Section(heading, accessory=discord.ui.Thumbnail(thumbnail_url)))
        else:
            container.add_item(heading)
        container.add_item(discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.large))

        if current is None:
            overview = "**What I can do**\n"
            for page in pages:
                overview += f"{page.emoji} **{page.title}** · {page.summary}\n"
            overview += "\n-# Slash commands: type `/` and pick one. Many are limited to staff."
            container.add_item(discord.ui.TextDisplay(overview))
        else:
            container.add_item(discord.ui.TextDisplay(current.body))

        container.add_item(discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small))
        selected = current.key if current is not None else OVERVIEW
        options = [discord.SelectOption(label="Overview", value=OVERVIEW, emoji="🏠",
                                        description="Everything this bot can do", default=selected == OVERVIEW)]
        for page in pages:
            options.append(discord.SelectOption(label=page.title, value=page.key, emoji=page.emoji,
                                                description=page.summary, default=selected == page.key))
        self.menu = discord.ui.Select(custom_id=MENU_ID, placeholder="Browse a feature", options=options)
        self.menu.callback = self.on_select
        container.add_item(discord.ui.ActionRow(self.menu))

        link_buttons = [
            discord.ui.Button(style=discord.ButtonStyle.link, label=label, url=url)
            for key, label in (
                ("support-url", "Support Server"), ("terms-url", "Terms of Service"),
                ("privacy-url", "Privacy"), ("security-url", "Security"),
            )
            if (url := configManager.get_string(key)) is not None
        ]
        if link_buttons:
            container.add_item(discord.ui.ActionRow(*link_buttons))
        container.add_item(discord.ui.TextDisplay(
            f"-# {bot_name} · {len(pages)} feature" + ("s" if len(pages) != 1 else "") + " enabled"
        ))
        self.add_item(container)

    async def on_select(self, interaction: discord.Interaction):
        await interaction.response.edit_message(view=HelpView(self.bot, self.menu.values[0]))


class Help(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="help", description="Shows what this bot can do")
    async def help_command(self, interaction: discord.Interaction):
        await interaction.response.send_message(view=HelpView(self.bot), ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Help(bot))

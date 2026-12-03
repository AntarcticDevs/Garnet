from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands


class Activity(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    activity = app_commands.Group(name="activity", description="Manage the bot's activity")

    @activity.command(name="set", description="Set the bot's activity")
    @app_commands.choices(
        type=[
            app_commands.Choice(name="Playing", value="playing"),
            app_commands.Choice(name="Watching", value="watching"),
            app_commands.Choice(name="Listening", value="listening"),
            app_commands.Choice(name="Competing", value="competing"),
            app_commands.Choice(name="Streaming", value="streaming"),
            app_commands.Choice(name="Custom Status", value="custom"),
        ]
    )
    async def set_activity(
        self,
        interaction: discord.Interaction,
        type: app_commands.Choice[str],
        text: str,
        url: str | None = None,
    ):
        if not await self.bot.is_owner(interaction.user):
            await interaction.response.send_message(
                "Only the bot owner can change the bot's global activity.",
                ephemeral=True,
            )
            return

        if type.value == "streaming" and (not url or "twitch.tv" not in url.lower() and "youtube.com" not in url.lower()):
            await interaction.response.send_message(
                "Streaming activities require a Twitch or YouTube URL.",
                ephemeral=True,
            )
            return

        activities = {
            "playing": discord.ActivityType.playing,
            "watching": discord.ActivityType.watching,
            "listening": discord.ActivityType.listening,
            "competing": discord.ActivityType.competing,
            "streaming": discord.ActivityType.streaming,
            "custom": discord.ActivityType.custom,
        }
        if type.value == "custom":
            activity = discord.CustomActivity(name=text)
        else:
            activity = discord.Activity(type=activities[type.value], name=text, url=url)
        await self.bot.change_presence(activity=activity)
        await interaction.response.send_message("Activity updated successfully!", ephemeral=True)

    @activity.command(name="reset", description="Remove the bot's activity")
    async def reset_activity(self, interaction: discord.Interaction):
        if not await self.bot.is_owner(interaction.user):
            await interaction.response.send_message(
                "Only the bot owner can change the bot's global activity.",
                ephemeral=True,
            )
            return
        await self.bot.change_presence(activity=None)
        await interaction.response.send_message("Activity reset successfully!", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Activity(bot))

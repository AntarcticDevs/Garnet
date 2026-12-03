import discord
from discord import app_commands
from discord.ext import commands

from config.configManager import default_embed_colour
from .userInfo import userInfo


class Information(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="ping", description="Shows the bot's latency")
    async def ping(self, interaction: discord.Interaction):
        await interaction.response.send_message(
            f"Pong! **{round(self.bot.latency * 1000)} ms**",
            ephemeral=True,
        )

    @app_commands.command(name="info", description="Shows information about this server")
    @app_commands.guild_only()
    async def info(self, interaction: discord.Interaction):
        guild = interaction.guild
        assert guild is not None
        embed = discord.Embed(
            title=guild.name,
            color=discord.Colour.from_str(default_embed_colour()),
        )
        embed.set_thumbnail(url=guild.icon.url if guild.icon else None)
        embed.add_field(name="Server ID", value=guild.id, inline=True)
        embed.add_field(name="Owner", value=f"<@{guild.owner_id}>", inline=True)
        embed.add_field(name="Members", value=guild.member_count or "Unknown", inline=True)
        embed.add_field(name="Created", value=f"<t:{int(guild.created_at.timestamp())}:F>", inline=False)
        await interaction.response.send_message(embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(Information(bot))
    await bot.add_cog(userInfo(bot))

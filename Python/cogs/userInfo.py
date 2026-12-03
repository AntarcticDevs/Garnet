import discord
from discord.ext import commands
from config.configManager import default_embed_colour


class userInfo(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        
        
    @commands.hybrid_command(
        name="userinfo",
        description="Shows information about the user"
    )
    async def userinfo(self, ctx: commands.Context, user: discord.User | discord.Member | None = None):
        await ctx.defer()
        
        target = user or ctx.author

        embed = discord.Embed(
            title=f"User Information of {target.name}",
            color=discord.Colour.from_str(default_embed_colour())
        )

        created_ts = int(target.created_at.timestamp()) if target.created_at else None

        embed.add_field(name="Username:", value=target.name, inline=False)
        embed.add_field(name="ID:", value=str(target.id), inline=False)
        embed.add_field(name="Account Created:", value=f"<t:{created_ts}:F>" if created_ts else "Unknown", inline=False)

        if ctx.guild and isinstance(target, discord.Member):
            joined_ts = int(target.joined_at.timestamp()) if target.joined_at else None
            roles_list = [role.mention for role in reversed(target.roles[1:])]
            roles_str = " ".join(roles_list) if roles_list else "No roles"
            if len(roles_str) > 1024:
                roles_str = roles_str[:1021].rsplit(" ", 1)[0] + "…"

            embed.add_field(name="Joined Server:", value=f"<t:{joined_ts}:F>" if joined_ts else "Unknown", inline=False)
            embed.add_field(name="Roles:", value=roles_str, inline=False)
            

        if target.display_avatar:
            embed.set_thumbnail(url=target.display_avatar.url)

        if not target.banner:
            try:
                target = await self.bot.fetch_user(target.id)
            except discord.HTTPException:
                pass

        if target.banner:
            embed.set_image(url=target.banner.url)

        content = target.mention if ctx.author == target else None
        await ctx.send(content=content, embed=embed)


    @commands.hybrid_command(name='avatar', description='Shows the avatar of a user')
    async def avatar(self, ctx: commands.Context, user: discord.User | discord.Member | None = None):
        guild = ctx.guild

        await ctx.defer()

        target = user or ctx.author

        view = discord.ui.View()

        button = discord.ui.Button(
            label="Open Avatar",
            url=target.display_avatar.url,
            style=discord.ButtonStyle.link
        )

        view.add_item(button)

        avatar_embed = discord.Embed(title=f"User Avatar of {target.name}")

        avatar_embed.set_image(url=target.display_avatar.url)
        avatar_embed.color=discord.Colour.from_str(default_embed_colour())

        if ctx.author == target:
            await ctx.send(content=target.mention, embed=avatar_embed, view=view)
        else:
            await ctx.send(embed=avatar_embed, view=view)
            

async def setup(bot: commands.Bot):
    await bot.add_cog(userInfo(bot))
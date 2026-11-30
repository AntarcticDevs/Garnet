package commands;

import logging.LogCategory;
import logging.LogService;
import utils.Log;
import java.awt.Color;
import net.dv8tion.jda.api.Permission;
import net.dv8tion.jda.api.entities.Member;
import net.dv8tion.jda.api.events.interaction.command.SlashCommandInteractionEvent;
import net.dv8tion.jda.api.hooks.ListenerAdapter;
import net.dv8tion.jda.api.interactions.commands.DefaultMemberPermissions;
import net.dv8tion.jda.api.interactions.commands.OptionType;
import net.dv8tion.jda.api.interactions.commands.build.CommandData;
import net.dv8tion.jda.api.interactions.commands.build.Commands;
import net.dv8tion.jda.api.interactions.commands.build.OptionData;
import net.dv8tion.jda.api.EmbedBuilder;
import org.jspecify.annotations.Nullable;

import config.ConfigManager;

public class Kick extends ListenerAdapter implements Command {
        @Override
        public CommandData getCommandData() {
                return Commands.slash("kick", "Kick a member from this server")
                                .addOptions(
                                                new OptionData(OptionType.USER, "user", "The member to kick", true),
                                                new OptionData(OptionType.STRING, "reason", "Reason for the kick",
                                                                false)
                                                                .setMaxLength(512))
                                .setDefaultPermissions(DefaultMemberPermissions.enabledFor(Permission.KICK_MEMBERS));
        }

        private void notifyUser(Member member, String title, String text, @Nullable String reason) {
                EmbedBuilder embed = new EmbedBuilder()
                                .setTitle(title)
                                .setDescription(text)
                                .setColor(Color.RED);

                if (reason != null && !reason.isBlank()) {
                        embed.addField("Reason", reason, false);
                }

                String botName = ConfigManager.getBotName();
                if (botName != null && !botName.isBlank()) {
                        embed.setFooter(botName);
                }

                member.getUser().openPrivateChannel()
                                .flatMap(channel -> channel.sendMessageEmbeds(embed.build()))
                                .queue(
                                                message -> System.out.println("DM sent successfully!"),
                                                error -> System.out.println(
                                                                "Could not send DM (user may have DMs disabled)."));
        }

        @Override
        public void onSlashCommandInteraction(SlashCommandInteractionEvent event) {
                if (!"kick".equals(event.getName())) {
                        return;
                }

                if (event.getGuild() == null) {
                        event.reply("This command can only be used in a server.")
                                        .setEphemeral(true)
                                        .queue();
                        return;
                }

                if (event.getMember() == null || !event.getMember().hasPermission(Permission.KICK_MEMBERS)) {
                        event.reply("You need the Kick Members permission to use this command.")
                                        .setEphemeral(true)
                                        .queue();
                        return;
                }

                if (!event.getGuild().getSelfMember().hasPermission(Permission.KICK_MEMBERS)) {
                        event.reply("I need the Kick Members permission to use this command.")
                                        .setEphemeral(true)
                                        .queue();
                        return;
                }

                Member target = event.getOption("user").getAsMember();
                if (target == null) {
                        event.reply("Please choose a member of this server.")
                                        .setEphemeral(true)
                                        .queue();
                        return;
                }

                if (target.equals(event.getMember()) || target.equals(event.getGuild().getSelfMember())
                                || !event.getMember().canInteract(target)
                                || !event.getGuild().getSelfMember().canInteract(target)) {
                        event.reply("I can't kick that member because they are you, the bot, or have a higher role.")
                                        .setEphemeral(true)
                                        .queue();
                        return;
                }

                String reason = event.getOption("reason") == null
                                ? "No reason provided"
                                : event.getOption("reason").getAsString();

                event.deferReply(true).queue(hook -> target.kick().reason(reason).queue(
                                ignored -> {
                                        notifyUser(
                                                        target,
                                                        "Kicked",
                                                        "You have been kicked from **" + event.getGuild().getName()
                                                                        + "**",
                                                        reason);

                                        hook.sendMessage("Kicked " + target.getUser().getAsMention() + ".").queue();

                                        LogService.send(event.getGuild(), LogCategory.MODERATION,
                                                        LogService.embed("Member kicked", LogService.RED)
                                                                        .setDescription(target.getUser().getAsMention()
                                                                                        + " ("
                                                                                        + target.getUser().getName()
                                                                                        + ", `" + target.getId() + "`)")
                                                                        .addField("Moderator",
                                                                                        event.getUser().getAsMention(),
                                                                                        true)
                                                                        .addField("Reason", reason, false));
                                },
                                error -> {
                                        Log.error("Kick.onSlashCommandInteraction failed", error);
                                        hook.sendMessage(
                                                        "I couldn't kick that member. Check my permissions and role hierarchy.")
                                                        .queue();
                                }));

        }
}

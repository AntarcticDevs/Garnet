
package commands;

import utils.Log;
import config.ConfigManager;
import logging.LogCategory;
import logging.LogService;

import net.dv8tion.jda.api.Permission;
import net.dv8tion.jda.api.entities.Member;
import net.dv8tion.jda.api.entities.User;
import net.dv8tion.jda.api.events.interaction.command.SlashCommandInteractionEvent;
import net.dv8tion.jda.api.hooks.ListenerAdapter;
import net.dv8tion.jda.api.interactions.commands.DefaultMemberPermissions;
import net.dv8tion.jda.api.interactions.commands.OptionType;
import net.dv8tion.jda.api.interactions.commands.build.CommandData;
import net.dv8tion.jda.api.interactions.commands.build.Commands;
import net.dv8tion.jda.api.interactions.commands.build.OptionData;
import net.dv8tion.jda.api.EmbedBuilder;

import org.jspecify.annotations.Nullable;

import java.awt.Color;
import java.util.concurrent.TimeUnit;

public class Ban extends ListenerAdapter implements Command {

        @Override
        public CommandData getCommandData() {
                return Commands.slash("ban", "Ban a user from this server")
                                .addOptions(
                                                new OptionData(OptionType.USER, "user", "The user to ban", true),
                                                new OptionData(OptionType.STRING, "reason", "Reason for the ban", false)
                                                                .setMaxLength(512))
                                .setDefaultPermissions(DefaultMemberPermissions.enabledFor(Permission.BAN_MEMBERS));
        }

        private void notifyUser(User user, String title, String text, @Nullable String reason) {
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

                user.openPrivateChannel()
                                .flatMap(channel -> channel.sendMessageEmbeds(embed.build()))
                                .queue(
                                                message -> System.out.println("DM sent successfully!"),
                                                error -> System.out.println(
                                                                "Could not send DM (user may have DMs disabled)."));
        }

        @Override
        public void onSlashCommandInteraction(SlashCommandInteractionEvent event) {
                if (!"ban".equals(event.getName())) {
                        return;
                }

                if (event.getGuild() == null) {
                        event.reply("This command can only be used in a server.")
                                        .setEphemeral(true)
                                        .queue();
                        return;
                }

                if (event.getMember() == null || !event.getMember().hasPermission(Permission.BAN_MEMBERS)) {
                        event.reply("You need the Ban Members permission to use this command.")
                                        .setEphemeral(true)
                                        .queue();
                        return;
                }

                if (!event.getGuild().getSelfMember().hasPermission(Permission.BAN_MEMBERS)) {
                        event.reply("I need the Ban Members permission to use this command.")
                                        .setEphemeral(true)
                                        .queue();
                        return;
                }

                User user = event.getOption("user").getAsUser();
                Member targetMember = event.getGuild().getMember(user);

                if (user.equals(event.getJDA().getSelfUser())
                                || user.equals(event.getUser())
                                || (targetMember != null && !event.getMember().canInteract(targetMember))
                                || (targetMember != null
                                                && !event.getGuild().getSelfMember().canInteract(targetMember))) {
                        event.reply("I can't ban that user because they are you, the bot, or have a higher role.")
                                        .setEphemeral(true)
                                        .queue();
                        return;
                }

                String reason = event.getOption("reason") == null
                                ? "No reason provided"
                                : event.getOption("reason").getAsString();

                event.deferReply(true).queue(hook -> event.getGuild()
                                .ban(user, 0, TimeUnit.SECONDS)
                                .reason(reason)
                                .queue(
                                                ignored -> {
                                                        notifyUser(
                                                                        user,
                                                                        "Banned",
                                                                        "You have been banned from **"
                                                                                        + event.getGuild().getName()
                                                                                        + "**",
                                                                        reason);

                                                        hook.sendMessage("Banned " + user.getAsMention() + ".").queue();

                                                        LogService.send(event.getGuild(), LogCategory.MODERATION,
                                                                        LogService.embed("Member banned",
                                                                                        LogService.RED)
                                                                                        .setDescription(user
                                                                                                        .getAsMention()
                                                                                                        + " ("
                                                                                                        + user.getName()
                                                                                                        + ", `"
                                                                                                        + user.getId()
                                                                                                        + "`)")
                                                                                        .addField("Moderator", event
                                                                                                        .getUser()
                                                                                                        .getAsMention(),
                                                                                                        true)
                                                                                        .addField("Reason", reason,
                                                                                                        false));
                                                },
                                                error -> {
                                                        Log.error("Ban.onSlashCommandInteraction failed", error);
                                                        hook.sendMessage(
                                                                        "I couldn't ban that user. Check my permissions and role hierarchy.")
                                                                        .queue();
                                                }));
        }
}

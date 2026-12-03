package commands;

import database.Database;
import database.DMConsentStore;
import net.dv8tion.jda.api.events.interaction.command.CommandAutoCompleteInteractionEvent;
import net.dv8tion.jda.api.events.interaction.command.SlashCommandInteractionEvent;
import net.dv8tion.jda.api.hooks.ListenerAdapter;
import net.dv8tion.jda.api.interactions.commands.Command.Choice;
import net.dv8tion.jda.api.interactions.commands.OptionType;
import net.dv8tion.jda.api.interactions.commands.OptionMapping;
import net.dv8tion.jda.api.interactions.commands.build.CommandData;
import net.dv8tion.jda.api.interactions.commands.build.Commands;
import net.dv8tion.jda.api.interactions.commands.build.OptionData;
import net.dv8tion.jda.api.requests.restaction.MessageCreateAction;
import net.dv8tion.jda.api.Permission;
import net.dv8tion.jda.api.entities.Member;
import net.dv8tion.jda.api.entities.User;
import net.dv8tion.jda.api.entities.Guild;
import net.dv8tion.jda.api.entities.Message;
import net.dv8tion.jda.api.interactions.InteractionHook;
import utils.Log;

import net.dv8tion.jda.api.components.actionrow.ActionRow;
import net.dv8tion.jda.api.components.buttons.Button;


import org.jspecify.annotations.Nullable;

import utils.EmbedManager;

import net.dv8tion.jda.api.EmbedBuilder;
import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.ArrayList;
import java.util.List;

public class DMCommand extends ListenerAdapter implements Command {

    @Override
    public CommandData getCommandData() {
        return Commands.slash("dm", "Send a private message to a server member")
                .addOption(OptionType.USER, "user", "The member to message", true)
                .addOption(OptionType.STRING, "message", "The message to send (optional)", false)
                .addOptions(new OptionData(OptionType.STRING, "embed", "A saved embed to include", false)
                        .setAutoComplete(true));
    }

@Override
        public void onSlashCommandInteraction(SlashCommandInteractionEvent event) {
            if (!"dm".equals(event.getName())) {
                return;
            }
        

        if (event.getGuild() == null) {
                event.reply("This command can only be used in a server.")
                                .setEphemeral(true).queue();
                return;
            }

        if (event.getMember() == null || !event.getMember().hasPermission(Permission.MANAGE_SERVER)) {
                event.reply("You need the Manage Server permission to use this command.")
                                .setEphemeral(true).queue();
                        return;
                }

        OptionMapping userOption = event.getOption("user");
        Member target = userOption == null ? null : userOption.getAsMember();
        if (target == null) {
                event.reply("Please choose a member of this server.")
                                .setEphemeral(true)
                                .queue();
                return;
        }

        OptionMapping messageOption = event.getOption("message");
        String message = messageOption == null ? null : messageOption.getAsString();
        OptionMapping embedOption = event.getOption("embed");
        if (message != null && message.length() > Message.MAX_CONTENT_LENGTH) {
            event.reply("The message cannot be longer than " + Message.MAX_CONTENT_LENGTH + " characters.")
                    .setEphemeral(true)
                    .queue();
            return;
        }

        if (target.getUser().isBot()) {
            event.reply("Bots cannot receive announcements from this command.")
                    .setEphemeral(true)
                    .queue();
            return;
        }

        try {
            if (!DMConsentStore.hasConsent(event.getGuild().getId(), target.getId())) {
                event.reply("That member has not opted in to server DMs.")
                        .setEphemeral(true).queue();
                return;
            }
        } catch (SQLException exception) {
            Log.error("DMCommand couldn't check the member's consent", exception);
            event.reply("Couldn't verify the member's DM preference, so no message was sent.")
                    .setEphemeral(true).queue();
            return;
        }

        event.deferReply(true).queue(hook -> processAnnouncement(
                target,
                message,
                embedOption,
                event.getGuild(),
                event.getUser().getId(),
                hook
        ));
    }

    private void processAnnouncement(Member target, @Nullable String message,
                                     @Nullable OptionMapping embedOption, Guild guild,
                                     String actorId, InteractionHook hook) {
        EmbedBuilder embed = null;
        if (embedOption != null) {
            try {
                embed = EmbedManager.loadEmbed(guild, target, embedOption.getAsString());
            } catch (SQLException exception) {
                Log.error("DMCommand.processAnnouncement failed to load embed", exception);
                hook.editOriginal("The saved embed could not be loaded.")
                        .queue();
                return;
            }

            if (embed == null) {
                hook.editOriginal("That saved embed could not be found.")
                        .queue();
                return;
            }

            if (embed.isEmpty()) {
                hook.editOriginal("That saved embed is empty. Edit it before sending.")
                        .queue();
                return;
            }
        }

        if ((message == null || message.isBlank()) && embed == null) {
            hook.editOriginal("Provide a message, a saved embed, or both.")
                    .queue();
            return;
        }

        try {
            if (!DMConsentStore.hasConsent(guild.getId(), target.getId())) {
                hook.editOriginal("That member has opted out, so no message was sent.").queue();
                return;
            }
            long auditId = DMConsentStore.startAudit(
                    guild.getId(), actorId, "DIRECT", target.getId(), 1);
            sendDM(target, message, embed, guild, auditId, hook);
        } catch (SQLException exception) {
            Log.error("DMCommand couldn't create a DM audit entry", exception);
            hook.editOriginal("Couldn't record the DM audit entry, so no message was sent.")
                    .queue();
        }
    }

    private void sendDM(Member member, @Nullable String message, @Nullable EmbedBuilder embed,
                        Guild guild, long auditId, InteractionHook hook) {
            User user = member.getUser();
            Button button = Button.link("https://youtu.be/dQw4w9WgXcQ?si=o_p8BNDF806FcNob",
                    "Sent from " + guild.getName()).asDisabled();

            user.openPrivateChannel()
                    .flatMap(channel -> {
                        MessageCreateAction sendAction = null;

                        if (message != null && !message.isBlank()) {
                            sendAction = channel.sendMessage(message);
                        }

                        if (embed != null) {
                            if (sendAction == null) {
                                sendAction = channel.sendMessageEmbeds(embed.build());
                            } else {
                                sendAction = sendAction.setEmbeds(embed.build());
                            }
                        }

                        return sendAction == null ? null : sendAction.setComponents(ActionRow.of(button));
                    })
                    .queue(
                            dmSent -> {
                                recordAttempt(auditId, true);
                                hook.editOriginal("The private message was sent successfully.")
                                        .queue();
                            },
                            error -> {
                                Log.error("DMCommand.sendDM could not deliver a private message", error);
                                recordAttempt(auditId, false);
                                hook.editOriginal("Could not send the DM. The member may have DMs disabled.")
                                        .queue();
                            }
                    );
    }

    private void recordAttempt(long auditId, boolean delivered) {
        try {
            DMConsentStore.completeAttempt(auditId, delivered);
        } catch (SQLException exception) {
            Log.error("DMCommand couldn't update the DM audit entry", exception);
        }
    }


    @Override
    public void onCommandAutoCompleteInteraction(CommandAutoCompleteInteractionEvent event) {
        if (!"dm".equals(event.getName())
                || !"embed".equals(event.getFocusedOption().getName())) {
            return;
        }

        if (event.getGuild() == null) {
            event.replyChoices(List.of()).queue();
            return;
        }

        String sql = "SELECT name FROM embeds WHERE guild_id = ? AND name LIKE ? COLLATE NOCASE ORDER BY name LIMIT 25";
        String search = "%" + event.getFocusedOption().getValue() + "%";
        List<Choice> choices = new ArrayList<>();

        try (Connection connection = Database.getConnection();
             PreparedStatement statement = connection.prepareStatement(sql)) {
            statement.setString(1, event.getGuild().getId());
            statement.setString(2, search);

            try (ResultSet resultSet = statement.executeQuery()) {
                while (resultSet.next()) {
                    String name = resultSet.getString("name");
                    choices.add(new Choice(name, name));
                }
            }

            event.replyChoices(choices).queue();
        } catch (SQLException exception) {
            Log.error("DMCommand.onCommandAutoCompleteInteraction failed", exception);
            event.replyChoices(List.of()).queue();
        }
    }
}

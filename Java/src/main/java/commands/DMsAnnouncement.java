package commands;

import database.Database;
import net.dv8tion.jda.api.EmbedBuilder;
import net.dv8tion.jda.api.Permission;
import net.dv8tion.jda.api.entities.Guild;
import net.dv8tion.jda.api.entities.Member;
import net.dv8tion.jda.api.entities.Message;
import net.dv8tion.jda.api.entities.User;
import net.dv8tion.jda.api.events.interaction.command.CommandAutoCompleteInteractionEvent;
import net.dv8tion.jda.api.events.interaction.command.SlashCommandInteractionEvent;
import net.dv8tion.jda.api.hooks.ListenerAdapter;
import net.dv8tion.jda.api.interactions.InteractionHook;
import net.dv8tion.jda.api.interactions.commands.Command.Choice;
import net.dv8tion.jda.api.interactions.commands.OptionMapping;
import net.dv8tion.jda.api.interactions.commands.OptionType;
import net.dv8tion.jda.api.interactions.commands.build.CommandData;
import net.dv8tion.jda.api.interactions.commands.build.Commands;
import net.dv8tion.jda.api.interactions.commands.build.OptionData;
import net.dv8tion.jda.api.requests.restaction.MessageCreateAction;
import net.dv8tion.jda.api.components.actionrow.ActionRow;
import net.dv8tion.jda.api.components.buttons.Button;
import org.jspecify.annotations.Nullable;
import utils.EmbedManager;
import utils.Log;

import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;

public class DMsAnnouncement extends ListenerAdapter implements Command {

    @Override
    public CommandData getCommandData() {
        return Commands.slash("dm-announcement", "Send a private message to all server members")
                .addOption(OptionType.STRING, "message", "The message to send (optional)", false)
                .addOptions(new OptionData(OptionType.STRING, "embed", "A saved embed to include", false)
                        .setAutoComplete(true));
    }

    @Override
    public void onSlashCommandInteraction(SlashCommandInteractionEvent event) {
        if (!"dm-announcement".equals(event.getName())) {
            return;
        }

        if (event.getGuild() == null) {
            event.reply("This command can only be used in a server.").setEphemeral(true).queue();
            return;
        }

        if (event.getMember() == null || !event.getMember().hasPermission(Permission.MANAGE_SERVER)) {
            event.reply("You need the Manage Server permission to use this command.")
                    .setEphemeral(true)
                    .queue();
            return;
        }

        OptionMapping messageOption = event.getOption("message");
        String message = messageOption == null ? null : messageOption.getAsString();
        OptionMapping embedOption = event.getOption("embed");
        String embedName = embedOption == null ? null : embedOption.getAsString();

        if (message != null && message.length() > Message.MAX_CONTENT_LENGTH) {
            event.reply("The message cannot be longer than " + Message.MAX_CONTENT_LENGTH + " characters.")
                    .setEphemeral(true)
                    .queue();
            return;
        }
        if ((message == null || message.isBlank()) && embedName == null) {
            event.reply("Provide a message, a saved embed, or both.").setEphemeral(true).queue();
            return;
        }

        Guild guild = event.getGuild();
        event.deferReply(true).queue(hook -> guild.loadMembers()
                .onSuccess(members -> processAnnouncement(guild, members, message, embedName, hook))
                .onError(error -> {
                    Log.error("DMsAnnouncement failed to load server members", error);
                    hook.editOriginal("Could not load the server members, so no messages were sent.")
                            .queue();
                }));
    }

    private void processAnnouncement(Guild guild, List<Member> members, @Nullable String message,
                                     @Nullable String embedName, InteractionHook hook) {
        List<Member> recipients = members.stream()
                .filter(member -> !member.getUser().isBot())
                .toList();
        if (recipients.isEmpty()) {
            hook.editOriginal("There are no non-bot members to message.").queue();
            return;
        }

        EmbedBuilder firstEmbed = null;
        if (embedName != null) {
            try {
                firstEmbed = EmbedManager.loadEmbed(guild, recipients.get(0), embedName);
            } catch (SQLException exception) {
                Log.error("DMsAnnouncement.processAnnouncement failed to load embed", exception);
                hook.editOriginal("The saved embed could not be loaded.").queue();
                return;
            }

            if (firstEmbed == null) {
                hook.editOriginal("That saved embed could not be found.").queue();
                return;
            }
            if (firstEmbed.isEmpty()) {
                hook.editOriginal("That saved embed is empty. Edit it before sending.").queue();
                return;
            }
        }

        AtomicInteger completed = new AtomicInteger();
        AtomicInteger delivered = new AtomicInteger();
        AtomicInteger failed = new AtomicInteger();
        Member firstRecipient = recipients.get(0);

        for (Member recipient : recipients) {
            EmbedBuilder embed = firstEmbed;
            if (embedName != null && recipient != firstRecipient) {
                try {
                    embed = EmbedManager.loadEmbed(guild, recipient, embedName);
                } catch (SQLException exception) {
                    Log.error("DMsAnnouncement failed to load a recipient-specific embed", exception);
                    recordFailure(completed, delivered, failed, recipients.size(), hook);
                    continue;
                }
            }
            sendDM(recipient, message, embed, guild, completed, delivered, failed, recipients.size(), hook);
        }
    }

    private void sendDM(Member member, @Nullable String message, @Nullable EmbedBuilder embed, Guild guild,
                        AtomicInteger completed, AtomicInteger delivered, AtomicInteger failed,
                        int total, InteractionHook hook) {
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
                            sendAction = channel.sendMessageEmbeds(embed.build())
                                    .setComponents(ActionRow.of(button));
                        } else {
                            sendAction = sendAction.setEmbeds(embed.build())
                                    .setComponents(ActionRow.of(button));
                        }
                    }
                    return sendAction;
                })
                .queue(
                        ignored -> {
                            delivered.incrementAndGet();
                            recordCompletion(completed, delivered, failed, total, hook);
                        },
                        error -> {
                            Log.error("DMsAnnouncement.sendDM could not deliver a private message", error);
                            recordFailure(completed, delivered, failed, total, hook);
                        }
                );
    }

    private void recordFailure(AtomicInteger completed, AtomicInteger delivered, AtomicInteger failed,
                               int total, InteractionHook hook) {
        failed.incrementAndGet();
        recordCompletion(completed, delivered, failed, total, hook);
    }

    private void recordCompletion(AtomicInteger completed, AtomicInteger delivered, AtomicInteger failed,
                                  int total, InteractionHook hook) {
        if (completed.incrementAndGet() == total) {
            hook.editOriginal("Announcement complete: sent to " + delivered.get() + " of " + total
                    + " members; " + failed.get() + " could not be reached.")
                    .queue();
        }
    }

    @Override
    public void onCommandAutoCompleteInteraction(CommandAutoCompleteInteractionEvent event) {
        if (!"dm-announcement".equals(event.getName())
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
            Log.error("DMsAnnouncement.onCommandAutoCompleteInteraction failed", exception);
            event.replyChoices(List.of()).queue();
        }
    }
}

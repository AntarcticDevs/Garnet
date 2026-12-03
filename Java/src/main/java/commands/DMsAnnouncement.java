package commands;

import database.Database;
import database.DMConsentStore;
import net.dv8tion.jda.api.EmbedBuilder;
import net.dv8tion.jda.api.Permission;
import net.dv8tion.jda.api.entities.Guild;
import net.dv8tion.jda.api.entities.Member;
import net.dv8tion.jda.api.entities.Message;
import net.dv8tion.jda.api.entities.User;
import net.dv8tion.jda.api.events.interaction.command.CommandAutoCompleteInteractionEvent;
import net.dv8tion.jda.api.events.interaction.command.SlashCommandInteractionEvent;
import net.dv8tion.jda.api.events.interaction.component.ButtonInteractionEvent;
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
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;

public class DMsAnnouncement extends ListenerAdapter implements Command {

    private static final String CONFIRM_PREFIX = "dm-announcement:confirm:";
    private static final long CONFIRMATION_TTL_MILLIS = 120_000L;
    private final Map<String, PendingAnnouncement> pendingAnnouncements = new ConcurrentHashMap<>();

    private record PendingAnnouncement(String actorId, Guild guild, List<Member> recipients,
                                       @Nullable String message, @Nullable String embedName,
                                       long expiresAtMillis) {
    }

    @Override
    public CommandData getCommandData() {
        return Commands.slash("dm-announcement", "Message opted-in members after confirmation")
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
        Set<String> optedInIds;
        try {
            optedInIds = DMConsentStore.optedInUserIds(guild.getId());
        } catch (SQLException exception) {
            Log.error("DMsAnnouncement couldn't load member consent", exception);
            event.reply("Couldn't verify member preferences, so no messages were sent.")
                    .setEphemeral(true).queue();
            return;
        }
        if (optedInIds.isEmpty()) {
            event.reply("No members have opted in to server DMs.")
                    .setEphemeral(true).queue();
            return;
        }

        Set<String> consentedIds = optedInIds;
        event.deferReply(true).queue(hook -> guild.loadMembers()
                .onSuccess(members -> showConfirmation(
                        guild,
                        members.stream()
                                .filter(member -> !member.getUser().isBot())
                                .filter(member -> consentedIds.contains(member.getId()))
                                .toList(),
                        message,
                        embedName,
                        event.getUser().getId(),
                        hook))
                .onError(error -> {
                    Log.error("DMsAnnouncement failed to load server members", error);
                    hook.editOriginal("Could not load the server members, so no messages were sent.")
                            .queue();
                }));
    }

    private void showConfirmation(Guild guild, List<Member> recipients, @Nullable String message,
                                  @Nullable String embedName, String actorId, InteractionHook hook) {
        if (recipients.isEmpty()) {
            hook.editOriginal("No non-bot members have opted in to server DMs.").queue();
            return;
        }

        pendingAnnouncements.entrySet().removeIf(entry ->
                entry.getValue().expiresAtMillis() < System.currentTimeMillis());
        String confirmationId = CONFIRM_PREFIX + UUID.randomUUID();
        pendingAnnouncements.put(confirmationId, new PendingAnnouncement(
                actorId, guild, List.copyOf(recipients), message, embedName,
                System.currentTimeMillis() + CONFIRMATION_TTL_MILLIS));
        hook.editOriginal("This will DM **" + recipients.size()
                        + "** opted-in non-bot members. Confirm to proceed.")
                .setComponents(ActionRow.of(Button.danger(confirmationId, "Confirm announcement")))
                .queue();
    }

    @Override
    public void onButtonInteraction(ButtonInteractionEvent event) {
        String componentId = event.getComponentId();
        if (!componentId.startsWith(CONFIRM_PREFIX)) {
            return;
        }
        PendingAnnouncement pending = pendingAnnouncements.get(componentId);
        if (pending == null || pending.expiresAtMillis() < System.currentTimeMillis()) {
            pendingAnnouncements.remove(componentId);
            event.reply("This confirmation has expired. Run `/dm-announcement` again.")
                    .setEphemeral(true).queue();
            return;
        }
        if (!pending.actorId().equals(event.getUser().getId())) {
            event.reply("Only the administrator who started this announcement can confirm it.")
                    .setEphemeral(true).queue();
            return;
        }
        if (!pendingAnnouncements.remove(componentId, pending)) {
            event.reply("This announcement has already been confirmed.")
                    .setEphemeral(true).queue();
            return;
        }

        Set<String> optedInIds;
        try {
            optedInIds = DMConsentStore.optedInUserIds(pending.guild().getId());
        } catch (SQLException exception) {
            Log.error("DMsAnnouncement couldn't recheck member consent", exception);
            event.reply("Couldn't verify member preferences, so no messages were sent.")
                    .setEphemeral(true).queue();
            return;
        }
        List<Member> recipients = pending.recipients().stream()
                .filter(member -> optedInIds.contains(member.getId()))
                .filter(member -> pending.guild().getMemberById(member.getId()) != null)
                .toList();
        if (recipients.isEmpty()) {
            event.reply("No members remain opted in, so no DMs were sent.")
                    .setEphemeral(true).queue();
            return;
        }

        event.deferEdit().queue(hook -> processAnnouncement(
                pending.guild(), recipients, pending.message(), pending.embedName(),
                pending.actorId(), hook));
    }

    private void processAnnouncement(Guild guild, List<Member> recipients, @Nullable String message,
                                     @Nullable String embedName, String actorId, InteractionHook hook) {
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

        long auditId;
        try {
            auditId = DMConsentStore.startAudit(
                    guild.getId(), actorId, "ANNOUNCEMENT", null, recipients.size());
        } catch (SQLException exception) {
            Log.error("DMsAnnouncement couldn't create an audit entry", exception);
            hook.editOriginal("Couldn't record the audit entry, so no DMs were sent.")
                    .setComponents(List.of()).queue();
            return;
        }

        hook.editOriginal("Announcement confirmed and started for **" + recipients.size()
                        + "** opted-in members. Delivery results are recorded in the audit log.")
                .setComponents(List.of()).queue();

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
                    recordAttempt(auditId, false);
                    recordCompletion(completed, delivered, failed, recipients.size(), auditId, false);
                    continue;
                }
            }
            sendDM(recipient, message, embed, guild, auditId, completed, delivered, failed, recipients.size());
        }
    }

    private void sendDM(Member member, @Nullable String message, @Nullable EmbedBuilder embed, Guild guild,
                        long auditId, AtomicInteger completed, AtomicInteger delivered, AtomicInteger failed,
                        int total) {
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
                        ignored -> {
                            recordAttempt(auditId, true);
                            recordCompletion(completed, delivered, failed, total, auditId, true);
                        },
                        error -> {
                            Log.error("DMsAnnouncement.sendDM could not deliver a private message", error);
                            recordAttempt(auditId, false);
                            recordCompletion(completed, delivered, failed, total, auditId, false);
                        }
                );
    }

    private void recordAttempt(long auditId, boolean delivered) {
        try {
            DMConsentStore.completeAttempt(auditId, delivered);
        } catch (SQLException exception) {
            Log.error("DMsAnnouncement couldn't update the audit entry", exception);
        }
    }

    private void recordCompletion(AtomicInteger completed, AtomicInteger delivered, AtomicInteger failed,
                                  int total, long auditId, boolean wasDelivered) {
        if (wasDelivered) {
            delivered.incrementAndGet();
        } else {
            failed.incrementAndGet();
        }
        if (completed.incrementAndGet() == total) {
            Log.info("DM announcement audit " + auditId + " completed: delivered="
                    + delivered.get() + ", failed=" + failed.get());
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

package commands;

import net.dv8tion.jda.api.events.interaction.command.SlashCommandInteractionEvent;
import net.dv8tion.jda.api.interactions.InteractionHook;
import net.dv8tion.jda.api.hooks.ListenerAdapter;
import net.dv8tion.jda.api.interactions.commands.OptionType;
import net.dv8tion.jda.api.interactions.commands.build.CommandData;
import net.dv8tion.jda.api.interactions.commands.build.Commands;
import net.dv8tion.jda.api.interactions.commands.build.OptionData;
import net.dv8tion.jda.api.interactions.commands.build.SubcommandData;
import net.dv8tion.jda.api.entities.User;
import utils.Log;

public class Activity extends ListenerAdapter implements Command {

    @Override
    public CommandData getCommandData() {
        return Commands.slash("activity", "Manage the bot's activity")
                .addSubcommands(
                        new SubcommandData("set", "Set the bot's activity")
                                .addOptions(
                                        new OptionData(OptionType.STRING, "type", "Activity type", true)
                                                .addChoice("Playing", "playing")
                                                .addChoice("Watching", "watching")
                                                .addChoice("Listening", "listening")
                                                .addChoice("Competing", "competing")
                                                .addChoice("Custom Status", "custom")
                                                .addChoice("Streaming", "streaming"),
                                        new OptionData(OptionType.STRING, "text", "Activity text", true)
                                                .setMaxLength(128),
                                        new OptionData(OptionType.STRING, "url", "Twitch or YouTube URL for streaming",
                                                false)),
                        new SubcommandData("reset", "Remove the bot's activity")                        );
    }

    @Override
    public void onSlashCommandInteraction(SlashCommandInteractionEvent event) {
        if (!"activity".equals(event.getName())) {
            return;
        }

        if (event.getGuild() == null) {
            event.reply("This command can only be used in a server.")
                    .setEphemeral(true)
                    .queue();
            return;
        }

        event.deferReply(true).queue(hook -> event.getJDA().retrieveApplicationInfo().queue(
                application -> {
                    User owner = application.getOwner();
                    if (owner == null && application.getTeam() != null) {
                        owner = application.getTeam().getOwner().getUser();
                    }
                    if (owner == null) {
                        hook.editOriginal("Couldn't determine the bot owner's account, so the activity was not changed.")
                                .queue();
                        return;
                    }
                    if (!event.getUser().getId().equals(owner.getId())) {
                        hook.editOriginal("Only the bot owner can change the bot's global activity.").queue();
                        return;
                    }
                    applyActivity(event, hook);
                },
                error -> {
                    Log.error("Activity.onSlashCommandInteraction couldn't retrieve application owner", error);
                    hook.editOriginal("Couldn't verify the bot owner. The activity was not changed.").queue();
                }));
    }

    private static void applyActivity(SlashCommandInteractionEvent event, InteractionHook hook) {
        if ("set".equals(event.getSubcommandName())) {
            String type = event.getOption("type").getAsString();
            String text = event.getOption("text").getAsString();
            String url = event.getOption("url") == null ? null : event.getOption("url").getAsString();
            String error = ActivityManager.get().set(
                    new ActivityManager.Spec(type, text, url),
                    event.getGuild(),
                    event.getUser().getId());

            hook.editOriginal(error == null ? "Activity updated successfully!" : error).queue();
            return;
        }

        if ("reset".equals(event.getSubcommandName())) {
            ActivityManager.get().reset();
            hook.editOriginal("Activity reset successfully!").queue();
        }
    }
}

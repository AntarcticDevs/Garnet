package commands;

import database.DMConsentStore;
import net.dv8tion.jda.api.events.guild.member.GuildMemberRemoveEvent;
import net.dv8tion.jda.api.events.interaction.command.SlashCommandInteractionEvent;
import net.dv8tion.jda.api.hooks.ListenerAdapter;
import net.dv8tion.jda.api.interactions.commands.OptionMapping;
import net.dv8tion.jda.api.interactions.commands.OptionType;
import net.dv8tion.jda.api.interactions.commands.build.CommandData;
import net.dv8tion.jda.api.interactions.commands.build.Commands;
import utils.Log;

import java.sql.SQLException;

public class DMConsent extends ListenerAdapter implements Command {

    @Override
    public CommandData getCommandData() {
        return Commands.slash("dm-consent", "Opt in or out of server DMs")
                .addOption(OptionType.BOOLEAN, "enabled", "Whether you consent to server DMs", true);
    }

    @Override
    public void onSlashCommandInteraction(SlashCommandInteractionEvent event) {
        if (!"dm-consent".equals(event.getName())) {
            return;
        }
        if (event.getGuild() == null) {
            event.reply("This command can only be used in a server.").setEphemeral(true).queue();
            return;
        }

        OptionMapping enabledOption = event.getOption("enabled");
        if (enabledOption == null) {
            event.reply("Choose whether you want to opt in or out.")
                    .setEphemeral(true).queue();
            return;
        }

        boolean enabled = enabledOption.getAsBoolean();
        try {
            DMConsentStore.setConsent(event.getGuild().getId(), event.getUser().getId(), enabled);
            event.reply(enabled
                            ? "You have opted in to server DMs. You can change this setting at any time."
                            : "You have opted out of server DMs. You can change this setting at any time.")
                    .setEphemeral(true).queue();
        } catch (SQLException exception) {
            Log.error("DMConsent couldn't save the member's preference", exception);
            event.reply("Couldn't save your DM preference. Please try again.")
                    .setEphemeral(true).queue();
        }
    }

    @Override
    public void onGuildMemberRemove(GuildMemberRemoveEvent event) {
        try {
            DMConsentStore.setConsent(event.getGuild().getId(), event.getUser().getId(), false);
        } catch (SQLException exception) {
            Log.error("DMConsent couldn't clear a departed member's preference", exception);
        }
    }
}

package config;

import org.yaml.snakeyaml.Yaml;
import org.yaml.snakeyaml.error.YAMLException;

import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

public class ConfigManager {
    private static final Path CONFIG_PATH = Path.of("config.yml");
    static final String DEFAULT_CONFIG = """
            # -----------------------------------------------------------------------------
            # Bot configuration. Edit this file, save it, then start the bot again.
            # Tip: keep values inside quotes, for example  token: 'your-token-here'
            # -----------------------------------------------------------------------------

            # Your bot's token (https://discord.com/developers/applications -> your app -> Bot).
            # GARNET_TOKEN, when set in the process environment, takes precedence over this value.
            # Never share it. On that same page, turn on "Server Members Intent" under
            # "Privileged Gateway Intents", otherwise the bot cannot start. Also turn on
            # "Message Content Intent" there so tags can answer to !name (optional).
            token: ''

            # The name shown in /help, embed footers and the console.
            bot-name: 'Garnet'

            # Where the bot keeps its data (ticket panels, embeds, ...). Leave blank to use
            # data/garnet.db. A bot that already has a garnet.db next to the jar keeps using it.
            database-path: ''

            # Turn features on or off (true = on, false = off) and restart the bot afterwards.
            # A feature missing from this list stays on. Turning one off also removes its slash commands
            # from Discord and hides it from /help.
            modules:
              information: true   # /ping, /info, /userinfo, /avatar
              activity: true      # bot-owner-only /activity (changes global presence)
              moderation: true    # /ban, /kick, /purge
              reaction-roles: true # /reaction-roles
              role-panels: true   # /rolepanel: role menus with buttons, dropdown or reactions
              tickets: true       # ticket panels, ticket channels and transcripts
              welcomer: true      # welcome messages for new members
              embeds: true        # /embed and /rules
              loa: true           # /loa: leave of absence requests with staff review
              tags: true          # /tag: custom commands such as !ip that reply with a message or embed
              counting: true      # /counting: a counting game (needs Message Content Intent)
              auto-react: true    # /autoreact: the bot adds reactions to messages automatically
              logging: true       # /logs: a log channel for tickets, members, moderation and more

            # Let members trigger tags by typing a prefix and the tag name, such as !ip (each server can
            # change the prefix with /tag prefix). This needs the "Message Content Intent": turn it on under
            # "Privileged Gateway Intents" on the Bot tab of your application. If it is off the bot still
            # starts, but only /tag use works. Set to false to never ask for it.
            tag-prefix-commands: true

            # Optional links shown as buttons in /help. Leave a link blank to hide its button.
            support-url: ''
            terms-url: ''
            privacy-url: ''
            security-url: ''

            # Optional picture shown in /help. Leave blank to use the bot's own avatar.
            help-thumbnail-url: ''

            # Colour for most default embeds (choose something that matches your server's theme!) Use HEX colour code.
            colour: ''
            """;

    private static Map<String, Object> config = Map.of();


    public static java.util.List<String> addMissingSettings() throws IOException {
        return ConfigUpgrader.run();
    }

    static Path configPath() {
        return CONFIG_PATH;
    }


    public static boolean createIfMissing() throws IOException {
        if (Files.exists(CONFIG_PATH)) {
            return false;
        }

        Files.writeString(CONFIG_PATH, DEFAULT_CONFIG);
        return true;
    }





    public static void load() throws IOException {
        Object loaded;
        try (InputStream input = Files.newInputStream(CONFIG_PATH)) {
            loaded = new Yaml().load(input);
        } catch (YAMLException exception) {
            throw new IOException("config.yml is not valid YAML: " + exception.getMessage(), exception);
        }

        if (loaded == null) {
            config = Map.of();
            return;
        }
        if (!(loaded instanceof Map<?, ?> map)) {
            throw new IOException("config.yml must contain settings written as  key: value");
        }

        Map<String, Object> values = new HashMap<>();
        for (Map.Entry<?, ?> entry : map.entrySet()) {
            values.put(String.valueOf(entry.getKey()), entry.getValue());
        }
        config = values;
    }





    public static String getString(String key) {
        Object value = find(key);
        if (value == null) {
            return null;
        }
        String text = String.valueOf(value).trim();
        return text.isEmpty() ? null : text;
    }

    public static String getBotName() {
        String botName = getString("bot-name");
        return botName == null ? "Bot" : botName;
    }

    public static String getDefaultEmbedColour() {
        String defaultEmbedColour = getString("colour");
        if (defaultEmbedColour == null) {
            return "#5865F2";
        }
        String hex = defaultEmbedColour.startsWith("#")
                ? defaultEmbedColour.substring(1)
                : defaultEmbedColour;
        if (hex.matches("(?i)[0-9a-f]{6}")) {
            return "#" + hex.toUpperCase(Locale.ROOT);
        }
        utils.Log.warn("Invalid colour setting '" + defaultEmbedColour + "'; using the default embed colour.");
        return "#5865F2";
    }


    public static boolean getBoolean(String key, boolean fallback) {
        String text = getString(key);
        if (text == null) {
            return fallback;
        }
        Boolean value = parseBoolean(text);
        return value == null ? fallback : value;
    }


    public static boolean looksLikeBoolean(String text) {
        return text != null && parseBoolean(text.trim()) != null;
    }


    public static Set<String> keysUnder(String path) {
        Set<String> keys = new LinkedHashSet<>();
        if (find(path) instanceof Map<?, ?> section) {
            for (Object key : section.keySet()) {
                keys.add(String.valueOf(key));
            }
        }
        return keys;
    }


    public static boolean isSection(String path) {
        return find(path) instanceof Map<?, ?>;
    }


    static boolean hasKey(String key) {
        return config.containsKey(key);
    }

    private static Boolean parseBoolean(String text) {
        return switch (text.toLowerCase(Locale.ROOT)) {
            case "true", "yes", "on" -> Boolean.TRUE;
            case "false", "no", "off" -> Boolean.FALSE;
            default -> null;
        };
    }


    private static Object find(String path) {
        if (config.containsKey(path)) {
            return config.get(path);
        }
        Object current = config;
        for (String part : path.split("\\.")) {
            if (!(current instanceof Map<?, ?> map)) {
                return null;
            }
            Object next = null;
            for (Map.Entry<?, ?> entry : map.entrySet()) {
                if (String.valueOf(entry.getKey()).equals(part)) {
                    next = entry.getValue();
                    break;
                }
            }
            current = next;
        }
        return current;
    }
}

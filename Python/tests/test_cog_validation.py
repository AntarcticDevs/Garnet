import unittest
from types import SimpleNamespace

from cogs.loa import format_duration, parse_duration
from cogs.tags import Tags
from config import configManager


class CogValidationTests(unittest.TestCase):
    def test_loa_duration_rejects_values_that_cannot_fit_in_sqlite(self):
        self.assertIsNone(parse_duration("99999999999999d"))

    def test_loa_duration_is_rendered_without_losing_partial_days(self):
        self.assertEqual(format_duration(26 * 60 * 60), "1 day 2 hours")

    def test_tag_text_supports_member_and_server_placeholders(self):
        guild = SimpleNamespace(name="Garnet", member_count=12)
        member = SimpleNamespace(display_name="Ender", name="ender", mention="<@123>")

        rendered = Tags._format_text(
            "{user} ({username}) {user_mention} in {server}: {member_count}",
            guild,
            member,
        )

        self.assertEqual(rendered, "Ender (ender) <@123> in Garnet: 12")

    def test_embed_colour_falls_back_for_invalid_configuration(self):
        previous = configManager._config
        try:
            configManager._config = {"colour": "red"}
            self.assertEqual(configManager.default_embed_colour(), "#5865F2")
        finally:
            configManager._config = previous


if __name__ == "__main__":
    unittest.main()

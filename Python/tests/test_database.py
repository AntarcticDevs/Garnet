import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from database import Database


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temporary_directory.name) / "garnet.db"
        self.config_path = patch(
            "database.configManager.get_string",
            return_value=str(self.database_path),
        )
        self.config_path.start()
        self.addCleanup(self.config_path.stop)
        self.addCleanup(self.temporary_directory.cleanup)

    def test_initialization_is_repeatable_and_enables_cascades(self):
        Database.initialize()
        Database.initialize()

        with Database.get_connection() as connection:
            connection.execute(
                "INSERT INTO embeds (guild_id, name) VALUES (?, ?)",
                ("guild", "welcome"),
            )
            embed_id = connection.execute("SELECT id FROM embeds").fetchone()["id"]
            connection.execute(
                """
                INSERT INTO embed_fields (embed_id, field_name, field_value, field_position)
                VALUES (?, ?, ?, ?)
                """,
                (embed_id, "Info", "Hello", 0),
            )
            connection.execute("DELETE FROM embeds WHERE id = ?", (embed_id,))
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM embed_fields").fetchone()[0],
                0,
            )

    def test_connection_context_rolls_back_and_closes(self):
        Database.initialize()

        with self.assertRaises(RuntimeError):
            with Database.get_connection() as connection:
                connection.execute(
                    "INSERT INTO log_settings (guild_id) VALUES (?)",
                    ("guild",),
                )
                raise RuntimeError("rollback")

        with Database.get_connection() as connection:
            self.assertIsNone(
                connection.execute(
                    "SELECT guild_id FROM log_settings WHERE guild_id = ?",
                    ("guild",),
                ).fetchone()
            )

        with self.assertRaises(sqlite3.ProgrammingError):
            connection.execute("SELECT 1")

    def test_initialization_adds_columns_to_existing_database(self):
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                "CREATE TABLE embeds (id INTEGER PRIMARY KEY, guild_id TEXT, name TEXT)"
            )
            connection.execute(
                "CREATE TABLE reaction_roles "
                "(guild_id TEXT, message_id TEXT, emoji TEXT, role_id TEXT)"
            )
            connection.commit()
        finally:
            connection.close()

        Database.initialize()

        with Database.get_connection() as connection:
            embed_columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(embeds)")
            }
            reaction_role_columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(reaction_roles)")
            }
        self.assertIn("thumbnail_url", embed_columns)
        self.assertIn("channel_id", reaction_role_columns)


if __name__ == "__main__":
    unittest.main()

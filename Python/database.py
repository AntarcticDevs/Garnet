from __future__ import annotations

import logging
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Generator

from config import configManager

log = logging.getLogger(__name__)


class Database:
    """SQLite connection and schema management shared by Python cogs."""

    _DEFAULT_FILE = Path("data") / "garnet.db"
    _LEGACY_FILE = Path("garnet.db")

    _SCHEMA = (
        """
        CREATE TABLE IF NOT EXISTS embeds (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            name TEXT NOT NULL,
            title TEXT,
            description TEXT,
            footer_text TEXT,
            footer_image TEXT,
            image_url TEXT,
            author_text TEXT,
            author_image TEXT,
            colour TEXT,
            thumbnail_url TEXT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS embed_fields (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            embed_id INTEGER NOT NULL,
            field_name TEXT NOT NULL,
            field_value TEXT NOT NULL,
            field_position INTEGER NOT NULL,
            is_inline INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY (embed_id) REFERENCES embeds(id) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS tickets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            channel_id TEXT,
            creator_id TEXT,
            state TEXT,
            claimer_id TEXT,
            claim_state TEXT,
            category_name TEXT,
            panel_id INTEGER
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS ticket_panels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            name TEXT NOT NULL,
            content TEXT,
            total_categories INTEGER NOT NULL DEFAULT 0,
            total_staff_roles INTEGER NOT NULL DEFAULT 0,
            total_ping_roles INTEGER NOT NULL DEFAULT 0,
            ticket_category_id TEXT,
            transcript_channel_id TEXT,
            embed_title TEXT,
            embed_colour TEXT,
            image_url TEXT,
            thumbnail_url TEXT,
            footer_text TEXT,
            button_label TEXT,
            button_emoji TEXT,
            button_style TEXT,
            channel_id TEXT,
            message_id TEXT,
            disabled INTEGER NOT NULL DEFAULT 0,
            disabled_message TEXT,
            ticket_limit INTEGER NOT NULL DEFAULT 0,
            welcome_message TEXT,
            UNIQUE (guild_id, name)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS ticket_panel_categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            panel_id INTEGER NOT NULL,
            category_name TEXT NOT NULL,
            position INTEGER NOT NULL DEFAULT 0,
            UNIQUE (panel_id, category_name),
            FOREIGN KEY (panel_id) REFERENCES ticket_panels(id) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS ticket_panel_category_options (
            panel_id INTEGER NOT NULL,
            category_name TEXT NOT NULL,
            description TEXT,
            emoji TEXT,
            PRIMARY KEY (panel_id, category_name),
            FOREIGN KEY (panel_id) REFERENCES ticket_panels(id) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS log_settings (
            guild_id TEXT PRIMARY KEY,
            channel_id TEXT,
            disabled_categories TEXT NOT NULL DEFAULT ''
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS ticket_panel_staff_roles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            panel_id INTEGER NOT NULL,
            role_id TEXT NOT NULL,
            position INTEGER NOT NULL DEFAULT 0,
            UNIQUE (panel_id, role_id),
            FOREIGN KEY (panel_id) REFERENCES ticket_panels(id) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS ticket_panel_ping_roles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            panel_id INTEGER NOT NULL,
            role_id TEXT NOT NULL,
            position INTEGER NOT NULL DEFAULT 0,
            UNIQUE (panel_id, role_id),
            FOREIGN KEY (panel_id) REFERENCES ticket_panels(id) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS ticket_panel_questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            panel_id INTEGER NOT NULL,
            category_name TEXT NOT NULL,
            position INTEGER NOT NULL,
            prompt TEXT NOT NULL,
            paragraph INTEGER NOT NULL DEFAULT 1,
            required INTEGER NOT NULL DEFAULT 1,
            placeholder TEXT,
            max_length INTEGER,
            UNIQUE (panel_id, category_name, position),
            FOREIGN KEY (panel_id) REFERENCES ticket_panels(id) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS guild_rules (
            guild_id TEXT PRIMARY KEY,
            embed_id INTEGER NOT NULL,
            FOREIGN KEY (embed_id) REFERENCES embeds(id) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS guild_rule_embeds (
            guild_id TEXT NOT NULL,
            position INTEGER NOT NULL,
            embed_id INTEGER NOT NULL,
            PRIMARY KEY (guild_id, position),
            UNIQUE (guild_id, embed_id),
            FOREIGN KEY (embed_id) REFERENCES embeds(id) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS ticket_config (
            guild_id TEXT PRIMARY KEY,
            category_id TEXT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS welcomer (
            guild_id TEXT PRIMARY KEY,
            channel_id TEXT,
            embed_id INTEGER,
            ping INTEGER NOT NULL DEFAULT 1,
            enabled INTEGER NOT NULL DEFAULT 1
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS reaction_roles (
            guild_id TEXT NOT NULL,
            message_id TEXT NOT NULL,
            emoji TEXT NOT NULL,
            role_id TEXT NOT NULL,
            channel_id TEXT,
            PRIMARY KEY (guild_id, message_id, emoji)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS reaction_role_buttons (
            guild_id TEXT NOT NULL,
            message_id TEXT NOT NULL,
            button_id TEXT NOT NULL,
            role_id TEXT NOT NULL,
            channel_id TEXT,
            PRIMARY KEY (guild_id, message_id, button_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS role_panels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            name TEXT NOT NULL,
            title TEXT,
            description TEXT,
            colour TEXT,
            image_url TEXT,
            thumbnail_url TEXT,
            footer_text TEXT,
            style TEXT NOT NULL DEFAULT 'BUTTONS',
            mode TEXT NOT NULL DEFAULT 'TOGGLE',
            max_roles INTEGER NOT NULL DEFAULT 0,
            required_role_id TEXT,
            blocked_role_id TEXT,
            disabled INTEGER NOT NULL DEFAULT 0,
            disabled_message TEXT,
            channel_id TEXT,
            message_id TEXT,
            UNIQUE (guild_id, name)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS role_panel_roles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            panel_id INTEGER NOT NULL,
            position INTEGER NOT NULL,
            role_id TEXT NOT NULL,
            label TEXT,
            emoji TEXT,
            description TEXT,
            button_style TEXT,
            UNIQUE (panel_id, role_id),
            FOREIGN KEY (panel_id) REFERENCES role_panels(id) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS loa_settings (
            guild_id TEXT PRIMARY KEY,
            channel_id TEXT,
            role_id TEXT,
            reviewer_roles TEXT,
            ping_roles TEXT,
            min_reason INTEGER NOT NULL DEFAULT 30,
            max_days INTEGER NOT NULL DEFAULT 90,
            display_name TEXT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS loa_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            reason TEXT NOT NULL,
            ign TEXT,
            rank TEXT,
            duration_ms INTEGER NOT NULL,
            status TEXT NOT NULL,
            channel_id TEXT,
            message_id TEXT,
            reviewer_id TEXT,
            deny_reason TEXT,
            created_at INTEGER NOT NULL,
            reviewed_at INTEGER,
            ends_at INTEGER,
            ended INTEGER NOT NULL DEFAULT 0
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS tags (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            name TEXT NOT NULL,
            content TEXT,
            embed_id INTEGER,
            required_role_id TEXT,
            uses INTEGER NOT NULL DEFAULT 0,
            created_by TEXT,
            created_at INTEGER NOT NULL,
            UNIQUE (guild_id, name),
            FOREIGN KEY (embed_id) REFERENCES embeds(id) ON DELETE SET NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS tag_settings (
            guild_id TEXT PRIMARY KEY,
            prefix TEXT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS autoreact_rules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            channel_id TEXT,
            emojis TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'ALL',
            keyword TEXT,
            include_bots INTEGER NOT NULL DEFAULT 0
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS counting_settings (
            guild_id TEXT PRIMARY KEY,
            channel_id TEXT NOT NULL,
            current INTEGER NOT NULL DEFAULT 0,
            high INTEGER NOT NULL DEFAULT 0,
            last_user_id TEXT,
            reset_on_mistake INTEGER NOT NULL DEFAULT 0,
            allow_double INTEGER NOT NULL DEFAULT 0
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS counting_users (
            guild_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            correct INTEGER NOT NULL DEFAULT 0,
            ruined INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (guild_id, user_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS dm_consents (
            guild_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (guild_id, user_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS dm_audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id TEXT NOT NULL,
            actor_id TEXT NOT NULL,
            action TEXT NOT NULL,
            recipient_id TEXT,
            recipient_count INTEGER NOT NULL,
            delivered_count INTEGER NOT NULL DEFAULT 0,
            failed_count INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'SENDING',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_loa_requests_user ON loa_requests (guild_id, user_id)",
        "CREATE INDEX IF NOT EXISTS idx_autoreact_guild ON autoreact_rules (guild_id)",
    )

    _MIGRATIONS = (
        ("embeds", "title TEXT"),
        ("embeds", "description TEXT"),
        ("embeds", "footer_text TEXT"),
        ("embeds", "footer_image TEXT"),
        ("embeds", "image_url TEXT"),
        ("embeds", "author_text TEXT"),
        ("embeds", "author_image TEXT"),
        ("embeds", "colour TEXT"),
        ("embeds", "thumbnail_url TEXT"),
        ("tickets", "category_name TEXT"),
        ("tickets", "panel_id INTEGER"),
        ("ticket_panels", "total_categories INTEGER NOT NULL DEFAULT 0"),
        ("ticket_panels", "total_staff_roles INTEGER NOT NULL DEFAULT 0"),
        ("ticket_panels", "total_ping_roles INTEGER NOT NULL DEFAULT 0"),
        ("ticket_panels", "ticket_category_id TEXT"),
        ("ticket_panels", "transcript_channel_id TEXT"),
        ("ticket_panels", "embed_title TEXT"),
        ("ticket_panels", "embed_colour TEXT"),
        ("ticket_panels", "image_url TEXT"),
        ("ticket_panels", "thumbnail_url TEXT"),
        ("ticket_panels", "footer_text TEXT"),
        ("ticket_panels", "button_label TEXT"),
        ("ticket_panels", "button_emoji TEXT"),
        ("ticket_panels", "button_style TEXT"),
        ("ticket_panels", "channel_id TEXT"),
        ("ticket_panels", "message_id TEXT"),
        ("ticket_panels", "disabled INTEGER NOT NULL DEFAULT 0"),
        ("ticket_panels", "disabled_message TEXT"),
        ("ticket_panels", "ticket_limit INTEGER NOT NULL DEFAULT 0"),
        ("ticket_panels", "welcome_message TEXT"),
        ("ticket_panel_questions", "paragraph INTEGER NOT NULL DEFAULT 1"),
        ("ticket_panel_questions", "required INTEGER NOT NULL DEFAULT 1"),
        ("ticket_panel_questions", "placeholder TEXT"),
        ("ticket_panel_questions", "max_length INTEGER"),
        ("reaction_roles", "channel_id TEXT"),
        ("reaction_role_buttons", "channel_id TEXT"),
        ("welcomer", "embed_id INTEGER"),
        ("welcomer", "ping INTEGER NOT NULL DEFAULT 1"),
        ("welcomer", "enabled INTEGER NOT NULL DEFAULT 1"),
    )

    @classmethod
    def database_file(cls) -> Path:
        configured = configManager.get_string("database-path")
        if configured:
            return Path(configured).expanduser()

        if cls._LEGACY_FILE.exists() and not cls._DEFAULT_FILE.exists():
            log.info(
                "Using existing database %s; move it to %s to use the data folder.",
                cls._LEGACY_FILE,
                cls._DEFAULT_FILE,
            )
            return cls._LEGACY_FILE
        return cls._DEFAULT_FILE

    @classmethod
    def data_file(cls, name: str) -> Path:
        configured = configManager.get_string("database-path")
        if configured:
            parent = Path(configured).expanduser().absolute().parent
            return parent / name
        return Path("data") / name

    @classmethod
    @contextmanager
    def get_connection(cls) -> Generator[sqlite3.Connection, None, None]:
        path = cls.database_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            with connection:
                yield connection
        finally:
            connection.close()

    @classmethod
    def initialize(cls) -> None:
        path = cls.database_file()
        log.info("Database: %s", path)
        with cls.get_connection() as connection:
            for statement in cls._SCHEMA:
                connection.execute(statement)
            for table, column_definition in cls._MIGRATIONS:
                cls._add_column_if_missing(connection, table, column_definition)
            connection.execute(
                """
                INSERT OR IGNORE INTO guild_rule_embeds (guild_id, position, embed_id)
                SELECT guild_id, 1, embed_id FROM guild_rules
                """
            )

    @classmethod
    def has_dm_consent(cls, guild_id: str, user_id: str) -> bool:
        with cls.get_connection() as connection:
            row = connection.execute(
                "SELECT 1 FROM dm_consents WHERE guild_id=? AND user_id=?",
                (guild_id, user_id),
            ).fetchone()
        return row is not None

    @classmethod
    def opted_in_dm_user_ids(cls, guild_id: str) -> set[str]:
        with cls.get_connection() as connection:
            rows = connection.execute(
                "SELECT user_id FROM dm_consents WHERE guild_id=?",
                (guild_id,),
            ).fetchall()
        return {row["user_id"] for row in rows}

    @classmethod
    def set_dm_consent(cls, guild_id: str, user_id: str, enabled: bool) -> None:
        with cls.get_connection() as connection:
            if enabled:
                connection.execute(
                    "INSERT OR IGNORE INTO dm_consents (guild_id,user_id) VALUES (?,?)",
                    (guild_id, user_id),
                )
            else:
                connection.execute(
                    "DELETE FROM dm_consents WHERE guild_id=? AND user_id=?",
                    (guild_id, user_id),
                )

    @classmethod
    def start_dm_audit(
        cls,
        guild_id: str,
        actor_id: str,
        action: str,
        recipient_count: int,
        recipient_id: str | None = None,
    ) -> int:
        with cls.get_connection() as connection:
            cursor = connection.execute(
                """
                INSERT INTO dm_audit_log
                    (guild_id,actor_id,action,recipient_id,recipient_count)
                VALUES (?,?,?,?,?)
                """,
                (guild_id, actor_id, action, recipient_id, recipient_count),
            )
            return cursor.lastrowid

    @classmethod
    def complete_dm_audit_attempt(cls, audit_id: int, delivered: bool) -> None:
        delivered_increment = int(delivered)
        failed_increment = int(not delivered)
        with cls.get_connection() as connection:
            connection.execute(
                """
                UPDATE dm_audit_log
                SET delivered_count=delivered_count+?,
                    failed_count=failed_count+?,
                    status=CASE
                        WHEN delivered_count+failed_count+1 >= recipient_count THEN 'COMPLETED'
                        ELSE status
                    END
                WHERE id=?
                """,
                (delivered_increment, failed_increment, audit_id),
            )

    @staticmethod
    def _add_column_if_missing(
        connection: sqlite3.Connection,
        table: str,
        column_definition: str,
    ) -> None:
        column_name = column_definition.split(maxsplit=1)[0]
        columns = {
            row["name"]
            for row in connection.execute(f"PRAGMA table_info({table})")
        }
        if column_name not in columns:
            connection.execute(f"ALTER TABLE {table} ADD COLUMN {column_definition}")

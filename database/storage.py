# Created by @shuklaji

import json
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS banks (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT, bank_id INTEGER NOT NULL REFERENCES banks ON DELETE CASCADE,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS entries_bank ON entries(bank_id);
CREATE TABLE IF NOT EXISTS sudo_users (user_id INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS question_format (
    id INTEGER PRIMARY KEY CHECK (id=1), templates TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS active_context (
    id INTEGER PRIMARY KEY CHECK (id=1), category TEXT NOT NULL, event_version TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS groups (id INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS group_details (
    id INTEGER PRIMARY KEY REFERENCES groups ON DELETE CASCADE,
    title TEXT NOT NULL, username TEXT NOT NULL, accessible INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS selected_group (
    id INTEGER PRIMARY KEY CHECK(id=1), group_id INTEGER NOT NULL REFERENCES groups
);
CREATE TABLE IF NOT EXISTS hosts (
    group_id INTEGER NOT NULL REFERENCES groups, user_id INTEGER NOT NULL,
    PRIMARY KEY (group_id, user_id)
);
CREATE TABLE IF NOT EXISTS monitoring_mode (
    id INTEGER PRIMARY KEY CHECK(id=1), group_id INTEGER REFERENCES groups ON DELETE CASCADE,
    mode TEXT NOT NULL CHECK(mode IN ('off','reply','test'))
);
CREATE TABLE IF NOT EXISTS reply_settings (
    id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL, stopped INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS reply_authorizations (
    group_id INTEGER PRIMARY KEY REFERENCES groups ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS csv_imports (
    bank_id INTEGER PRIMARY KEY REFERENCES banks ON DELETE CASCADE,
    digest TEXT UNIQUE NOT NULL, imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS knowledge_banks (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, digest TEXT UNIQUE,
    imported_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS host_names (
    user_id INTEGER PRIMARY KEY, label TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS knowledge (
    id TEXT PRIMARY KEY, payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    chat_id INTEGER NOT NULL, message_id INTEGER NOT NULL, revision INTEGER NOT NULL,
    reserved INTEGER NOT NULL DEFAULT 0, observed_at INTEGER NOT NULL,
    PRIMARY KEY (chat_id, message_id)
);
CREATE INDEX IF NOT EXISTS messages_age ON messages(observed_at);
"""


class Storage:
    def __init__(self, path: Path):
        self.path = path
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)
            knowledge_columns = {row[1] for row in db.execute("PRAGMA table_info(knowledge)")}
            if "bank_id" not in knowledge_columns:
                db.execute("ALTER TABLE knowledge ADD COLUMN bank_id INTEGER REFERENCES knowledge_banks ON DELETE CASCADE")
            if db.execute("SELECT 1 FROM knowledge WHERE bank_id IS NULL LIMIT 1").fetchone():
                bank = db.execute("INSERT INTO knowledge_banks(name, imported_at) VALUES ('Legacy knowledge', NULL)").lastrowid
                db.execute("UPDATE knowledge SET bank_id=? WHERE bank_id IS NULL", (bank,))
            db.execute("CREATE INDEX IF NOT EXISTS knowledge_bank ON knowledge(bank_id)")
            columns = {row[1] for row in db.execute("PRAGMA table_info(messages)")}
            if "fingerprint" not in columns:
                db.execute("ALTER TABLE messages ADD COLUMN fingerprint TEXT NOT NULL DEFAULT ''")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path)
        try:
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def insert(db, name, entries):
        bank = db.execute("INSERT INTO banks(name) VALUES (?)", (name,)).lastrowid
        db.executemany("INSERT INTO entries(bank_id,payload) VALUES (?,?)",
                       ((bank, json.dumps(asdict(entry), ensure_ascii=False)) for entry in entries))
        return bank

    def sudo_users(self):
        with self.connect() as db:
            return {user_id for user_id, in db.execute("SELECT user_id FROM sudo_users")}

    def set_sudo(self, user_id, enabled):
        with self.connect() as db:
            statement = ("INSERT OR IGNORE INTO sudo_users VALUES (?)" if enabled
                         else "DELETE FROM sudo_users WHERE user_id=?")
            return db.execute(statement, (user_id,)).rowcount == 1

    def get_question_format(self):
        with self.connect() as db:
            row = db.execute("SELECT templates FROM question_format WHERE id=1").fetchone()
        return row[0] if row else None

    def save_question_format(self, templates):
        with self.connect() as db:
            db.execute("""
                INSERT INTO question_format VALUES (1,?)
                ON CONFLICT(id) DO UPDATE SET templates=excluded.templates
                """, (templates,))

    def get_context(self):
        with self.connect() as db:
            return db.execute("SELECT category,event_version FROM active_context WHERE id=1").fetchone()

    def set_context(self, context):
        with self.connect() as db:
            if context is None:
                db.execute("DELETE FROM active_context WHERE id=1")
            else:
                db.execute("""
                    INSERT INTO active_context VALUES (1,?,?)
                    ON CONFLICT(id) DO UPDATE SET category=excluded.category,
                        event_version=excluded.event_version
                    """, context)

    def selected_group(self):
        with self.connect() as db:
            row = db.execute("SELECT group_id FROM selected_group WHERE id=1").fetchone()
        return row[0] if row else None

    def group_label(self):
        with self.connect() as db:
            row = db.execute("SELECT d.id,d.title,d.username,d.accessible FROM selected_group s "
                             "JOIN group_details d ON d.id=s.group_id WHERE s.id=1").fetchone()
        if row is None:
            return "None"
        identifier, title, username, accessible = row
        return f"{title} ({identifier}) @{username or 'none'}; access verified at selection: {bool(accessible)}"

    def select_group(self, identifier, title, username, *, reset_monitoring=False):
        with self.connect() as db:
            db.execute("INSERT OR IGNORE INTO groups VALUES (?)", (identifier,))
            db.execute("INSERT OR REPLACE INTO group_details VALUES (?,?,?,1)",
                       (identifier, title, username or ""))
            db.execute("INSERT OR REPLACE INTO selected_group VALUES (1,?)", (identifier,))
            if reset_monitoring:
                db.execute("INSERT OR REPLACE INTO monitoring_mode VALUES (1,?,'off')", (identifier,))
                db.execute("INSERT OR REPLACE INTO reply_settings VALUES (1,0,1)")

    def monitoring_target(self):
        with self.connect() as db:
            selected = db.execute("SELECT group_id FROM selected_group WHERE id=1").fetchone()
            if selected:
                group = selected[0]
            else:
                candidates = db.execute("SELECT id FROM groups LIMIT 2").fetchall()
                group = candidates[0][0] if len(candidates) == 1 else None
            row = db.execute("SELECT group_id,mode FROM monitoring_mode WHERE id=1").fetchone()
            title = db.execute("SELECT title FROM group_details WHERE id=?", (group,)).fetchone()
        return group, title[0] if title else "", row[1] if row and row[0] == group else "off"

    def save_monitoring_mode(self, group, mode):
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO monitoring_mode VALUES (1,?,?)", (group, mode))
            # Keep older service versions from resuming stale multi-group settings.
            db.execute("INSERT OR REPLACE INTO reply_settings VALUES (1,0,1)")

    def hosts(self):
        with self.connect() as db:
            groups = {group: set() for group, in db.execute("SELECT id FROM groups")}
            for group, user in db.execute("SELECT group_id,user_id FROM hosts"):
                groups[group].add(user)
        return groups

    def reply_settings(self):
        with self.connect() as db:
            state = db.execute("SELECT enabled,stopped FROM reply_settings WHERE id=1").fetchone()
            groups = {row[0] for row in db.execute("SELECT group_id FROM reply_authorizations")}
        return (*(state or (False, False)), groups)

    def save_reply_settings(self, enabled, stopped):
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO reply_settings VALUES (1,?,?)", (enabled, stopped))

    def authorize_group(self, group, enabled):
        with self.connect() as db:
            if enabled:
                db.execute("INSERT OR IGNORE INTO reply_authorizations VALUES (?)", (group,))
            else:
                db.execute("DELETE FROM reply_authorizations WHERE group_id=?", (group,))

    def remove_group(self, group):
        with self.connect() as db:
            db.execute("DELETE FROM selected_group WHERE group_id=?", (group,))
            db.execute("DELETE FROM hosts WHERE group_id=?", (group,))
            return bool(db.execute("DELETE FROM groups WHERE id=?", (group,)).rowcount)

    def groups(self):
        with self.connect() as db:
            return db.execute("""SELECT g.id, d.title, d.username, count(h.user_id)
                FROM groups g LEFT JOIN group_details d ON d.id=g.id
                LEFT JOIN hosts h ON h.group_id=g.id GROUP BY g.id ORDER BY g.id""").fetchall()

    def cleanup_messages(self, cutoff):
        with self.connect() as db:
            db.execute("DELETE FROM messages WHERE observed_at < ?", (cutoff,))

    def record(self, chat, message, revision, now, fingerprint=""):
        with self.connect() as db:
            return db.execute("""
                INSERT INTO messages(chat_id,message_id,revision,observed_at,fingerprint) VALUES (?,?,?,?,?)
                ON CONFLICT(chat_id,message_id) DO UPDATE SET revision=excluded.revision,
                    observed_at=excluded.observed_at, fingerprint=excluded.fingerprint
                WHERE messages.reserved=0 AND (
                    messages.revision < excluded.revision OR
                    (messages.revision=excluded.revision AND messages.fingerprint != excluded.fingerprint)
                )
                """, (chat, message, revision, now, fingerprint)).rowcount == 1

    def reserve(self, chat, message, revision, fingerprint=""):
        with self.connect() as db:
            return db.execute("""
                UPDATE messages SET reserved=1
                WHERE chat_id=? AND message_id=? AND revision=? AND fingerprint=? AND reserved=0
                """, (chat, message, revision, fingerprint)).rowcount == 1

    def release(self, chat, message, revision, fingerprint=""):
        with self.connect() as db:
            db.execute("""
                UPDATE messages SET reserved=0 WHERE chat_id=? AND message_id=? AND revision=? AND fingerprint=?
                """, (chat, message, revision, fingerprint))

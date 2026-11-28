import sqlite3
from pathlib import Path
from datetime import datetime


class Database:
    def __init__(self):
        self.db_path = Path(__file__).resolve().parent / "personal_os.db"
        self.create_tables()

    def connect(self):
        return sqlite3.connect(self.db_path)

    def create_tables(self):
        with self.connect() as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS activity_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    command TEXT NOT NULL,
                    action TEXT NOT NULL,
                    target TEXT,
                    status TEXT NOT NULL,
                    message TEXT
                )
            """)

    def register_activity(self, command, action, target, status, message=""):
        timestamp = datetime.now().isoformat(timespec="seconds")
        with self.connect() as connection:
            connection.execute("""
                INSERT INTO activity_log
                (timestamp, command, action, target, status, message)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (timestamp, command, action, target, status, message))

    def get_history(self, limit=20):
        with self.connect() as connection:
            cursor = connection.execute("""
                SELECT id, timestamp, command, action, target, status, message
                FROM activity_log
                ORDER BY id DESC
                LIMIT ?
            """, (limit,))
            return cursor.fetchall()
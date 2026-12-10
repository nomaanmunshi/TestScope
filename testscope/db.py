import sqlite3
from pathlib import Path


def connect(path):
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(Path(__file__).with_name("schema.sql").read_text())
    return connection


def rows(connection, query, parameters=()):
    return [dict(row) for row in connection.execute(query, parameters)]

import sqlite3

from models import User


def fetch_users():
    conn = sqlite3.connect("app.db")
    rows = conn.execute(
        "SELECT id, name FROM users ORDER BY name"
    ).fetchall()
    return [User(*row) for row in rows]

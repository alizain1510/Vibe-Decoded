"""Safe versions: sanitized or parameterized."""
import sqlite3
import subprocess

from flask import Flask, request

app = Flask(__name__)


@app.route("/search")
def search():
    term = request.args.get("q", "")
    return sqlite3.connect("app.db").execute("SELECT * FROM books WHERE title LIKE ?", (f"%{term}%",)).fetchall()


@app.route("/item")
def item():
    item_id = int(request.args["id"])
    return sqlite3.connect("app.db").execute("SELECT * FROM items WHERE id = " + str(item_id)).fetchall()


@app.route("/ping")
def ping():
    host = request.form["host"]
    subprocess.run(["ping", "-c", "1", host], check=True)
    return "ok"

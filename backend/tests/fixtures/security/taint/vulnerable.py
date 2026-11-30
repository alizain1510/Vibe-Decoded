"""Intentional taint flows: request data reaching dangerous calls in one function."""
import sqlite3
import subprocess

from flask import Flask, request

app = Flask(__name__)


@app.route("/search")
def search():
    term = request.args.get("q", "")
    sql = "SELECT * FROM books WHERE title LIKE '%" + term + "%'"
    return sqlite3.connect("app.db").execute(sql).fetchall()


@app.route("/ping")
def ping():
    host = request.form["host"]
    subprocess.run("ping -c 1 " + host, shell=True)
    return "ok"

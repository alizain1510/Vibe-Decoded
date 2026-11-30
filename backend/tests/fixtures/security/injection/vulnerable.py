"""Intentional injection examples for the security tests."""
import os
import sqlite3
import subprocess


def find_user(conn, name):
    return conn.execute(f"SELECT * FROM users WHERE name = '{name}'")


def find_order(conn, order_id):
    query = "SELECT * FROM orders WHERE id = " + order_id
    cur = conn.cursor()
    cur.execute(query)
    return cur.fetchall()


def archive(folder):
    subprocess.run(f"tar czf backup.tgz {folder}", shell=True)
    os.system("rm -rf " + folder)


def calculate(expression):
    return eval(expression)

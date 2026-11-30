"""Staff tools for the library manager.

INTENTIONAL SECURITY EXAMPLES. Each function below contains one deliberate weakness, marked with an
"Intentional" comment, so the Security tab has real findings to show. Do not copy these patterns.
"""
import hashlib
import pickle
import sqlite3
import ssl
import subprocess
import tarfile
import urllib.request


# Intentional (injection, taint-lite): a name typed by staff is pasted into SQL.
def find_member(db_path):
    name = input("Member name: ")
    conn = sqlite3.connect(db_path)
    return conn.execute(f"SELECT * FROM members WHERE name = '{name}'").fetchall()


# Intentional (injection): the folder name goes through a shell.
def backup(folder):
    subprocess.run(f"tar czf backup.tgz {folder}", shell=True)


# Intentional (path handling): restores a backup without checking where its files land.
def restore(archive, dest):
    with tarfile.open(archive) as tar:
        tar.extractall(dest)


# Intentional (unsafe deserialization): loads a pickled catalog snapshot.
def load_snapshot(path):
    with open(path, "rb") as fh:
        return pickle.load(fh)


# Intentional (weak cryptography): staff passwords hashed with MD5.
def hash_staff_password(password):
    return hashlib.md5(password.encode()).hexdigest()


# Intentional (authentication): the stored staff password is compared as plain text.
def check_staff(staff, password):
    return staff.password == password


# Intentional (insecure configuration): certificate checks are off for the catalog feed.
def fetch_feed(url):
    context = ssl._create_unverified_context()
    with urllib.request.urlopen(url, context=context) as response:
        return response.read()


# Intentional (error handling): a failed import is silently ignored.
def import_members(path):
    try:
        with open(path) as fh:
            return fh.read().splitlines()
    except Exception:
        pass

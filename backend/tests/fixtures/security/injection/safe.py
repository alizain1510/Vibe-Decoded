"""Safe versions: nothing here should be reported."""
import ast
import subprocess


def find_user(conn, name):
    return conn.execute("SELECT * FROM users WHERE name = ?", (name,))


def archive(folder):
    subprocess.run(["tar", "czf", "backup.tgz", folder], check=True)


def calculate(expression):
    return ast.literal_eval(expression)


def log_line(executor, job):
    message = "Running " + job
    executor.execute(message)

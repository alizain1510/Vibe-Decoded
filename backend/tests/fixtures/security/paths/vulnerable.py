"""Intentional path handling examples."""
import tarfile

from flask import Flask, request, send_file

app = Flask(__name__)


@app.route("/download")
def download():
    name = request.args["file"]
    return send_file("uploads/" + name)


@app.route("/files/<path:name>")
def read(name):
    with open(f"data/{name}") as fh:
        return fh.read()


def unpack(path, dest):
    with tarfile.open(path) as tar:
        tar.extractall(dest)

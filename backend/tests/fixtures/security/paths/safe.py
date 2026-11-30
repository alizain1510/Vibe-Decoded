"""Safe versions."""
import tarfile
from pathlib import Path

from flask import Flask, abort, request, send_from_directory
from werkzeug.utils import secure_filename

app = Flask(__name__)
UPLOADS = Path("uploads").resolve()


@app.route("/download")
def download():
    name = secure_filename(request.args["file"])
    return send_from_directory(UPLOADS, name)


@app.route("/files/<path:name>")
def read(name):
    target = (UPLOADS / name).resolve()
    if not target.is_relative_to(UPLOADS):
        abort(404)
    with open(target) as fh:
        return fh.read()


def unpack(path, dest):
    with tarfile.open(path) as tar:
        tar.extractall(dest, filter="data")

"""Intentional error handling problems."""
import logging
import traceback

from flask import Flask, jsonify

app = Flask(__name__)
logger = logging.getLogger(__name__)


@app.route("/pay")
def pay():
    try:
        return charge()
    except Exception as exc:
        return jsonify(error=str(exc), trace=traceback.format_exc()), 500


def load_cache(path):
    try:
        return open(path).read()
    except OSError:
        pass


def login(username, password):
    logger.info("Login %s with %s", username, password)


def charge():
    return {"ok": True}

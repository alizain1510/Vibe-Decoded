"""Safe versions."""
import logging

from flask import Flask, jsonify

app = Flask(__name__)
logger = logging.getLogger(__name__)


@app.route("/pay")
def pay():
    try:
        return charge()
    except Exception:
        logger.exception("Payment failed")
        return jsonify(error="Payment failed. Try again."), 500


def load_cache(path):
    try:
        return open(path).read()
    except OSError:
        logger.warning("No cache at %s", path)
        return ""


def login(username, password):
    logger.info("Login attempt for %s", username)


def charge():
    return {"ok": True}

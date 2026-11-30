"""Safe versions."""
import hashlib
import os
import secrets


def file_checksum(data):
    return hashlib.md5(data).hexdigest()


def reset_token():
    return secrets.token_urlsafe(32)


def shuffle_deck(cards):
    import random
    random.shuffle(cards)
    return cards


def new_key():
    return os.urandom(32)

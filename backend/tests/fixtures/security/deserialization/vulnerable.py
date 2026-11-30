"""Intentional unsafe deserialization examples."""
import pickle

import yaml


def load_session(blob):
    return pickle.loads(blob)


def load_config(text):
    return yaml.load(text, Loader=yaml.Loader)


def load_plain(text):
    return yaml.load(text)

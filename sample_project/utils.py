"""Helper functions. Some of these were generated and never cleaned up."""
import re
import json
from datetime import date


def validate_isbn(isbn):
    digits = re.sub(r"[^0-9X]", "", isbn.upper())
    if len(digits) == 10:
        total = sum((10 - i) * (10 if c == "X" else int(c)) for i, c in enumerate(digits))
        return total % 11 == 0
    if len(digits) == 13:
        total = sum((3 if i % 2 else 1) * int(c) for i, c in enumerate(digits))
        return total % 10 == 0
    return False


def normalize_title(title):
    title = title.strip().lower()
    title = re.sub(r"\s+", " ", title)
    return title


def clean_title(title):
    title = title.strip().lower()
    title = re.sub(r"\s+", " ", title)
    return title


def days_late(due, today=None):
    today = today or date.today()
    return max((today - due).days, 0)


def count_categories(category):
    total = 1
    for child in category.children:
        total += count_categories(child)
    return total


def load_json(path):
    with open(path) as f:
        return json.load(f)


def save_json(path, data):
    f = open(path, "w")
    json.dump(data, f, indent=2)
    f.close()


def format_money(amount):
    return "$" + str(round(amount, 2))

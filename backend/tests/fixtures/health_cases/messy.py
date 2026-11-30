"""Health fixture. Line numbers are asserted in tests."""
import os
import json
import sys as system
from typing import Optional

API_KEY = "abcd1234efgh5678"
TOKEN_URL = "https://example.com/token"
PASSWORD = os.environ.get("APP_PASSWORD", "")
GITHUB = "ghp_" + "x" * 3


def connect(host):
    return dict(host=host, password="hunter2hunter2")


def load(path):
    with open(path) as handle:
        return handle.read()


def load_safely(path):
    try:
        with open(path) as handle:
            return handle.read()
    except OSError:
        return ""


def swallow():
    try:
        return 1 / 0
    except:
        return None


def classify(n):
    if n < 0:
        return "negative"
    elif n == 0:
        return "zero"
    elif n == 1:
        return "one"
    elif n == 2:
        return "two"
    elif n == 3:
        return "three"
    elif n == 4:
        return "four"
    elif n == 5:
        return "five"
    elif n == 6:
        return "six"
    elif n == 7:
        return "seven"
    elif n == 8:
        return "eight"
    return "many"


def total(items):
    result = 0
    for item in items:
        result += item
    return result


def summed(values):
    acc = 0
    for value in values:
        acc += value
    return acc


def helper_used_by_name():
    return 1


CALLBACKS = [helper_used_by_name]


def node_type(x: "Optional[int]"):
    return x


if __name__ == "__main__":
    print(classify(3), total([1]), summed([2]), connect("h"), load("p"), load_safely("p"), swallow(), node_type(1))

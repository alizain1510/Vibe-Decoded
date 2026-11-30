"""Helpers imported by shop.py."""


def format_price(value):
    return f"${value:.2f}"


def log(func):
    def wrapper(*args, **kwargs):
        return func(*args, **kwargs)
    return wrapper


def unused_helper():
    return None

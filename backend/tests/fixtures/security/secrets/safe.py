"""Safe patterns: nothing here should be reported."""
import os

API_KEY = os.environ["API_KEY"]
password_field = "password"
token_url = "https://auth.example.com/token"
PROMPT = "Enter your password: "


def login(password):
    return password

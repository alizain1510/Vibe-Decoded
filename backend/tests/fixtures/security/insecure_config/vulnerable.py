"""Intentional insecure configuration examples."""
import requests
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from flask import Flask

app = Flask(__name__)
app.config["SECRET_KEY"] = "dev-secret-123"

api = FastAPI()
api.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True)


def fetch(url):
    return requests.get(url, verify=False)


if __name__ == "__main__":
    app.run(host="0.0.0.0", debug=True)

"""Entry point fixture. Line numbers are asserted in tests."""
import argparse

import click
from fastapi import FastAPI
from flask import Flask

api = FastAPI()
web = Flask(__name__)


@api.get("/items/{item_id}")
def read_item(item_id: int):
    return {"id": item_id}


@web.route("/login", methods=["POST"])
def login():
    return "ok"


@click.group()
def cli():
    pass


@cli.command()
def sync():
    click.echo("syncing")


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="demo")
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args(argv)


def main():
    args = parse_args()
    return args


if __name__ == "__main__":
    main()

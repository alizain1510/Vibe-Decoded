import os

DEBUG = os.getenv("APP_DEBUG") == "1"
DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///app.db")
PAGE_SIZE = 20

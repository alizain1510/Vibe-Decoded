"""Intentional authentication weaknesses."""
import jwt
from fastapi import FastAPI

api = FastAPI()
USERS = {}


def register(user, password):
    user.password = password
    USERS[user.name] = user


def login(user, password):
    return user.password == password


def read_token(token):
    return jwt.decode(token, "secret", algorithms=["HS256", "none"])


@api.delete("/users/{user_id}")
def delete_user(user_id: int):
    USERS.pop(user_id, None)
    return {"deleted": user_id}

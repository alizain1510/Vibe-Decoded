"""Safe versions."""
import os

import jwt
from fastapi import Depends, FastAPI
from werkzeug.security import check_password_hash, generate_password_hash

api = FastAPI()


def register(user, password):
    user.password_hash = generate_password_hash(password)


def login(user, password):
    return check_password_hash(user.password_hash, password)


def read_token(token):
    return jwt.decode(token, os.environ["JWT_KEY"], algorithms=["HS256"])


def require_admin():
    ...


@api.delete("/users/{user_id}")
def delete_user(user_id: int, admin=Depends(require_admin)):
    return {"deleted": user_id}


def change_password(new_password, confirm_password):
    return new_password == confirm_password

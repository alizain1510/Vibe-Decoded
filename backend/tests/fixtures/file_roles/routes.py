from fastapi import APIRouter

from db import fetch_users
from models import User

router = APIRouter()


@router.get("/users")
def list_users() -> list[User]:
    return fetch_users()

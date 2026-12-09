from fastapi import APIRouter

auth_router = r = APIRouter()


@r.post("/token")
def login():
    return {}

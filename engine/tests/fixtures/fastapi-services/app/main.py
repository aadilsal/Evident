from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI

from .service import UserService, service
from .settings import settings

users = service
router = APIRouter()
app = FastAPI()


@router.get("/users")
def list_users(session):
    return users.list(session)


@router.patch("/users")
def rename(session, svc: Annotated[UserService, Depends()]):
    return svc.rename(session)


app.include_router(router, prefix=settings.PREFIX)

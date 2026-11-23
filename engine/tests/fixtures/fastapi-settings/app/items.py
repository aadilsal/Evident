from fastapi import APIRouter
from sqlmodel import Session

from .models import Item, ItemCreate

router = APIRouter(prefix="/items")


@router.get("/{item_id}")
def read_item(item_id: int, session: Session):
    return session.get(Item, item_id)


@router.post("/")
def create_item(body: ItemCreate, session: Session):
    item = Item(title=body.title)
    session.add(item)
    return item

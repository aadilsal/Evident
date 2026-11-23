from sqlmodel import Field, SQLModel


class ItemBase(SQLModel):
    title: str


class ItemCreate(ItemBase):
    pass


class Item(ItemBase, table=True):
    id: int = Field(primary_key=True)

from sqlalchemy import Column, Integer
from sqlalchemy.orm import DeclarativeBase, Session


class Base(DeclarativeBase):
    pass


class Payment(Base):
    __tablename__ = "payments"
    id = Column(Integer, primary_key=True)


session = Session()

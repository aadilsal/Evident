from sqlalchemy import select

from .models import User


class BaseRepo:
    def all(self, session):
        return session.scalars(select(User)).all()


class UserRepo(BaseRepo):
    def rename(self, session, user_id, name):
        user = session.get(User, user_id)
        user.name = name
        session.add(user)

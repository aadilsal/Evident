from .repo import UserRepo


class UserService:
    def __init__(self, repo: UserRepo):
        self.repo = repo
        self.own = UserRepo()

    def list(self, session):
        return self.repo.all(session)

    def rename(self, session):
        return self.own.rename(session, 1, "x")


service = UserService(UserRepo())

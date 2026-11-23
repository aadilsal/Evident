import os


class Settings:
    def __init__(self):
        self.PREFIX = os.getenv("PREFIX", "/api")


settings = Settings()

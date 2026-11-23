from functools import lru_cache

from pydantic_settings import BaseSettings


class BaseAppSettings(BaseSettings):
    api_prefix: str = "/api"


class AppSettings(BaseAppSettings):
    debug: bool = False


@lru_cache
def get_settings() -> AppSettings:
    return AppSettings()


class Settings(BaseSettings):
    API_V1_STR: str = "/v1"


settings = Settings()

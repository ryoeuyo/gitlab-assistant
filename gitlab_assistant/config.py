import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Config:
    gitlab_url: str
    user_id: int
    gitlab_token: str = field(repr=False)
    llm_url: str
    model: str
    llm_key: str = field(repr=False)
    chat_id: str
    telegram_token: str = field(repr=False)
    database: Path


def load(path: Path) -> Config:
    with path.open("rb") as stream:
        data = tomllib.load(stream)

    def setting(section, key):
        value = data.get(section, {}).get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Проверьте настройку {section}.{key}")
        return value.strip()

    def secret(section, key):
        name = setting(section, key)
        value = os.getenv(name)
        if not value or not value.strip():
            raise ValueError(f"Задайте переменную окружения для {section}.{key}")
        return value.strip()

    def url(section, key):
        value = setting(section, key).rstrip("/")
        parts = urlsplit(value)
        if (parts.scheme not in {"http", "https"} or not parts.hostname
                or parts.username is not None or parts.query or parts.fragment):
            raise ValueError(f"Проверьте адрес {section}.{key}")
        return value

    user_id = data.get("gitlab", {}).get("user_id")
    if type(user_id) is not int or user_id < 1:
        raise ValueError("gitlab.user_id должен быть положительным целым числом")
    return Config(
        url("gitlab", "url"), user_id, secret("gitlab", "token_env"),
        url("llm", "base_url"), setting("llm", "model"), secret("llm", "api_key_env"),
        setting("telegram", "chat_id"), secret("telegram", "token_env"),
        path.parent / setting("storage", "path"),
    )

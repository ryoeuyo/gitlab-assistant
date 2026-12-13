import json
import os
import shlex
import sys
import tempfile
from pathlib import Path

from prompt_toolkit import prompt
from prompt_toolkit.history import DummyHistory
from prompt_toolkit.validation import Validator

from gitlab_assistant.config import load


def ask(label, *, default="", password=False, validator=None, error="Введите значение."):
    return prompt(
        f"{label}: ",
        default=default,
        is_password=password,
        history=DummyHistory(),
        validator=Validator.from_callable(
            validator or str.strip, error_message=error, move_cursor_to_end=True,
        ),
        validate_while_typing=False,
    ).strip()


def valid_user_id(value):
    value = value.strip()
    return (
        value.isascii() and value.isdecimal() and len(value) <= 19
        and 0 < int(value) < 2**63
    )


def quote(value):
    return json.dumps(value, ensure_ascii=False).replace("\x7f", r"\u007f")


def save(config_path, env_path, config, secrets):
    env = "".join(f"export {name}={shlex.quote(value)}\n" for name, value in secrets.items())
    with tempfile.TemporaryDirectory(dir=config_path.parent) as directory:
        staged_config = Path(directory) / config_path.name
        staged_env = Path(directory) / env_path.name
        staged_config.write_text(config, encoding="utf-8")
        os.environ.update(secrets)
        load(staged_config)
        descriptor = os.open(staged_env, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(env)

        os.link(staged_config, config_path)
        try:
            os.link(staged_env, env_path)
        except (OSError, KeyboardInterrupt):
            config_path.unlink()
            raise


def main():
    root = Path(__file__).resolve().parent
    config_path = root / "config.toml"
    env_path = root / ".env"
    for path in (config_path, env_path):
        if path.exists() or path.is_symlink():
            sys.exit(f"Файл {path.name} уже существует. Переместите его перед повторной настройкой.")

    if not sys.stdin.isatty() or not sys.stdout.isatty():
        sys.exit("Запустите установщик из интерактивного терминала.")

    print("Настройка GitLab Assistant. Ctrl+C для отмены.")
    try:
        gitlab_url = ask("Адрес GitLab")
        user_id = int(ask(
            "Числовой ID пользователя GitLab",
            validator=valid_user_id,
            error="Введите положительный ID пользователя.",
        ))
        llm_url = ask("Базовый URL API модели", default="https://api.openai.com/v1")
        model = ask("Имя модели")
        chat_id = ask("ID чата Telegram")
        storage = ask("Путь к SQLite", default="state.sqlite3")
        secrets = {
            name: ask(name, password=True)
            for name in ("GITLAB_TOKEN", "LLM_API_KEY", "TELEGRAM_BOT_TOKEN")
        }
        config = f"""[gitlab]
url = {quote(gitlab_url)}
user_id = {user_id}
token_env = "GITLAB_TOKEN"

[llm]
base_url = {quote(llm_url)}
model = {quote(model)}
api_key_env = "LLM_API_KEY"

[telegram]
chat_id = {quote(chat_id)}
token_env = "TELEGRAM_BOT_TOKEN"

[storage]
path = {quote(storage)}
"""
        save(config_path, env_path, config, secrets)
    except (EOFError, KeyboardInterrupt):
        sys.exit("\nНастройка отменена.")
    except (OSError, ValueError) as error:
        sys.exit(f"Ошибка настройки: {error}")

    print("Созданы config.toml и .env. Запустите из каталога проекта:")
    print("( . ./.env && python3 -m gitlab_assistant --config config.toml )")


if __name__ == "__main__":
    main()

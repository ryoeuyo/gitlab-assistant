#!/bin/sh
set -eu
cd "$(dirname "$0")"

exec python3 -B - <<'PY'
import json
import os
import shlex
import sys
import tempfile
import termios
from pathlib import Path

if sys.version_info < (3, 11):
    sys.exit("Требуется Python 3.11 или новее.")

from gitlab_assistant.config import load

config_path = Path("config.toml")
env_path = Path(".env")
for path in (config_path, env_path):
    if path.exists() or path.is_symlink():
        sys.exit(f"Файл {path} уже существует. Переместите его перед повторной настройкой.")

try:
    terminal = open("/dev/tty", "r")
except OSError:
    sys.exit("Запустите install.sh из интерактивного терминала.")


def ask(label, default=None):
    while True:
        prompt = label if default is None else f"{label} [{default}]"
        print(f"{prompt}: ", end="", file=sys.stderr, flush=True)
        line = terminal.readline()
        if not line:
            raise EOFError
        value = line.strip() or default
        if value:
            return value


def secret(name):
    fd = terminal.fileno()
    original = termios.tcgetattr(fd)
    hidden = original.copy()
    hidden[3] &= ~termios.ECHO
    termios.tcsetattr(fd, termios.TCSADRAIN, hidden)
    try:
        return ask(name)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, original)
        print(file=sys.stderr)


try:
    with terminal:
        gitlab_url = ask("Адрес GitLab")
        while True:
            user_id = ask("Числовой ID пользователя GitLab")
            if user_id.isascii() and user_id.isdecimal() and len(user_id) <= 19:
                user_id = int(user_id)
                if 0 < user_id < 2**63:
                    break
            print("Введите положительный ID пользователя.", file=sys.stderr)
        llm_url = ask("Базовый URL API модели", "https://api.openai.com/v1")
        model = ask("Имя модели")
        chat_id = ask("ID чата Telegram")
        storage = ask("Путь к SQLite", "state.sqlite3")
        secrets = {
            name: secret(name)
            for name in ("GITLAB_TOKEN", "LLM_API_KEY", "TELEGRAM_BOT_TOKEN")
        }
except termios.error:
    sys.exit("Терминал не поддерживает скрытый ввод секрета.")
except (EOFError, KeyboardInterrupt):
    sys.exit("\nНастройка отменена.")

def quote(value):
    return json.dumps(value, ensure_ascii=False).replace("\x7f", r"\u007f")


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
env = "".join(f"export {name}={shlex.quote(value)}\n" for name, value in secrets.items())

try:
    with tempfile.TemporaryDirectory(dir=".") as directory:
        staged_config = Path(directory) / config_path
        staged_env = Path(directory) / env_path
        staged_config.write_text(config, encoding="utf-8")
        os.environ.update(secrets)
        load(staged_config)
        with os.fdopen(os.open(staged_env, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600),
                       "w", encoding="utf-8") as stream:
            stream.write(env)

        os.link(staged_config, config_path)
        try:
            os.link(staged_env, env_path)
        except OSError:
            config_path.unlink()
            raise
except (OSError, ValueError) as error:
    sys.exit(f"Ошибка настройки: {error}")

print("Созданы config.toml и .env. Запустите из каталога проекта:")
print("( . ./.env && python3 -m gitlab_assistant --config config.toml )")
PY

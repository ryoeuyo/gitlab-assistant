import argparse
import json
import logging
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.error import HTTPError

from .config import load
from .normalizer import diff
from .provider import collect
from .report import deliver, render


def run(config):
    scope = (config.gitlab_url, config.user_id)
    with closing(sqlite3.connect(config.database)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS snapshots (
            host TEXT, user_id INTEGER, issues TEXT NOT NULL, PRIMARY KEY(host, user_id))""")
        row = db.execute("SELECT issues FROM snapshots WHERE host=? AND user_id=?", scope).fetchone()
        logging.info("Сбор задач GitLab")
        current = collect(config)
        logging.info("Получено задач: %d. Подготовка отчёта", len(current))
        changes = diff(json.loads(row[0]) if row else {}, current)
        report = render(config, changes, initial=row is None)
        logging.info("Отправка отчёта в Telegram")
        try:
            deliver(config, report)
        except Exception:
            logging.error("Доставка всего отчёта не подтверждена")
            raise
        db.execute("INSERT OR REPLACE INTO snapshots VALUES (?, ?, ?)", (*scope, json.dumps(current)))
    logging.info("Отчёт доставлен, снимок сохранён")


def main():
    parser = argparse.ArgumentParser(description="Сводка изменений задач GitLab в Telegram")
    parser.add_argument("--config", type=Path, default=Path("config.toml"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        config = load(args.config)
    except (OSError, ValueError, AttributeError) as error:
        parser.exit(2, f"Ошибка конфигурации: {error}\n")
    try:
        run(config)
    except Exception as error:
        # Network exceptions may include the bot token in the URL.
        reason = f"HTTP {error.code}" if isinstance(error, HTTPError) else type(error).__name__
        parser.exit(1, f"Ошибка выполнения: {reason}\n")


if __name__ == "__main__":
    main()

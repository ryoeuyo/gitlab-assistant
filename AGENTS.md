# Repository guide

- Python 3.11+. The CLI entry point is `gitlab_assistant/__main__.py`. Tests live in `tests/`.
- Run tests with `python -m unittest discover -s tests -v` and lint with `ruff check .` (CI uses Ruff 0.11.13).
- Update `config.example.toml` when changing configuration options. Keep `.env`, `config.toml`, and local SQLite files out of commits.

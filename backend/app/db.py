"""Database readiness helper (SQLite schema and migrations arrive in Phase 3)."""

from pathlib import Path


def ensure_data_dir(database_url: str) -> Path | None:
    """Ensure the parent directory for a local SQLite database URL exists."""
    prefix = "sqlite:///"
    if not database_url.startswith(prefix):
        return None
    raw_path = database_url[len(prefix) :]
    if raw_path == ":memory:":
        return None
    db_path = Path(raw_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return db_path

from __future__ import annotations

import shutil
from pathlib import Path


APP_DATA_FOLDER = "ASBS"
DATABASE_FILENAME = "bills.db"


def documents_directory() -> Path:
    """Return the conventional per-user Documents folder on major desktop OSes."""
    return Path.home() / "Documents"


def database_path() -> Path:
    """Create the ASBS data folder and return its database path."""
    folder = documents_directory() / APP_DATA_FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    return folder / DATABASE_FILENAME


def migrate_legacy_database(project_directory: Path) -> Path:
    """Move a legacy project-local database to Documents/ASBS on first launch."""
    destination = database_path()
    legacy = project_directory / DATABASE_FILENAME
    if legacy.exists() and not destination.exists():
        shutil.move(str(legacy), str(destination))
    return destination

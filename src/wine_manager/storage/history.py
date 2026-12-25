"""Persistent JSON launch history."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from wine_manager.models import HistoryEntry, LaunchConfig
from wine_manager.storage.paths import get_history_file

logger = logging.getLogger(__name__)

MAX_HISTORY_ENTRIES = 50


def load_history(path: Path | None = None) -> list[HistoryEntry]:
    """Load recent history entries, returning [] if missing or corrupt."""
    history_path = path if path is not None else get_history_file()
    if not history_path.is_file():
        return []

    try:
        raw = json.loads(history_path.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Failed to parse history %s (%s); starting empty.", history_path, exc)
        return []

    if not isinstance(raw, list):
        return []

    entries: list[HistoryEntry] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        try:
            entries.append(HistoryEntry.from_dict(item))
        except Exception:
            continue
    return entries[:MAX_HISTORY_ENTRIES]


def save_history(entries: list[HistoryEntry], path: Path | None = None) -> Path:
    """Write history entries to JSON, capped at MAX_HISTORY_ENTRIES."""
    history_path = path if path is not None else get_history_file()
    history_path.parent.mkdir(parents=True, exist_ok=True)
    trimmed = entries[:MAX_HISTORY_ENTRIES]
    history_path.write_text(
        json.dumps([entry.to_dict() for entry in trimmed], indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return history_path


def record_launch(config: LaunchConfig, path: Path | None = None) -> list[HistoryEntry]:
    """Record a launch, deduplicating and bubbling it to the top of history."""
    workdir = str(config.workdir or config.executable.parent)
    now = datetime.now(timezone.utc).isoformat()
    candidate = HistoryEntry(
        prefix_path=str(config.prefix.path),
        runner_path=str(config.runner.path),
        executable_path=str(config.executable),
        args=list(config.args),
        env=dict(config.env),
        workdir=workdir,
        use_workdir=config.use_workdir,
        last_used=now,
        run_count=1,
    )
    target_key = candidate.dedup_key()

    entries = load_history(path)
    updated: list[HistoryEntry] = []
    for existing in entries:
        if existing.dedup_key() == target_key:
            candidate.run_count = existing.run_count + 1
            continue
        updated.append(existing)

    updated.insert(0, candidate)
    updated = updated[:MAX_HISTORY_ENTRIES]
    save_history(updated, path)
    return updated


def remove_history_entry(index: int, path: Path | None = None) -> list[HistoryEntry]:
    """Remove a history entry by index and persist."""
    entries = load_history(path)
    if 0 <= index < len(entries):
        entries.pop(index)
        save_history(entries, path)
    return entries

"""XDG base directory helpers."""

from __future__ import annotations

import os
from pathlib import Path

APP_DIR_NAME = "wine-manager"


def get_config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    if base:
        return Path(base) / APP_DIR_NAME
    return Path.home() / ".config" / APP_DIR_NAME


def get_state_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME")
    if base:
        return Path(base) / APP_DIR_NAME
    return Path.home() / ".local" / "state" / APP_DIR_NAME


def get_config_file() -> Path:
    return get_config_dir() / "config.toml"


def get_history_file() -> Path:
    return get_state_dir() / "history.json"


def get_logs_dir() -> Path:
    return get_state_dir() / "logs"

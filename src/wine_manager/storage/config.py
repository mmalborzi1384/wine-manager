"""TOML configuration loading and saving."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import tomli_w

from wine_manager.models import AppConfig
from wine_manager.storage.paths import get_config_file

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 fallback
    import tomli as tomllib  # type: ignore[no-redef]

logger = logging.getLogger(__name__)


def _str_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if isinstance(item, (str, Path)) and str(item).strip()]


def load_config(path: Path | None = None) -> AppConfig:
    """Load AppConfig from TOML, falling back to defaults if missing or corrupt."""
    config_path = path if path is not None else get_config_file()
    if not config_path.is_file():
        return AppConfig()

    try:
        raw = tomllib.loads(config_path.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Failed to parse config %s (%s); using defaults.", config_path, exc)
        return AppConfig()

    if not isinstance(raw, dict):
        return AppConfig()

    mode = raw.get("default_launch_mode", "foreground")
    if mode not in ("foreground", "detached"):
        mode = "foreground"

    raw_depth = raw.get("default_max_depth", 6)
    try:
        max_depth = max(0, int(raw_depth))
    except (TypeError, ValueError):
        max_depth = 6

    default_prefix = raw.get("default_prefix")
    default_runner = raw.get("default_runner")

    return AppConfig(
        extra_prefix_dirs=_str_list(raw.get("extra_prefix_dirs")),
        explicit_prefixes=_str_list(raw.get("explicit_prefixes")),
        extra_runners=_str_list(raw.get("extra_runners")),
        default_prefix=str(default_prefix)
        if isinstance(default_prefix, str) and default_prefix
        else None,
        default_runner=str(default_runner)
        if isinstance(default_runner, str) and default_runner
        else None,
        default_max_depth=max_depth,
        default_launch_mode=mode,
    )


def save_config(config: AppConfig, path: Path | None = None) -> Path:
    """Persist AppConfig to TOML, creating parent directories as needed."""
    config_path = path if path is not None else get_config_file()
    config_path.parent.mkdir(parents=True, exist_ok=True)

    payload: dict[str, Any] = {
        "extra_prefix_dirs": list(config.extra_prefix_dirs),
        "explicit_prefixes": list(config.explicit_prefixes),
        "extra_runners": list(config.extra_runners),
        "default_max_depth": int(config.default_max_depth),
        "default_launch_mode": config.default_launch_mode,
    }
    if config.default_prefix:
        payload["default_prefix"] = config.default_prefix
    if config.default_runner:
        payload["default_runner"] = config.default_runner

    config_path.write_bytes(tomli_w.dumps(payload).encode("utf-8"))
    return config_path

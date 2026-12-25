"""Tests for XDG config and history storage."""

from __future__ import annotations

from pathlib import Path

from wine_manager.models import (
    AppConfig,
    HistoryEntry,
    LaunchConfig,
    PrefixArch,
    PrefixSource,
    RunnerKind,
    WinePrefix,
    WineRunner,
)
from wine_manager.storage.config import load_config, save_config
from wine_manager.storage.history import (
    MAX_HISTORY_ENTRIES,
    load_history,
    record_launch,
    remove_history_entry,
    save_history,
)


def _sample_launch(exe: str = "/apps/tool.exe", args: list[str] | None = None) -> LaunchConfig:
    return LaunchConfig(
        prefix=WinePrefix(
            name="default",
            path=Path("/home/u/.wine"),
            source=PrefixSource.DEFAULT,
            arch=PrefixArch.WIN64,
        ),
        runner=WineRunner(
            name="wine",
            path=Path("/usr/bin/wine"),
            kind=RunnerKind.WINE,
            source="system",
        ),
        executable=Path(exe),
        args=args or [],
        env={"WINEDEBUG": "-all"},
        workdir=Path(exe).parent,
        use_workdir=True,
    )


def test_config_defaults_when_missing(isolated_xdg: dict[str, Path]) -> None:
    cfg = load_config()
    assert cfg.extra_prefix_dirs == []
    assert cfg.explicit_prefixes == []
    assert cfg.extra_runners == []
    assert cfg.default_max_depth == 6
    assert cfg.default_launch_mode == "foreground"


def test_config_roundtrip(isolated_xdg: dict[str, Path]) -> None:
    cfg = AppConfig(
        extra_prefix_dirs=["/mnt/prefixes"],
        explicit_prefixes=["/opt/wine-app"],
        extra_runners=["/opt/wine/bin/wine"],
        default_prefix="default",
        default_runner="/usr/bin/wine",
        default_max_depth=4,
        default_launch_mode="detached",
    )
    saved = save_config(cfg)
    assert saved.is_file()
    loaded = load_config()
    assert loaded == cfg


def test_config_corrupt_toml_returns_defaults(isolated_xdg: dict[str, Path]) -> None:
    bad = isolated_xdg["config_home"] / "wine-manager" / "config.toml"
    bad.parent.mkdir(parents=True)
    bad.write_text("this is not valid [ toml =", encoding="utf-8")
    cfg = load_config(bad)
    assert cfg == AppConfig()


def test_history_corrupt_json_returns_empty(isolated_xdg: dict[str, Path]) -> None:
    bad = isolated_xdg["state_home"] / "wine-manager" / "history.json"
    bad.parent.mkdir(parents=True)
    bad.write_text("{broken json", encoding="utf-8")
    assert load_history(bad) == []


def test_history_deduplicates_and_bumps_count(isolated_xdg: dict[str, Path]) -> None:
    record_launch(_sample_launch("/apps/first.exe"))
    record_launch(_sample_launch("/apps/second.exe"))
    entries = record_launch(_sample_launch("/apps/first.exe"))

    assert len(entries) == 2
    assert entries[0].executable_path == "/apps/first.exe"
    assert entries[0].run_count == 2
    assert entries[1].executable_path == "/apps/second.exe"
    assert entries[1].run_count == 1


def test_history_caps_at_max_entries(isolated_xdg: dict[str, Path]) -> None:
    seed = [
        HistoryEntry(
            prefix_path="/p",
            runner_path="/r",
            executable_path=f"/apps/app{i}.exe",
            args=[],
            env={},
            workdir="/apps",
            use_workdir=True,
            last_used="2026-01-01T00:00:00+00:00",
        )
        for i in range(MAX_HISTORY_ENTRIES + 10)
    ]
    save_history(seed)
    loaded = load_history()
    assert len(loaded) == MAX_HISTORY_ENTRIES
    assert loaded[0].executable_path == "/apps/app0.exe"


def test_history_remove_entry(isolated_xdg: dict[str, Path]) -> None:
    record_launch(_sample_launch("/apps/a.exe"))
    record_launch(_sample_launch("/apps/b.exe"))
    remaining = remove_history_entry(0)
    assert len(remaining) == 1
    assert remaining[0].executable_path == "/apps/a.exe"

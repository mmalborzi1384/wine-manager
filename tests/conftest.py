"""Shared pytest fixtures for wine-manager."""

from __future__ import annotations

import stat
from collections.abc import Callable
from pathlib import Path

import pytest


@pytest.fixture
def isolated_xdg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """Isolate HOME, XDG_CONFIG_HOME, and XDG_STATE_HOME to temporary directories."""
    home = tmp_path / "home"
    config_home = tmp_path / "config"
    state_home = tmp_path / "state"
    home.mkdir()
    config_home.mkdir()
    state_home.mkdir()

    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))
    monkeypatch.setenv("XDG_STATE_HOME", str(state_home))
    monkeypatch.delenv("WINEPREFIX", raising=False)

    return {
        "home": home,
        "config_home": config_home,
        "state_home": state_home,
    }


@pytest.fixture
def make_prefix() -> Callable[..., Path]:
    """Create a minimal valid Wine prefix directory."""

    def _make(
        path: Path,
        *,
        arch: str | None = "win64",
        with_system_reg: bool = True,
        with_user_reg: bool = False,
        with_x86_dir: bool = False,
    ) -> Path:
        drive_c = path / "drive_c"
        drive_c.mkdir(parents=True, exist_ok=True)
        (drive_c / "Program Files").mkdir(exist_ok=True)
        if with_x86_dir:
            (drive_c / "Program Files (x86)").mkdir(exist_ok=True)
        if with_system_reg:
            content = "WINE REGISTRY Version 2\n"
            if arch:
                content += f"#arch={arch}\n"
            (path / "system.reg").write_text(content, encoding="utf-8")
        if with_user_reg:
            (path / "user.reg").write_text("WINE REGISTRY Version 2\n", encoding="utf-8")
        return path

    return _make


@pytest.fixture
def make_runner() -> Callable[..., Path]:
    """Create an executable fake Wine or Proton runner script."""

    def _make(path: Path, *, script: str | None = None) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        if script is None:
            script = (
                "#!/bin/sh\n"
                'if [ "$1" = "--version" ]; then echo "wine-9.0 (fake)"; exit 0; fi\n'
                'echo "PREFIX=$WINEPREFIX"\n'
                'echo "PWD=$(pwd)"\n'
                'echo "ARGS=$*"\n'
            )
        path.write_text(script, encoding="utf-8")
        mode = path.stat().st_mode
        path.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        return path

    return _make


@pytest.fixture
def make_exe() -> Callable[..., Path]:
    """Create a dummy .exe file of a given size."""

    def _make(path: Path, *, size_bytes: int = 1024) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"MZ" + b"\x00" * max(0, size_bytes - 2))
        return path

    return _make

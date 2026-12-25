"""Tests for recursive .exe discovery and ranking."""

from __future__ import annotations

import os
import threading
from collections.abc import Callable
from pathlib import Path

import pytest

from wine_manager.discovery.executables import is_helper_executable, scan_executables


def test_direct_exe_and_errors(tmp_path: Path, make_exe: Callable[..., Path]) -> None:
    exe = make_exe(tmp_path / "Launcher.EXE", size_bytes=2048)
    found = scan_executables(exe)
    assert len(found) == 1
    assert found[0].relative_path == Path("Launcher.EXE")
    assert found[0].depth == 0
    assert found[0].size_bytes == 2048

    txt = tmp_path / "readme.txt"
    txt.write_text("hello", encoding="utf-8")
    with pytest.raises(ValueError, match="Not an .exe"):
        scan_executables(txt)

    with pytest.raises(FileNotFoundError):
        scan_executables(tmp_path / "missing.exe")


def test_recursive_scan_ranking_and_helper_toggle(
    tmp_path: Path,
    make_exe: Callable[..., Path],
) -> None:
    root = tmp_path / "app"
    make_exe(root / "SmallTool.exe", size_bytes=512)
    make_exe(root / "MainApp.exe", size_bytes=8192)
    make_exe(root / "unins000.exe", size_bytes=4096)
    make_exe(root / "bin" / "Nested.exe", size_bytes=16384)
    make_exe(root / "_CommonRedist" / "vcredist_x64.exe", size_bytes=32768)
    make_exe(root / "a" / "b" / "c" / "Deep.exe", size_bytes=4096)

    all_exes = scan_executables(root, max_depth=2, include_helpers=True)
    rels = [e.relative_path.as_posix() for e in all_exes]
    assert rels == [
        "MainApp.exe",
        "SmallTool.exe",
        "bin/Nested.exe",
        "unins000.exe",
        "_CommonRedist/vcredist_x64.exe",
    ]
    assert "a/b/c/Deep.exe" not in rels

    primary_only = scan_executables(root, max_depth=2, include_helpers=False)
    assert [e.relative_path.as_posix() for e in primary_only] == [
        "MainApp.exe",
        "SmallTool.exe",
        "bin/Nested.exe",
    ]
    assert is_helper_executable(Path("Tools/CrashHandler.exe")) is True
    assert is_helper_executable(Path("App.exe")) is False


def test_symlink_loop_and_dosdevices_skipped(tmp_path: Path, make_exe: Callable[..., Path]) -> None:
    root = tmp_path / "looproot"
    make_exe(root / "App.exe")
    (root / "loop").symlink_to(root)
    dosdev = root / "dosdevices"
    dosdev.mkdir()
    make_exe(dosdev / "should_skip.exe")

    found = scan_executables(root)
    assert [e.relative_path.as_posix() for e in found] == ["App.exe"]


@pytest.mark.skipif(os.geteuid() == 0, reason="Root ignores chmod 000")
def test_permission_denied_dir_skipped(tmp_path: Path, make_exe: Callable[..., Path]) -> None:
    root = tmp_path / "permroot"
    make_exe(root / "Ok.exe")
    locked = root / "locked"
    make_exe(locked / "Secret.exe")
    locked.chmod(0o000)
    try:
        found = scan_executables(root)
        assert [e.relative_path.as_posix() for e in found] == ["Ok.exe"]
    finally:
        locked.chmod(0o755)


def test_cancel_event_stops_scan(tmp_path: Path, make_exe: Callable[..., Path]) -> None:
    root = tmp_path / "cancelroot"
    make_exe(root / "App.exe")
    event = threading.Event()
    event.set()
    assert scan_executables(root, cancel_event=event) == []

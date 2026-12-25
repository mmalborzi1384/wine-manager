"""Headless Pilot tests for the wine-manager Textual TUI."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

from textual.widgets import Input, ListView, Static, TabbedContent, TextArea

from wine_manager.models import AppConfig
from wine_manager.storage.history import load_history
from wine_manager.tui.app import WineManagerApp


async def test_tui_preview_filter_helpers_and_print_exit(
    isolated_xdg: dict[str, Path],
    tmp_path: Path,
    make_prefix: Callable[..., Path],
    make_runner: Callable[..., Path],
    make_exe: Callable[..., Path],
) -> None:
    home = isolated_xdg["home"]
    make_prefix(home / ".wine")
    make_prefix(home / ".local" / "share" / "wineprefixes" / "work")

    sys_bin = tmp_path / "sysbin"
    make_runner(sys_bin / "wine")

    app_dir = tmp_path / "My App"
    make_exe(app_dir / "MainApp.exe", size_bytes=8192)
    make_exe(app_dir / "unins000.exe", size_bytes=1024)

    app = WineManagerApp(
        initial_path=app_dir,
        config=AppConfig(),
        home=home,
        env={},
        path_env=str(sys_bin),
        probe_runner_versions=False,
    )
    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.pause(0.2)
        preview = str(app.query_one("#command-preview", Static).content)
        assert "MainApp.exe" in preview
        assert "WINEPREFIX=" in preview

        # Helper is hidden initially; pressing 'h' reveals it.
        exe_list = app.query_one("#exe-list", ListView)
        assert len(exe_list.children) == 1
        await pilot.press("h")
        await pilot.pause(0.05)
        assert len(exe_list.children) == 2

        # Typing inside filter input must NOT trigger single-letter actions like 'q'.
        prefix_filter = app.query_one("#prefix-filter", Input)
        prefix_filter.focus()
        await pilot.press("w", "o", "r", "k")
        await pilot.pause(0.05)
        assert prefix_filter.value == "work"
        assert app.is_running
        assert len(app.query_one("#prefix-list", ListView).children) == 1

        # Move focus off input and print & exit with 'p'.
        app.query_one("#exe-list", ListView).focus()
        await pilot.press("p")
        await pilot.pause(0.05)

    assert app.return_value is not None
    assert "MainApp.exe" in app.return_value
    assert "work" in app.return_value


async def test_tui_options_modal_detached_and_recent_tab(
    isolated_xdg: dict[str, Path],
    tmp_path: Path,
    make_prefix: Callable[..., Path],
    make_runner: Callable[..., Path],
    make_exe: Callable[..., Path],
) -> None:
    home = isolated_xdg["home"]
    make_prefix(home / ".wine")
    sys_bin = tmp_path / "sysbin"
    make_runner(sys_bin / "wine")

    app_dir = tmp_path / "AppFolder"
    make_exe(app_dir / "Tool.exe", size_bytes=4096)

    app = WineManagerApp(
        initial_path=app_dir,
        config=AppConfig(),
        home=home,
        env={},
        path_env=str(sys_bin),
        probe_runner_versions=False,
    )
    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.pause(0.2)

        # Open Launch Options modal and set args + env
        await pilot.press("c")
        await pilot.pause(0.05)
        args_input = app.screen.query_one("#args-input", Input)
        args_input.value = "--safe-mode"
        env_area = app.screen.query_one("#env-textarea", TextArea)
        env_area.load_text("WINEDEBUG=-all")
        await pilot.click("#opt-save")
        await pilot.pause(0.05)

        preview = str(app.query_one("#command-preview", Static).content)
        assert "--safe-mode" in preview
        assert "WINEDEBUG=-all" in preview

        # Launch detached with 'b' -> records history & writes log file
        await pilot.press("b")
        await pilot.pause(0.15)
        deadline = time.time() + 2.0
        while time.time() < deadline and not load_history():
            await pilot.pause(0.05)

        history = load_history()
        assert len(history) == 1
        assert history[0].args == ["--safe-mode"]

        # Switch to Recent tab ('2') and delete entry ('d')
        await pilot.press("2")
        await pilot.pause(0.1)
        assert app.query_one("#tabs", TabbedContent).active == "tab-recent"
        assert len(app.query_one("#recent-list", ListView).children) == 1
        await pilot.press("d")
        await pilot.pause(0.1)
        assert len(app.query_one("#recent-list", ListView).children) == 0
        assert load_history() == []

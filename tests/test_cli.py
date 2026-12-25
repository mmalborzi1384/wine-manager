"""Tests for the Click CLI and routing behavior."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

from click.testing import CliRunner

from wine_manager.cli import main


def test_cli_prefixes_runners_scan_json(
    isolated_xdg: dict[str, Path],
    tmp_path: Path,
    monkeypatch,
    make_prefix: Callable[..., Path],
    make_runner: Callable[..., Path],
    make_exe: Callable[..., Path],
) -> None:
    home = isolated_xdg["home"]
    make_prefix(home / ".wine")
    sys_bin = tmp_path / "sysbin"
    make_runner(sys_bin / "wine")
    monkeypatch.setenv("PATH", str(sys_bin))

    app_dir = tmp_path / "app"
    make_exe(app_dir / "Main.exe", size_bytes=4096)
    make_exe(app_dir / "unins000.exe", size_bytes=1024)

    runner = CliRunner()
    res_p = runner.invoke(main, ["prefixes", "--json"])
    assert res_p.exit_code == 0
    prefixes = json.loads(res_p.output)
    assert any(p["name"] == "default" for p in prefixes)

    res_r = runner.invoke(main, ["runners", "--json"])
    assert res_r.exit_code == 0
    runners = json.loads(res_r.output)
    assert any(r["name"] == "system wine" for r in runners)

    res_scan = runner.invoke(main, ["scan", str(app_dir), "--json"])
    assert res_scan.exit_code == 0
    scanned = json.loads(res_scan.output)
    assert [e["relative_path"] for e in scanned] == ["Main.exe"]

    res_scan_all = runner.invoke(main, ["scan", str(app_dir), "--include-helpers", "--json"])
    assert res_scan_all.exit_code == 0
    scanned_all = json.loads(res_scan_all.output)
    assert len(scanned_all) == 2


def test_cli_cmd_run_detached_and_history(
    isolated_xdg: dict[str, Path],
    tmp_path: Path,
    monkeypatch,
    make_prefix: Callable[..., Path],
    make_runner: Callable[..., Path],
    make_exe: Callable[..., Path],
) -> None:
    home = isolated_xdg["home"]
    pfx = make_prefix(home / ".wine")
    sys_bin = tmp_path / "sysbin"
    make_runner(sys_bin / "wine")
    monkeypatch.setenv("PATH", str(sys_bin))

    exe = make_exe(tmp_path / "My App" / "Tool.exe")
    runner = CliRunner()

    res_cmd = runner.invoke(
        main,
        ["cmd", str(exe), "--prefix", "default", "--arg", "--flag", "--env", "FOO=bar", "--no-cd"],
    )
    assert res_cmd.exit_code == 0
    assert "WINEPREFIX=" in res_cmd.output
    assert "FOO=bar" in res_cmd.output
    assert "--flag" in res_cmd.output
    assert not res_cmd.output.strip().startswith("cd ")

    # Missing prefix / missing runner errors
    assert runner.invoke(main, ["cmd", str(exe), "--prefix", "nope"]).exit_code != 0
    assert (
        runner.invoke(main, ["cmd", str(exe), "--prefix", str(pfx), "--runner", "nope"]).exit_code
        != 0
    )

    # Detached run + history
    res_run = runner.invoke(main, ["run", str(exe), "--prefix", "default", "--detached"])
    assert res_run.exit_code == 0
    assert "Launched detached PID" in res_run.output

    res_hist = runner.invoke(main, ["history", "--json"])
    assert res_hist.exit_code == 0
    hist = json.loads(res_hist.output)
    assert len(hist) == 1
    assert hist[0]["executable_path"] == str(exe.resolve())


def test_cli_path_routing_and_non_tty_guard(tmp_path: Path) -> None:
    runner = CliRunner()

    with patch("wine_manager.cli.launch_tui") as mock_tui:
        res1 = runner.invoke(main, ["./run"])
        assert res1.exit_code == 0
        mock_tui.assert_called_once()
        assert mock_tui.call_args.kwargs["initial_path"] == Path("./run")

    with patch("wine_manager.cli.launch_tui") as mock_tui2:
        res2 = runner.invoke(main, ["tui", "run"])
        assert res2.exit_code == 0
        mock_tui2.assert_called_once()
        assert mock_tui2.call_args.kwargs["initial_path"] == Path("run")

    # CliRunner uses non-TTY stdin/stdout by default -> guard exits 2
    res_nontty = runner.invoke(main, ["tui", str(tmp_path)])
    assert res_nontty.exit_code == 2
    assert "TTY" in res_nontty.output or "wine-manager cmd" in res_nontty.output

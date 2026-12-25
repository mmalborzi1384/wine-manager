"""Tests for command building, quoting safety, and foreground/detached execution."""

from __future__ import annotations

import subprocess
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from wine_manager.models import (
    LaunchConfig,
    PrefixArch,
    PrefixSource,
    RunnerKind,
    WinePrefix,
    WineRunner,
)
from wine_manager.runner.command import build_launch_command, parse_env_pairs
from wine_manager.runner.executor import run_detached, run_foreground


def test_wine_command_quoting_and_bash_syntax(
    tmp_path: Path,
    make_runner: Callable[..., Path],
) -> None:
    wine_bin = make_runner(tmp_path / "my bin" / "wine")
    exe = tmp_path / "App's (2026) پرونده" / "My App.exe"
    prefix = WinePrefix(
        name="custom",
        path=tmp_path / "prefix with 'quotes'",
        source=PrefixSource.CUSTOM,
        arch=PrefixArch.WIN64,
    )
    runner = WineRunner("custom wine", wine_bin, RunnerKind.WINE, "custom")
    cfg = LaunchConfig(
        prefix=prefix,
        runner=runner,
        executable=exe,
        args=["--flag", "hello world", "it's ok"],
        env={"WINEDEBUG": "-all", "DXVK_HUD": "fps"},
        use_workdir=True,
    )

    built = build_launch_command(cfg)
    assert built.warning is None
    assert built.workdir == exe.parent
    assert built.shell_command.startswith("cd ")
    assert "WINEPREFIX=" in built.shell_command
    assert "WINEDEBUG=-all" in built.shell_command

    syntax = subprocess.run(["bash", "-n", "-c", built.shell_command], check=False)
    assert syntax.returncode == 0

    no_cd = LaunchConfig(prefix=prefix, runner=runner, executable=exe, use_workdir=False)
    built_no_cd = build_launch_command(no_cd)
    assert not built_no_cd.shell_command.startswith("cd ")
    assert built_no_cd.workdir is None


def test_proton_command_steam_prefix_and_non_steam_fallback(
    tmp_path: Path,
    make_runner: Callable[..., Path],
) -> None:
    proton_script = make_runner(tmp_path / "Proton" / "proton")
    internal_wine = make_runner(tmp_path / "Proton" / "files" / "bin" / "wine")
    steam_root = tmp_path / "Steam"
    runner = WineRunner(
        "Proton 9",
        proton_script,
        RunnerKind.PROTON,
        "steam",
        wine_binary=internal_wine,
        steam_root=steam_root,
    )

    steam_pfx = WinePrefix(
        "App",
        tmp_path / "compatdata" / "420" / "pfx",
        PrefixSource.STEAM,
        PrefixArch.WIN64,
    )
    exe = tmp_path / "App.exe"
    built = build_launch_command(LaunchConfig(prefix=steam_pfx, runner=runner, executable=exe))
    assert built.effective_runner.kind == RunnerKind.PROTON
    assert built.argv[1] == "run"
    assert built.env_overrides["STEAM_COMPAT_DATA_PATH"] == str(tmp_path / "compatdata" / "420")
    assert built.env_overrides["STEAM_COMPAT_CLIENT_INSTALL_PATH"] == str(steam_root)
    assert built.warning is None

    std_pfx = WinePrefix("default", tmp_path / ".wine", PrefixSource.DEFAULT, PrefixArch.WIN64)
    built_fallback = build_launch_command(
        LaunchConfig(prefix=std_pfx, runner=runner, executable=exe)
    )
    assert built_fallback.effective_runner.kind == RunnerKind.WINE
    assert built_fallback.effective_runner.path == internal_wine
    assert built_fallback.env_overrides["WINEPREFIX"] == str(std_pfx.path)
    assert built_fallback.warning is not None


def test_invalid_env_var_name_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Invalid environment variable"):
        parse_env_pairs(["1BAD=value"])
    with pytest.raises(ValueError, match="Invalid environment variable"):
        parse_env_pairs(["FOO;rm=1"])
    assert parse_env_pairs(["# comment", "", "WINEDEBUG=-all", "A=b=c"]) == {
        "WINEDEBUG": "-all",
        "A": "b=c",
    }


def test_run_foreground_and_detached(
    tmp_path: Path,
    make_runner: Callable[..., Path],
    make_exe: Callable[..., Path],
) -> None:
    wine_bin = make_runner(tmp_path / "fake-wine")
    exe = make_exe(tmp_path / "appdir" / "App.exe")
    prefix = WinePrefix("default", tmp_path / ".wine", PrefixSource.DEFAULT, PrefixArch.WIN64)
    runner = WineRunner("fake", wine_bin, RunnerKind.WINE, "custom")
    cfg = LaunchConfig(prefix=prefix, runner=runner, executable=exe, args=["--demo"])

    code = run_foreground(cfg)
    assert code == 0

    logs_dir = tmp_path / "logs"
    result = run_detached(cfg, logs_dir=logs_dir)
    assert result.pid > 0
    assert result.log_file.parent == logs_dir

    # Wait briefly for the tiny shell script to finish writing output.
    deadline = time.time() + 3.0
    content = ""
    while time.time() < deadline:
        content = result.log_file.read_text(encoding="utf-8")
        if "ARGS=" in content:
            break
        time.sleep(0.05)

    assert f"PREFIX={prefix.path}" in content
    assert f"PWD={exe.parent}" in content
    assert "--demo" in content

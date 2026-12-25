"""Tests for Wine/Proton runner discovery and safe resolution."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from wine_manager.discovery.runners import (
    IncompatibleRunnerError,
    discover_runners,
    resolve_effective_runner,
    select_default_runner,
)
from wine_manager.models import (
    AppConfig,
    PrefixArch,
    PrefixSource,
    RunnerKind,
    WinePrefix,
    WineRunner,
)


def test_discover_runners_across_sources_and_ignores_non_executable(
    tmp_path: Path,
    make_runner: Callable[..., Path],
) -> None:
    home = tmp_path / "home"
    sys_bin = tmp_path / "sysbin"
    home.mkdir()
    sys_bin.mkdir()

    # System wine + non-executable file ignored
    sys_wine = make_runner(sys_bin / "wine")
    non_exec = home / ".local" / "share" / "lutris" / "runners" / "wine" / "broken" / "bin" / "wine"
    non_exec.parent.mkdir(parents=True)
    non_exec.write_text("#!/bin/sh\n", encoding="utf-8")

    # Lutris, Bottles, Heroic, Steam Proton with internal wine
    make_runner(
        home / ".local" / "share" / "lutris" / "runners" / "wine" / "lutris-ge" / "bin" / "wine"
    )
    make_runner(home / ".local" / "share" / "bottles" / "runners" / "soda-9.0" / "bin" / "wine")
    make_runner(home / ".config" / "heroic" / "tools" / "wine" / "heroic-wine" / "bin" / "wine")

    proton_dir = home / ".steam" / "steam" / "steamapps" / "common" / "Proton 9.0"
    make_runner(proton_dir / "proton")
    make_runner(proton_dir / "files" / "bin" / "wine")

    # Custom symlink duplicate should be deduplicated
    custom_dup = tmp_path / "custom-wine"
    custom_dup.symlink_to(sys_wine)
    cfg = AppConfig(extra_runners=[str(custom_dup)])

    runners = discover_runners(cfg, home=home, path_env=str(sys_bin), probe_version=False)
    names = {r.name for r in runners}

    assert "system wine" in names
    assert "lutris-ge" in names
    assert "soda-9.0" in names
    assert "heroic-wine" in names
    assert "Proton 9.0" in names
    assert "broken" not in names
    assert "custom-wine" not in names

    proton = next(r for r in runners if r.name == "Proton 9.0")
    assert proton.kind == RunnerKind.PROTON
    assert proton.wine_binary == proton_dir / "files" / "bin" / "wine"


def test_select_default_runner_priority() -> None:
    sys_wine = WineRunner("system wine", Path("/usr/bin/wine"), RunnerKind.WINE, "system")
    lutris = WineRunner("lutris-ge-8", Path("/l/wine"), RunnerKind.WINE, "lutris")
    soda = WineRunner("soda-9.0", Path("/b/wine"), RunnerKind.WINE, "bottles")
    runners = [sys_wine, lutris, soda]

    p_with_pref = WinePrefix(
        "b", Path("/b"), PrefixSource.BOTTLES, PrefixArch.WIN64, preferred_runner="soda-9.0"
    )
    assert select_default_runner(p_with_pref, runners) == soda

    p_plain = WinePrefix("d", Path("/d"), PrefixSource.DEFAULT, PrefixArch.WIN64)
    assert (
        select_default_runner(p_plain, runners, AppConfig(default_runner="lutris-ge-8")) == lutris
    )
    assert select_default_runner(p_plain, runners, AppConfig()) == sys_wine
    assert select_default_runner(p_plain, [lutris, soda], AppConfig()) == lutris


def test_resolve_effective_runner_proton_safety(
    tmp_path: Path, make_runner: Callable[..., Path]
) -> None:
    proton_script = make_runner(tmp_path / "Proton" / "proton")
    internal_wine = make_runner(tmp_path / "Proton" / "files" / "bin" / "wine")

    proton_with_wine = WineRunner(
        "Proton", proton_script, RunnerKind.PROTON, "steam", wine_binary=internal_wine
    )
    proton_bare = WineRunner(
        "ProtonBare", proton_script, RunnerKind.PROTON, "steam", wine_binary=None
    )

    steam_pfx = WinePrefix(
        "App", tmp_path / "compatdata" / "123" / "pfx", PrefixSource.STEAM, PrefixArch.WIN64
    )
    std_pfx = WinePrefix("default", tmp_path / ".wine", PrefixSource.DEFAULT, PrefixArch.WIN64)

    eff, note = resolve_effective_runner(steam_pfx, proton_with_wine)
    assert eff.kind == RunnerKind.PROTON
    assert note is None

    eff2, note2 = resolve_effective_runner(std_pfx, proton_with_wine)
    assert eff2.kind == RunnerKind.WINE
    assert eff2.path == internal_wine
    assert note2 is not None

    with pytest.raises(IncompatibleRunnerError):
        resolve_effective_runner(std_pfx, proton_bare)

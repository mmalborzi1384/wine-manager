"""Tests for Wine prefix discovery."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from wine_manager.discovery.prefixes import (
    detect_prefix_arch,
    discover_prefixes,
    is_valid_prefix,
)
from wine_manager.models import AppConfig, PrefixArch, PrefixSource


def test_is_valid_prefix_checks_drive_c_and_reg(
    tmp_path: Path, make_prefix: Callable[..., Path]
) -> None:
    valid = make_prefix(tmp_path / "valid")
    assert is_valid_prefix(valid) is True

    user_reg_only = make_prefix(tmp_path / "useronly", with_system_reg=False, with_user_reg=True)
    assert is_valid_prefix(user_reg_only) is True

    missing_reg = tmp_path / "noreg"
    (missing_reg / "drive_c").mkdir(parents=True)
    assert is_valid_prefix(missing_reg) is False

    missing_drive = tmp_path / "nodrive"
    missing_drive.mkdir()
    (missing_drive / "system.reg").write_text("WINE REGISTRY Version 2\n", encoding="utf-8")
    assert is_valid_prefix(missing_drive) is False


def test_detect_prefix_arch(tmp_path: Path, make_prefix: Callable[..., Path]) -> None:
    p64 = make_prefix(tmp_path / "p64", arch="win64")
    p32 = make_prefix(tmp_path / "p32", arch="win32")
    p_fallback = make_prefix(tmp_path / "p_fb", arch=None, with_x86_dir=True)
    assert detect_prefix_arch(p64) == PrefixArch.WIN64
    assert detect_prefix_arch(p32) == PrefixArch.WIN32
    assert detect_prefix_arch(p_fallback) == PrefixArch.WIN64


def test_discover_prefixes_all_sources_and_dedup(
    tmp_path: Path,
    make_prefix: Callable[..., Path],
) -> None:
    home = tmp_path / "home"
    home.mkdir()

    # Default ~/.wine + symlink duplicate in wineprefixes
    default_pfx = make_prefix(home / ".wine", arch="win64")
    wp_dir = home / ".local" / "share" / "wineprefixes"
    wp_dir.mkdir(parents=True)
    (wp_dir / "dup-default").symlink_to(default_pfx)
    make_prefix(wp_dir / "work", arch="win32")

    # Bottles (valid bottle.yml + corrupt bottle.yml)
    bottle_a = make_prefix(home / ".local" / "share" / "bottles" / "bottles" / "bottle-a")
    (bottle_a / "bottle.yml").write_text(
        "Name: Office Suite\nArch: win64\nRunner: soda-9.0\n",
        encoding="utf-8",
    )
    bottle_bad = make_prefix(home / ".local" / "share" / "bottles" / "bottles" / "bottle-bad")
    (bottle_bad / "bottle.yml").write_text(":::[not yaml", encoding="utf-8")

    # Lutris YAML
    lutris_pfx = make_prefix(tmp_path / "lutris-app")
    lutris_cfg = home / ".config" / "lutris" / "games"
    lutris_cfg.mkdir(parents=True)
    (lutris_cfg / "my-app.yml").write_text(
        f"name: My Lutris App\ngame:\n  prefix: {lutris_pfx}\nwine:\n  version: lutris-ge-8\n",
        encoding="utf-8",
    )

    # Heroic JSON
    heroic_pfx = make_prefix(tmp_path / "heroic-app")
    heroic_cfg = home / ".config" / "heroic" / "GamesConfig"
    heroic_cfg.mkdir(parents=True)
    (heroic_cfg / "app123.json").write_text(
        json.dumps(
            {
                "app123": {
                    "winePrefix": str(heroic_pfx),
                    "wineVersion": {"name": "Wine-GE-Proton8"},
                }
            }
        ),
        encoding="utf-8",
    )

    # Steam primary + secondary libraryfolders.vdf + unmounted library
    steam_root = home / ".steam" / "steam"
    steamapps = steam_root / "steamapps"
    make_prefix(steamapps / "compatdata" / "420" / "pfx")
    (steamapps / "appmanifest_420.acf").write_text(
        '"AppState"\n{\n  "name" "Sample App"\n}\n', encoding="utf-8"
    )

    secondary_lib = tmp_path / "secondary-steam"
    make_prefix(secondary_lib / "steamapps" / "compatdata" / "999" / "pfx")
    (steamapps / "libraryfolders.vdf").write_text(
        '"libraryfolders"\n{\n'
        f'  "1" {{ "path" "{secondary_lib}" }}\n'
        f'  "2" {{ "path" "{tmp_path}/unmounted" }}\n'
        "}\n",
        encoding="utf-8",
    )

    # PlayOnLinux
    make_prefix(home / ".PlayOnLinux" / "wineprefix" / "pol-app", arch="win32")

    # Custom explicit + extra dir (depth 2)
    custom_explicit = make_prefix(tmp_path / "explicit-custom")
    custom_root = tmp_path / "custom-root"
    make_prefix(custom_root / "group" / "nested-pfx")

    cfg = AppConfig(
        explicit_prefixes=[str(custom_explicit)],
        extra_prefix_dirs=[str(custom_root)],
    )
    results = discover_prefixes(cfg, home=home, env={})

    by_name = {p.name: p for p in results}
    assert "default" in by_name
    assert by_name["default"].source == PrefixSource.DEFAULT
    # Symlink duplicate must NOT produce a second entry
    assert "dup-default" not in by_name
    assert by_name["work"].arch == PrefixArch.WIN32
    assert by_name["Office Suite"].preferred_runner == "soda-9.0"
    assert by_name["bottle-bad"].source == PrefixSource.BOTTLES
    assert by_name["My Lutris App"].preferred_runner == "lutris-ge-8"
    assert by_name[heroic_pfx.name].preferred_runner == "Wine-GE-Proton8"
    assert by_name["Sample App"].source == PrefixSource.STEAM
    assert by_name["Steam 999"].source == PrefixSource.STEAM
    assert by_name["pol-app"].source == PrefixSource.PLAYONLINUX
    assert by_name["explicit-custom"].source == PrefixSource.CUSTOM
    assert by_name["nested-pfx"].source == PrefixSource.CUSTOM

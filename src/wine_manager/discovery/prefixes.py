"""Read-only Wine prefix discovery across standard Linux locations."""

from __future__ import annotations

import json
import logging
import os
import re
from collections.abc import Mapping
from pathlib import Path

import yaml

from wine_manager.models import AppConfig, PrefixArch, PrefixSource, WinePrefix

logger = logging.getLogger(__name__)

_VDF_PATH_RE = re.compile(r'"path"\s+"([^"]+)"')
_ACF_NAME_RE = re.compile(r'"name"\s+"([^"]+)"')
_ARCH_RE = re.compile(r"^#arch=(win64|win32)\s*$", re.IGNORECASE)


def is_valid_prefix(path: Path) -> bool:
    """Return True iff path looks like an initialized Wine prefix."""
    try:
        if not path.is_dir():
            return False
        if not (path / "drive_c").is_dir():
            return False
        return (path / "system.reg").is_file() or (path / "user.reg").is_file()
    except OSError:
        return False


def detect_prefix_arch(path: Path) -> PrefixArch:
    """Detect prefix architecture from system.reg or Program Files layout."""
    system_reg = path / "system.reg"
    try:
        if system_reg.is_file():
            with system_reg.open("r", encoding="utf-8", errors="ignore") as fh:
                for _ in range(25):
                    line = fh.readline()
                    if not line:
                        break
                    match = _ARCH_RE.match(line.strip())
                    if match:
                        return (
                            PrefixArch.WIN64
                            if match.group(1).lower() == "win64"
                            else PrefixArch.WIN32
                        )
    except OSError:
        pass

    try:
        if (path / "drive_c" / "Program Files (x86)").is_dir():
            return PrefixArch.WIN64
        if (path / "drive_c" / "Program Files").is_dir():
            return PrefixArch.WIN32
    except OSError:
        pass
    return PrefixArch.UNKNOWN


def get_steam_roots(home: Path) -> list[Path]:
    """Return existing Steam root directories for the given home."""
    candidates = [
        home / ".steam" / "steam",
        home / ".local" / "share" / "Steam",
        home / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam",
    ]
    roots: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        try:
            if not candidate.is_dir():
                continue
            real = os.path.realpath(candidate)
            if real in seen:
                continue
            seen.add(real)
            roots.append(candidate)
        except OSError:
            continue
    return roots


def parse_steam_library_folders(steam_root: Path) -> list[Path]:
    """Return existing steamapps directories referenced by libraryfolders.vdf."""
    libraries: list[Path] = []
    seen: set[str] = set()

    def _add_steamapps(candidate: Path) -> None:
        try:
            if not candidate.is_dir():
                return
            real = os.path.realpath(candidate)
            if real in seen:
                return
            seen.add(real)
            libraries.append(candidate)
        except OSError:
            return

    default_steamapps = steam_root / "steamapps"
    _add_steamapps(default_steamapps)

    vdf_path = default_steamapps / "libraryfolders.vdf"
    try:
        if vdf_path.is_file():
            content = vdf_path.read_text(encoding="utf-8", errors="ignore")
            for match in _VDF_PATH_RE.finditer(content):
                raw_path = match.group(1).replace("\\\\", "\\")
                _add_steamapps(Path(raw_path) / "steamapps")
    except OSError:
        pass

    return libraries


def _iter_children(directory: Path) -> list[Path]:
    try:
        if not directory.is_dir():
            return []
        return sorted((p for p in directory.iterdir() if p.is_dir()), key=lambda p: p.name.lower())
    except OSError:
        return []


def _parse_arch_hint(raw_arch: object) -> PrefixArch | None:
    if not isinstance(raw_arch, str):
        return None
    lowered = raw_arch.lower()
    if "64" in lowered:
        return PrefixArch.WIN64
    if "32" in lowered:
        return PrefixArch.WIN32
    return None


def _read_bottle_metadata(prefix_path: Path) -> tuple[str | None, PrefixArch | None, str | None]:
    bottle_yml = prefix_path / "bottle.yml"
    try:
        if not bottle_yml.is_file():
            return None, None, None
        data = yaml.safe_load(bottle_yml.read_text(encoding="utf-8", errors="ignore"))
        if not isinstance(data, dict):
            return None, None, None
        name = data.get("Name")
        runner = data.get("Runner")
        arch = _parse_arch_hint(data.get("Arch"))
        return (
            str(name).strip() if isinstance(name, str) and name.strip() else None,
            arch,
            str(runner).strip() if isinstance(runner, str) and runner.strip() else None,
        )
    except Exception:
        return None, None, None


def _read_steam_app_name(steamapps: Path, appid: str) -> str:
    manifest = steamapps / f"appmanifest_{appid}.acf"
    try:
        if manifest.is_file():
            content = manifest.read_text(encoding="utf-8", errors="ignore")
            match = _ACF_NAME_RE.search(content)
            if match:
                return match.group(1).strip()
    except OSError:
        pass
    return f"Steam {appid}"


def _expand_path(raw: str, home: Path) -> Path:
    if raw.startswith("~/"):
        return home / raw[2:]
    if raw == "~":
        return home
    return Path(raw).expanduser()


def discover_prefixes(
    config: AppConfig | None = None,
    *,
    home: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> list[WinePrefix]:
    """Discover valid Wine prefixes for the current user, deduplicated by realpath."""
    home_dir = home if home is not None else Path.home()
    env_map = env if env is not None else os.environ

    found: list[WinePrefix] = []
    seen_realpaths: set[str] = set()

    def _register(
        path: Path,
        source: PrefixSource,
        name: str | None = None,
        arch_hint: PrefixArch | None = None,
        preferred_runner: str | None = None,
    ) -> None:
        if not is_valid_prefix(path):
            return
        try:
            real = os.path.realpath(path)
        except OSError:
            return
        if real in seen_realpaths:
            return
        seen_realpaths.add(real)
        arch = arch_hint or detect_prefix_arch(path)
        display_name = name or path.name or str(path)
        found.append(
            WinePrefix(
                name=display_name,
                path=path.resolve() if path.is_symlink() else path,
                source=source,
                arch=arch,
                preferred_runner=preferred_runner,
            )
        )

    # 1. $WINEPREFIX environment variable
    env_prefix = env_map.get("WINEPREFIX")
    if env_prefix:
        p = _expand_path(env_prefix, home_dir)
        _register(p, PrefixSource.ENV, name=p.name or "env")

    # 2. Default ~/.wine
    _register(home_dir / ".wine", PrefixSource.DEFAULT, name="default")

    # 3. ~/.local/share/wineprefixes/*
    for child in _iter_children(home_dir / ".local" / "share" / "wineprefixes"):
        _register(child, PrefixSource.WINEPREFIXES, name=child.name)

    # 4. Bottles (native & Flatpak)
    bottles_roots = [
        home_dir / ".local" / "share" / "bottles" / "bottles",
        home_dir / ".var" / "app" / "com.usebottles.bottles" / "data" / "bottles" / "bottles",
    ]
    for root in bottles_roots:
        for child in _iter_children(root):
            b_name, b_arch, b_runner = _read_bottle_metadata(child)
            _register(
                child,
                PrefixSource.BOTTLES,
                name=b_name or child.name,
                arch_hint=b_arch,
                preferred_runner=b_runner,
            )

    # 5. Lutris game configs + shallow prefix directories
    lutris_games_dir = home_dir / ".config" / "lutris" / "games"
    try:
        if lutris_games_dir.is_dir():
            for yml_file in sorted(lutris_games_dir.glob("*.yml")):
                try:
                    data = yaml.safe_load(yml_file.read_text(encoding="utf-8", errors="ignore"))
                except Exception:
                    continue
                if not isinstance(data, dict):
                    continue
                game_cfg = data.get("game")
                if not isinstance(game_cfg, dict):
                    continue
                prefix_str = game_cfg.get("prefix")
                if not isinstance(prefix_str, str) or not prefix_str.strip():
                    continue
                wine_cfg = data.get("wine")
                runner_hint = None
                if isinstance(wine_cfg, dict) and isinstance(wine_cfg.get("version"), str):
                    runner_hint = wine_cfg["version"].strip() or None
                game_name = data.get("name")
                prefix_path = _expand_path(prefix_str.strip(), home_dir)
                _register(
                    prefix_path,
                    PrefixSource.LUTRIS,
                    name=str(game_name).strip()
                    if isinstance(game_name, str) and game_name.strip()
                    else prefix_path.name,
                    preferred_runner=runner_hint,
                )
    except OSError:
        pass

    for lutris_root in (home_dir / ".local" / "share" / "lutris" / "prefixes", home_dir / "Games"):
        for child in _iter_children(lutris_root):
            _register(child, PrefixSource.LUTRIS, name=child.name)

    # 6. Heroic (native & Flatpak JSON configs + default prefix dir)
    heroic_cfg_dirs = [
        home_dir / ".config" / "heroic" / "GamesConfig",
        home_dir
        / ".var"
        / "app"
        / "com.heroicgameslauncher.hgl"
        / "config"
        / "heroic"
        / "GamesConfig",
    ]
    for cfg_dir in heroic_cfg_dirs:
        try:
            if not cfg_dir.is_dir():
                continue
            for json_file in sorted(cfg_dir.glob("*.json")):
                try:
                    data = json.loads(json_file.read_text(encoding="utf-8", errors="ignore"))
                except Exception:
                    continue
                if not isinstance(data, dict):
                    continue
                game_key = json_file.stem
                nested = data.get(game_key)
                cfg_obj = nested if isinstance(nested, dict) else data
                prefix_str = cfg_obj.get("winePrefix")
                if not isinstance(prefix_str, str) or not prefix_str.strip():
                    continue
                runner_hint = None
                wv = cfg_obj.get("wineVersion")
                if isinstance(wv, dict) and isinstance(wv.get("name"), str):
                    runner_hint = wv["name"].strip() or None
                prefix_path = _expand_path(prefix_str.strip(), home_dir)
                _register(
                    prefix_path,
                    PrefixSource.HEROIC,
                    name=prefix_path.name or game_key,
                    preferred_runner=runner_hint,
                )
        except OSError:
            pass

    for child in _iter_children(home_dir / "Games" / "Heroic" / "Prefixes" / "default"):
        _register(child, PrefixSource.HEROIC, name=child.name)

    # 7. Steam / Proton (including secondary libraryfolders.vdf drives)
    for steam_root in get_steam_roots(home_dir):
        for steamapps in parse_steam_library_folders(steam_root):
            compatdata = steamapps / "compatdata"
            for app_dir in _iter_children(compatdata):
                pfx = app_dir / "pfx"
                app_name = _read_steam_app_name(steamapps, app_dir.name)
                _register(pfx, PrefixSource.STEAM, name=app_name)

    # 8. PlayOnLinux
    for child in _iter_children(home_dir / ".PlayOnLinux" / "wineprefix"):
        _register(child, PrefixSource.PLAYONLINUX, name=child.name)

    # 9. Custom explicit prefixes and search dirs from config.toml
    if config is not None:
        for raw_explicit in config.explicit_prefixes:
            p = _expand_path(raw_explicit, home_dir)
            _register(p, PrefixSource.CUSTOM, name=p.name)

        for raw_dir in config.extra_prefix_dirs:
            base = _expand_path(raw_dir, home_dir)
            for child in _iter_children(base):
                if is_valid_prefix(child):
                    _register(child, PrefixSource.CUSTOM, name=child.name)
                else:
                    for grandchild in _iter_children(child):
                        _register(grandchild, PrefixSource.CUSTOM, name=grandchild.name)

    def _sort_key(prefix: WinePrefix) -> tuple[int, str, str]:
        priority = 0 if prefix.source in (PrefixSource.ENV, PrefixSource.DEFAULT) else 1
        return (priority, prefix.source.value, prefix.name.lower())

    found.sort(key=_sort_key)
    return found

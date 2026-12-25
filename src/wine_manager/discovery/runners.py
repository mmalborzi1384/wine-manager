"""Wine and Proton runner discovery and compatibility resolution."""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path

from wine_manager.discovery.prefixes import get_steam_roots, parse_steam_library_folders
from wine_manager.models import AppConfig, RunnerKind, WinePrefix, WineRunner


class IncompatibleRunnerError(ValueError):
    """Raised when a runner cannot safely be used with the selected prefix."""


def _is_executable_file(path: Path) -> bool:
    try:
        return path.is_file() and os.access(path, os.X_OK)
    except OSError:
        return False


def _probe_version(binary: Path) -> str | None:
    try:
        proc = subprocess.run(
            [str(binary), "--version"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        output = (proc.stdout or proc.stderr or "").strip().splitlines()
        return output[0].strip() if output else None
    except Exception:
        return None


def _find_proton_wine_binary(proton_dir: Path) -> Path | None:
    for rel in ("files/bin/wine", "dist/bin/wine", "files/bin/wine64", "dist/bin/wine64"):
        candidate = proton_dir / rel
        if _is_executable_file(candidate):
            return candidate
    return None


def _iter_subdirs(directory: Path) -> list[Path]:
    try:
        if not directory.is_dir():
            return []
        return sorted((p for p in directory.iterdir() if p.is_dir()), key=lambda p: p.name.lower())
    except OSError:
        return []


def discover_runners(
    config: AppConfig | None = None,
    *,
    home: Path | None = None,
    path_env: str | None = None,
    probe_version: bool = True,
) -> list[WineRunner]:
    """Discover executable Wine and Proton runners for the current user."""
    home_dir = home if home is not None else Path.home()
    found: list[WineRunner] = []
    seen_realpaths: set[str] = set()

    def _register(
        path: Path,
        *,
        name: str,
        kind: RunnerKind,
        source: str,
        version: str | None = None,
        wine_binary: Path | None = None,
        steam_root: Path | None = None,
        do_probe: bool = False,
    ) -> None:
        if not _is_executable_file(path):
            return
        try:
            real = os.path.realpath(path)
        except OSError:
            return
        if real in seen_realpaths:
            return
        seen_realpaths.add(real)
        resolved_version = version
        if do_probe and probe_version and resolved_version is None:
            resolved_version = _probe_version(path)
        found.append(
            WineRunner(
                name=name,
                path=path,
                kind=kind,
                source=source,
                version=resolved_version,
                wine_binary=wine_binary,
                steam_root=steam_root,
            )
        )

    # 1. System wine / wine64 on PATH
    effective_path = path_env if path_env is not None else os.environ.get("PATH", "")
    for binary_name in ("wine", "wine64"):
        resolved = shutil.which(binary_name, path=effective_path)
        if resolved:
            p = Path(resolved)
            _register(
                p,
                name=f"system {binary_name}",
                kind=RunnerKind.WINE,
                source="system",
                do_probe=True,
            )

    # 2. Lutris runners
    for runner_dir in _iter_subdirs(home_dir / ".local" / "share" / "lutris" / "runners" / "wine"):
        _register(
            runner_dir / "bin" / "wine",
            name=runner_dir.name,
            kind=RunnerKind.WINE,
            source="lutris",
        )

    # 3. Bottles runners (native & Flatpak)
    for bottles_runners in (
        home_dir / ".local" / "share" / "bottles" / "runners",
        home_dir / ".var" / "app" / "com.usebottles.bottles" / "data" / "bottles" / "runners",
    ):
        for runner_dir in _iter_subdirs(bottles_runners):
            _register(
                runner_dir / "bin" / "wine",
                name=runner_dir.name,
                kind=RunnerKind.WINE,
                source="bottles",
            )

    # 4. Heroic runners (native & Flatpak)
    for tools_dir in (
        home_dir / ".config" / "heroic" / "tools",
        home_dir / ".var" / "app" / "com.heroicgameslauncher.hgl" / "config" / "heroic" / "tools",
    ):
        for runner_dir in _iter_subdirs(tools_dir / "wine"):
            _register(
                runner_dir / "bin" / "wine",
                name=runner_dir.name,
                kind=RunnerKind.WINE,
                source="heroic",
            )
        for proton_dir in _iter_subdirs(tools_dir / "proton"):
            wine_bin = _find_proton_wine_binary(proton_dir)
            proton_script = proton_dir / "proton"
            if _is_executable_file(proton_script):
                _register(
                    proton_script,
                    name=proton_dir.name,
                    kind=RunnerKind.PROTON,
                    source="heroic",
                    wine_binary=wine_bin,
                )
            elif wine_bin is not None:
                _register(
                    wine_bin,
                    name=proton_dir.name,
                    kind=RunnerKind.WINE,
                    source="heroic",
                )

    # 5. Steam Proton & compatibilitytools.d (including secondary libraries)
    for steam_root in get_steam_roots(home_dir):
        compat_dirs = [steam_root / "compatibilitytools.d"]
        for steamapps in parse_steam_library_folders(steam_root):
            common = steamapps / "common"
            for subdir in _iter_subdirs(common):
                if subdir.name.lower().startswith("proton"):
                    proton_script = subdir / "proton"
                    wine_bin = _find_proton_wine_binary(subdir)
                    if _is_executable_file(proton_script):
                        _register(
                            proton_script,
                            name=subdir.name,
                            kind=RunnerKind.PROTON,
                            source="steam",
                            wine_binary=wine_bin,
                            steam_root=steam_root,
                        )
                    elif wine_bin is not None:
                        _register(
                            wine_bin,
                            name=subdir.name,
                            kind=RunnerKind.WINE,
                            source="steam",
                            steam_root=steam_root,
                        )

        for compat_dir in compat_dirs:
            for tool_dir in _iter_subdirs(compat_dir):
                proton_script = tool_dir / "proton"
                wine_bin = _find_proton_wine_binary(tool_dir)
                if _is_executable_file(proton_script):
                    _register(
                        proton_script,
                        name=tool_dir.name,
                        kind=RunnerKind.PROTON,
                        source="steam",
                        wine_binary=wine_bin,
                        steam_root=steam_root,
                    )
                elif wine_bin is not None:
                    _register(
                        wine_bin,
                        name=tool_dir.name,
                        kind=RunnerKind.WINE,
                        source="steam",
                        steam_root=steam_root,
                    )

    # 6. User-configured extra_runners
    if config is not None:
        for raw_runner in config.extra_runners:
            p = (
                home_dir / raw_runner[2:]
                if raw_runner.startswith("~/")
                else Path(raw_runner).expanduser()
            )
            is_proton = p.name.lower() == "proton"
            wine_bin = _find_proton_wine_binary(p.parent) if is_proton else None
            _register(
                p,
                name=p.parent.name if is_proton else p.name,
                kind=RunnerKind.PROTON if is_proton else RunnerKind.WINE,
                source="custom",
                wine_binary=wine_bin,
            )

    return found


def _match_runner(query: str, runners: Sequence[WineRunner]) -> WineRunner | None:
    if not query:
        return None
    q_norm = query.strip()
    q_lower = q_norm.lower()

    for r in runners:
        if str(r.path) == q_norm:
            return r
    for r in runners:
        if r.name == q_norm:
            return r
    for r in runners:
        if r.name.lower() == q_lower:
            return r
    for r in runners:
        if q_lower in r.name.lower() or q_lower in str(r.path).lower():
            return r
    return None


def select_default_runner(
    prefix: WinePrefix | None,
    runners: Sequence[WineRunner],
    config: AppConfig | None = None,
) -> WineRunner | None:
    """Choose the default runner for a prefix following the priority order."""
    if not runners:
        return None

    if prefix and prefix.preferred_runner:
        matched = _match_runner(prefix.preferred_runner, runners)
        if matched is not None:
            return matched

    if config and config.default_runner:
        matched = _match_runner(config.default_runner, runners)
        if matched is not None:
            return matched

    for preferred_name in ("system wine", "system wine64"):
        for r in runners:
            if r.source == "system" and r.name == preferred_name:
                return r

    for r in runners:
        if r.kind == RunnerKind.WINE:
            return r

    if prefix is not None:
        for r in runners:
            if r.kind == RunnerKind.PROTON and (
                prefix.path.name == "pfx" or r.wine_binary is not None
            ):
                return r

    return runners[0]


def resolve_effective_runner(
    prefix: WinePrefix,
    runner: WineRunner,
) -> tuple[WineRunner, str | None]:
    """Ensure a Proton script is never pointed at a non-/pfx Wine prefix.

    Returns (effective_runner, optional_warning_note).
    """
    if runner.kind == RunnerKind.WINE:
        return runner, None

    if prefix.path.name == "pfx":
        return runner, None

    if runner.wine_binary is not None and _is_executable_file(runner.wine_binary):
        fallback = WineRunner(
            name=f"{runner.name} (internal wine)",
            path=runner.wine_binary,
            kind=RunnerKind.WINE,
            source=runner.source,
            version=runner.version,
            wine_binary=runner.wine_binary,
            steam_root=runner.steam_root,
        )
        return fallback, "Using Proton's internal wine binary for non-Steam prefix"

    raise IncompatibleRunnerError(
        f"Runner '{runner.name}' is a Proton script which requires a '/pfx' prefix "
        f"(got '{prefix.path}'), and no internal wine binary was found."
    )

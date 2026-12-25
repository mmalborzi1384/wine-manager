"""Recursive .exe discovery with symlink-cycle protection and helper ranking."""

from __future__ import annotations

import fnmatch
import os
import threading
from pathlib import Path

from wine_manager.models import ExecutableEntry

_HELPER_DIR_NAMES = frozenset(
    {
        "_commonredist",
        "redist",
        "redistributables",
        "directx",
        "vcredist",
        "dotnet",
        "installers",
        "__installer",
    }
)

_HELPER_PATTERNS = (
    "unins*.exe",
    "*uninstall*.exe",
    "vcredist*.exe",
    "vc_redist*.exe",
    "dxsetup.exe",
    "directx*.exe",
    "*crashhandler*.exe",
    "*crashreporter*.exe",
    "crashpad_handler.exe",
    "ue4prereqsetup*.exe",
    "ueprereqsetup*.exe",
    "dotnetfx*.exe",
    "ndp*.exe",
    "physx*.exe",
    "openal*.exe",
    "easyanticheat_setup.exe",
    "battleye*.exe",
    "setup_redists*.exe",
    "7z.exe",
    "7za.exe",
)


def is_helper_executable(relative_path: Path) -> bool:
    """Return True if an executable looks like a helper/installer/redistributable."""
    parent_parts = [part.lower() for part in relative_path.parts[:-1]]
    if any(part in _HELPER_DIR_NAMES for part in parent_parts):
        return True
    name_lower = relative_path.name.lower()
    return any(fnmatch.fnmatch(name_lower, pattern) for pattern in _HELPER_PATTERNS)


def scan_executables(
    target: Path,
    *,
    max_depth: int = 6,
    include_helpers: bool = True,
    cancel_event: threading.Event | None = None,
) -> list[ExecutableEntry]:
    """Find .exe files from a direct file path or recursive directory scan."""
    if not target.exists():
        raise FileNotFoundError(f"Path does not exist: {target}")

    if target.is_file():
        if target.suffix.lower() != ".exe":
            raise ValueError(f"Not an .exe file: {target}")
        st = target.stat()
        rel = Path(target.name)
        return [
            ExecutableEntry(
                path=target.resolve(),
                relative_path=rel,
                size_bytes=st.st_size,
                mtime=st.st_mtime,
                depth=0,
                is_helper=is_helper_executable(rel),
            )
        ]

    root = target.resolve()
    visited_dirs: set[tuple[int, int]] = set()
    try:
        root_stat = root.stat()
        visited_dirs.add((root_stat.st_dev, root_stat.st_ino))
    except OSError:
        return []

    results: list[ExecutableEntry] = []
    stack: list[tuple[Path, int]] = [(root, 0)]

    while stack:
        if cancel_event is not None and cancel_event.is_set():
            break

        current_dir, depth = stack.pop()
        try:
            with os.scandir(current_dir) as it:
                for entry in it:
                    if cancel_event is not None and cancel_event.is_set():
                        break
                    try:
                        if entry.is_dir(follow_symlinks=True):
                            if depth >= max_depth:
                                continue
                            if entry.name.lower() == "dosdevices":
                                continue
                            dstat = entry.stat(follow_symlinks=True)
                            key = (dstat.st_dev, dstat.st_ino)
                            if key in visited_dirs:
                                continue
                            visited_dirs.add(key)
                            stack.append((Path(entry.path), depth + 1))
                        elif entry.is_file(follow_symlinks=True) and entry.name.lower().endswith(
                            ".exe"
                        ):
                            fstat = entry.stat(follow_symlinks=True)
                            full_path = Path(entry.path)
                            rel_path = full_path.relative_to(root)
                            helper = is_helper_executable(rel_path)
                            if helper and not include_helpers:
                                continue
                            results.append(
                                ExecutableEntry(
                                    path=full_path,
                                    relative_path=rel_path,
                                    size_bytes=fstat.st_size,
                                    mtime=fstat.st_mtime,
                                    depth=depth,
                                    is_helper=helper,
                                )
                            )
                    except (PermissionError, OSError):
                        continue
        except (PermissionError, OSError):
            continue

    results.sort(
        key=lambda e: (e.is_helper, e.depth, -e.size_bytes, e.relative_path.as_posix().lower())
    )
    return results

"""POSIX-safe Wine/Proton command builder and clipboard integration."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from wine_manager.discovery.runners import resolve_effective_runner
from wine_manager.models import LaunchConfig, RunnerKind, WineRunner

_ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass(frozen=True)
class BuiltCommand:
    """Validated argv, environment overrides, workdir, and POSIX shell string."""

    argv: list[str]
    env_overrides: dict[str, str]
    workdir: Path | None
    shell_command: str
    effective_runner: WineRunner
    warning: str | None = None


def validate_env_key(key: str) -> str:
    """Validate that an environment variable key is a safe POSIX identifier."""
    stripped = key.strip()
    if not _ENV_KEY_RE.match(stripped):
        raise ValueError(f"Invalid environment variable name: {key!r}")
    return stripped


def parse_env_pairs(raw_items: Sequence[str]) -> dict[str, str]:
    """Parse KEY=VALUE strings into a validated dictionary."""
    result: dict[str, str] = {}
    for raw in raw_items:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ValueError(f"Expected KEY=VALUE, got: {raw!r}")
        key, value = line.split("=", 1)
        result[validate_env_key(key)] = value
    return result


def build_launch_command(config: LaunchConfig) -> BuiltCommand:
    """Build a safe argv and shell command for launching an executable."""
    effective_runner, warning = resolve_effective_runner(config.prefix, config.runner)

    env_overrides: dict[str, str] = {}
    if effective_runner.kind == RunnerKind.PROTON:
        compat_data = config.prefix.path.parent
        steam_root = effective_runner.steam_root or (Path.home() / ".steam" / "steam")
        env_overrides["STEAM_COMPAT_CLIENT_INSTALL_PATH"] = str(steam_root)
        env_overrides["STEAM_COMPAT_DATA_PATH"] = str(compat_data)
    else:
        env_overrides["WINEPREFIX"] = str(config.prefix.path)

    for raw_key, value in config.env.items():
        key = validate_env_key(raw_key)
        env_overrides[key] = str(value)

    if effective_runner.kind == RunnerKind.PROTON:
        argv = [str(effective_runner.path), "run", str(config.executable), *config.args]
    else:
        argv = [str(effective_runner.path), str(config.executable), *config.args]

    workdir = (config.workdir or config.executable.parent) if config.use_workdir else None

    env_part = " ".join(f"{k}={shlex.quote(v)}" for k, v in env_overrides.items())
    inv_part = " ".join(shlex.quote(part) for part in argv)
    cmd_part = f"{env_part} {inv_part}" if env_part else inv_part
    shell_command = (
        f"cd {shlex.quote(str(workdir))} && {cmd_part}" if workdir is not None else cmd_part
    )

    return BuiltCommand(
        argv=argv,
        env_overrides=env_overrides,
        workdir=workdir,
        shell_command=shell_command,
        effective_runner=effective_runner,
        warning=warning,
    )


def copy_to_system_clipboard(text: str) -> tuple[bool, str]:
    """Copy text to the system clipboard using wl-copy, xclip, or xsel if available."""
    candidates: list[tuple[str, list[str]]] = []
    if shutil.which("wl-copy"):
        candidates.append(("wl-copy", ["wl-copy"]))
    if shutil.which("xclip"):
        candidates.append(("xclip", ["xclip", "-selection", "clipboard"]))
    if shutil.which("xsel"):
        candidates.append(("xsel", ["xsel", "--clipboard", "--input"]))

    # Prefer Wayland tool when WAYLAND_DISPLAY is active, X11 otherwise.
    if not os.environ.get("WAYLAND_DISPLAY"):
        candidates.sort(key=lambda item: 1 if item[0] == "wl-copy" else 0)

    for label, cmd in candidates:
        try:
            proc = subprocess.run(
                cmd,
                input=text,
                text=True,
                timeout=3,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
            if proc.returncode == 0:
                return True, label
        except Exception:
            continue

    return False, "No system clipboard tool succeeded (used terminal OSC 52)"

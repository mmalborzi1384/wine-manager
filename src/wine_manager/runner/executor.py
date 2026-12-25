"""Foreground and detached process execution for Wine/Proton launches."""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from wine_manager.models import LaunchConfig
from wine_manager.runner.command import BuiltCommand, build_launch_command
from wine_manager.storage.paths import get_logs_dir

_SAFE_STEM_RE = re.compile(r"[^A-Za-z0-9._-]+")


@dataclass(frozen=True)
class DetachedLaunchResult:
    """Metadata returned when a process is launched detached."""

    pid: int
    log_file: Path
    command: BuiltCommand


def _safe_stem(path: Path) -> str:
    stem = _SAFE_STEM_RE.sub("_", path.stem).strip("._-")
    return stem or "app"


def run_foreground(config: LaunchConfig) -> int:
    """Run the launch configuration in the foreground, returning the exit code."""
    built = build_launch_command(config)
    merged_env = os.environ.copy()
    merged_env.update(built.env_overrides)
    proc = subprocess.run(
        built.argv,
        cwd=built.workdir,
        env=merged_env,
        check=False,
    )
    return int(proc.returncode)


def run_detached(
    config: LaunchConfig,
    *,
    logs_dir: Path | None = None,
) -> DetachedLaunchResult:
    """Launch the process detached in a new session, logging output to a file."""
    built = build_launch_command(config)
    target_logs_dir = logs_dir if logs_dir is not None else get_logs_dir()
    target_logs_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    log_file = target_logs_dir / f"{timestamp}-{_safe_stem(config.executable)}.log"

    merged_env = os.environ.copy()
    merged_env.update(built.env_overrides)

    with log_file.open("w", encoding="utf-8") as log_fh:
        log_fh.write(f"# Command: {built.shell_command}\n")
        if built.warning:
            log_fh.write(f"# Note: {built.warning}\n")
        log_fh.flush()
        proc = subprocess.Popen(
            built.argv,
            cwd=built.workdir,
            env=merged_env,
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
        )

    return DetachedLaunchResult(pid=proc.pid, log_file=log_file, command=built)

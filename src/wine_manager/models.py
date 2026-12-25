"""Core data models for wine-manager."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Literal


class PrefixSource(str, Enum):
    """Where a Wine prefix was discovered."""

    ENV = "env"
    DEFAULT = "default"
    WINEPREFIXES = "wineprefixes"
    BOTTLES = "bottles"
    LUTRIS = "lutris"
    HEROIC = "heroic"
    STEAM = "steam"
    PLAYONLINUX = "playonlinux"
    CUSTOM = "custom"


class PrefixArch(str, Enum):
    """Architecture of a Wine prefix."""

    WIN64 = "win64"
    WIN32 = "win32"
    UNKNOWN = "unknown"


class RunnerKind(str, Enum):
    """Invocation style for a discovered runner."""

    WINE = "wine"
    PROTON = "proton"


@dataclass(frozen=True)
class WinePrefix:
    """A discovered, valid Wine prefix."""

    name: str
    path: Path
    source: PrefixSource
    arch: PrefixArch
    preferred_runner: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "path": str(self.path),
            "source": self.source.value,
            "arch": self.arch.value,
            "preferred_runner": self.preferred_runner,
        }


@dataclass(frozen=True)
class WineRunner:
    """A discovered executable Wine or Proton runner."""

    name: str
    path: Path
    kind: RunnerKind
    source: str
    version: str | None = None
    wine_binary: Path | None = None
    steam_root: Path | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "path": str(self.path),
            "kind": self.kind.value,
            "source": self.source,
            "version": self.version,
            "wine_binary": str(self.wine_binary) if self.wine_binary else None,
            "steam_root": str(self.steam_root) if self.steam_root else None,
        }


@dataclass(frozen=True)
class ExecutableEntry:
    """A discovered Windows executable (.exe)."""

    path: Path
    relative_path: Path
    size_bytes: int
    mtime: float
    depth: int
    is_helper: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "relative_path": self.relative_path.as_posix(),
            "size_bytes": self.size_bytes,
            "mtime": self.mtime,
            "depth": self.depth,
            "is_helper": self.is_helper,
        }


@dataclass
class LaunchConfig:
    """Complete launch configuration for running or formatting a Wine command."""

    prefix: WinePrefix
    runner: WineRunner
    executable: Path
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    workdir: Path | None = None
    use_workdir: bool = True


@dataclass
class HistoryEntry:
    """A persisted recent launch record."""

    prefix_path: str
    runner_path: str
    executable_path: str
    args: list[str]
    env: dict[str, str]
    workdir: str
    use_workdir: bool
    last_used: str
    run_count: int = 1

    def dedup_key(self) -> tuple[Any, ...]:
        return (
            self.prefix_path,
            self.runner_path,
            self.executable_path,
            tuple(self.args),
            tuple(sorted(self.env.items())),
            self.workdir,
            self.use_workdir,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "prefix_path": self.prefix_path,
            "runner_path": self.runner_path,
            "executable_path": self.executable_path,
            "args": list(self.args),
            "env": dict(self.env),
            "workdir": self.workdir,
            "use_workdir": self.use_workdir,
            "last_used": self.last_used,
            "run_count": self.run_count,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> HistoryEntry:
        return cls(
            prefix_path=str(data["prefix_path"]),
            runner_path=str(data["runner_path"]),
            executable_path=str(data["executable_path"]),
            args=[str(a) for a in data.get("args", [])],
            env={str(k): str(v) for k, v in dict(data.get("env", {})).items()},
            workdir=str(data.get("workdir", "")),
            use_workdir=bool(data.get("use_workdir", True)),
            last_used=str(data.get("last_used", "")),
            run_count=max(1, int(data.get("run_count", 1))),
        )


@dataclass
class AppConfig:
    """User configuration stored in config.toml."""

    extra_prefix_dirs: list[str] = field(default_factory=list)
    explicit_prefixes: list[str] = field(default_factory=list)
    extra_runners: list[str] = field(default_factory=list)
    default_prefix: str | None = None
    default_runner: str | None = None
    default_max_depth: int = 6
    default_launch_mode: Literal["foreground", "detached"] = "foreground"

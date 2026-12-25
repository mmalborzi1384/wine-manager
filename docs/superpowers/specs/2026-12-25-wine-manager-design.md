# Design Document: `wine-manager`

## 1. Intent & Why
On Linux, users often maintain multiple Wine prefixes across `~/.wine`, custom folders, Bottles, Lutris, Heroic, Steam/Proton, and PlayOnLinux, and run standalone Windows `.exe` files (portable apps, installers, and standalone applications in folders containing multiple `.exe`s). Running an `.exe` with a chosen prefix manually is repetitive and error-prone: locating prefix paths, setting `WINEPREFIX`, choosing the right Wine/Proton runner, `cd`-ing into the `.exe` directory so relative DLLs/assets resolve, and properly quoting shell paths.

`wine-manager` is a clean, general-purpose, open-source-ready Linux CLI + TUI tool for the current user that discovers Wine prefixes and runners, finds `.exe` files (from a direct `.exe` path or recursive directory scan), lets the user configure optional args/env/runner/working directory, and either executes the `.exe` directly or outputs/copies the exact POSIX-safe shell command, while keeping a recent launch history.

## 2. Goals, Non-Goals, and Anti-Goals
### Goals
- General-purpose, public/open-source quality (no game-specific branding or hardcoded usernames/paths).
- Fast, read-only discovery of Wine prefixes and Wine/Proton runners for the current Linux user (`$HOME` + `PATH` + secondary Steam libraries from `libraryfolders.vdf`).
- Accept either a direct `.exe` file path or a directory to scan recursively for `.exe` files.
- Clean, uncluttered TUI (keyboard-first + mouse support) with live filtering, live command preview, and modal launch options (runner, args, env vars, working directory).
- Reproducible POSIX-safe shell command generation (`shlex.quote`), copyable to clipboard or printed to stdout on exit.
- Both interactive foreground execution (terminal handoff via `App.suspend()`) and detached background execution (with log files).
- Recent runs history for quick relaunching.
- Non-interactive CLI subcommands (`prefixes`, `runners`, `scan`, `cmd`, `run`, `history`) with `--json` support for scripting.

### Non-Goals (v1)
- Prefix creation, deletion, or modification (`wineboot`, `winetricks`, DLL/DXVK installation, registry editing).
- Downloading or managing Wine/Proton runner versions.
- Game library features (cover art, playtime tracking, store APIs).
- Cross-user scanning or privilege escalation (`sudo`).
- Steam Linux Runtime (`pressure-vessel`) or `flatpak run` container wrapping in generated commands.

### Anti-Goals
- Never modify Wine prefixes or scanned target directories; only write to `wine-manager`'s own XDG config/state directories.
- Never freeze the TUI on huge directories, permission-denied folders, or symlink loops.
- Never generate broken shell commands for paths containing spaces, quotes, parentheses, or Unicode characters.

## 3. Constraints
- OS: Linux (current user context).
- Runtime: Python 3.10+ (developed/tested on Python 3.12 with `uv`).
- Packaging: Standard `pyproject.toml` with `wine-manager` console script entrypoint, installable via `uv tool install`, `pipx`, or `pip`.
- External dependencies kept lean: `textual`, `click`, `pyyaml`, `tomli-w` (stdlib `tomllib` for reading TOML on 3.11+).

## 4. Approaches Considered
1. **Python 3.12 + Textual + Click (`uv`) — SELECTED**: Ready in current environment without new toolchains; Textual provides rich split-pane TUI, live filtering, modals, `App.suspend()` terminal handoff, mouse+keyboard support, and headless automated testing (`Pilot`); easy distribution via `uv tool` / `pipx`. Trade-off: ~200ms startup and Python runtime dependency.
2. **Go + Bubble Tea — REJECTED**: Single native binary with ~10ms startup, but Go is not installed on the target machine and complex multi-pane forms/modals require more boilerplate.
3. **Node.js + Ink — DROPPED**: Node 18 is aging, Ink is less ergonomic for complex scrollable multi-pane TUIs, and Node is less idiomatic for Linux system utilities.

## 5. Architecture & Resolved Technical Decisions

### 5.1 Prefix Discovery (`discovery/prefixes.py`)
- Valid prefix criterion: directory containing `drive_c/` AND (`system.reg` OR `user.reg`).
- Deduplicate by `os.path.realpath`.
- Built-in sources: `$WINEPREFIX`, `~/.wine`, `~/.local/share/wineprefixes/*`, Bottles (native & Flatpak, parsing `bottle.yml`), Lutris (YAML game configs + shallow prefix dirs), Heroic (native & Flatpak JSON configs + default prefix dir), Steam/Proton (`compatdata/*/pfx` including secondary drives from `libraryfolders.vdf`, parsing `appmanifest_*.acf`), PlayOnLinux, and user-configured `explicit_prefixes` / `extra_prefix_dirs`.
- Extracted metadata: `name`, `path`, `source`, `arch` (`win64` | `win32` | `unknown`), `preferred_runner`.

### 5.2 Runner Discovery & Compatibility (`discovery/runners.py`)
- Discovers system `wine`/`wine64` on `PATH`, Lutris runners, Bottles runners (native & Flatpak), Heroic runners, Steam Proton & `compatibilitytools.d` (including secondary drives from `libraryfolders.vdf`), and `extra_runners` from `config.toml`.
- **Proton safety rule (resolved)**: Valve's `proton` script unconditionally uses `$STEAM_COMPAT_DATA_PATH/pfx`. If a Proton runner is paired with a non-`/pfx` prefix, `wine-manager` automatically resolves to that Proton install's internal `files/bin/wine` (or `dist/bin/wine`) with `WINEPREFIX=<prefix>` and emits a clear note/warning. If no internal wine binary exists, it raises `IncompatibleRunnerError`.
- **Default runner priority (resolved)**: prefix's `preferred_runner` -> `config.default_runner` -> system `wine` (`wine64`) -> first compatible discovered runner. In the TUI, manually selecting a runner pins it until switched back to `Auto`.
- **Host execution (resolved)**: v1 executes runners directly on the host without `flatpak run` or Steam Linux Runtime wrapping.

### 5.3 Executable Discovery (`discovery/executables.py`)
- Direct `.exe` path (case-insensitive) -> immediate single result.
- Directory scan via iterative `os.scandir` with symlink cycle protection (`(st_dev, st_ino)`), skipping Wine's `dosdevices/`, graceful `PermissionError`/`OSError` handling, default `max_depth=6`, and cancellation support.
- Helper `.exe` classification (`unins*`, `vcredist*`, `dxsetup.exe`, `*crashhandler*`, `_CommonRedist/*`, etc.). Sorted non-helpers first, shallower depth, larger size descending. Hidden by default in TUI with `h` toggle.

### 5.4 Command Builder & Execution (`runner/command.py`, `runner/executor.py`)
- POSIX shell-safe quoting via `shlex.quote` and strict env key validation (`^[A-Za-z_][A-Za-z0-9_]*$`).
- Defaults to `cd <workdir> && <ENV> <runner_cmd>` (toggleable/editable).
- Foreground (`App.suspend()` + `subprocess.run`) and detached (`start_new_session=True`, logging to `$XDG_STATE_HOME/wine-manager/logs/`).
- Clipboard copy via Textual OSC 52 plus system clipboard (`wl-copy`, `xclip`, `xsel`) if available.

### 5.5 Config & History (`storage/config.py`, `storage/history.py`)
- `$XDG_CONFIG_HOME/wine-manager/config.toml`
- `$XDG_STATE_HOME/wine-manager/history.json` (up to 50 deduplicated recent launches).

### 5.6 TUI & CLI (`tui/`, `cli.py`)
- Two-tab TUI: **Main** (`1`) and **Recent** (`2`), with modals for Launch Options (`c`), Path Browser (`o`), Add Custom Prefix/Dir (`a`), and Help (`?`).
- `p` ("Print & Exit") closes the TUI and prints the command to an interactive terminal. For piped/scripted stdout (`$(...)`), use `wine-manager cmd ...`.
- CLI subcommands: `tui`, `prefixes`, `runners`, `scan`, `cmd`, `run`, `history` (with `--json` where applicable). Non-subcommand positional arguments route directly to `tui`.

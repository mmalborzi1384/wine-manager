# wine-manager

A fast, read-only, general-purpose **Linux CLI & TUI** that discovers your Wine prefixes and Wine/Proton runners, finds Windows `.exe` files (by direct path or recursive directory scan), and either runs them directly or prints/copies the exact POSIX-safe shell command.

> **Safe by design:** `wine-manager` never modifies your Wine prefixes or scanned folders. It only reads them and writes its own config, history, and detached logs under standard XDG directories.

---

## Table of Contents

- [Features](#features)
- [TUI Preview & Shortcuts](#tui-preview--shortcuts)
- [Installation (With or Without `uv`)](#installation-with-or-without-uv)
- [Usage](#usage)
- [How Discovery & Safety Work](#how-discovery--safety-work)
- [Configuration & XDG Storage](#configuration--xdg-storage)
- [Troubleshooting](#troubleshooting)
- [Project Structure & Development](#project-structure--development)
- [License](#license)

---

## Features

- **Automatic prefix discovery** across `~/.wine`, `$WINEPREFIX`, `~/.local/share/wineprefixes`, Bottles (native & Flatpak), Lutris, Heroic (native & Flatpak), Steam/Proton (including secondary drives from `libraryfolders.vdf`), PlayOnLinux, and custom paths in `config.toml` — deduplicated by `realpath`.
- **Automatic runner discovery** for system `wine`/`wine64`, Lutris, Bottles, Heroic, Steam Proton & `compatibilitytools.d`, and user-configured runners.
- **Proton safety fallback**: Valve's `proton` script always operates on `$STEAM_COMPAT_DATA_PATH/pfx`. If you pair a Proton runner with a standard Wine prefix (not ending in `/pfx`), `wine-manager` automatically falls back to that Proton install's internal `files/bin/wine` binary with `WINEPREFIX=<prefix>` so it never creates an accidental nested `pfx/` inside an existing prefix.
- **Smart `.exe` scanning**: Pass either a single `.exe` file or a directory to scan recursively (non-blocking in the TUI) with symlink-loop protection, `dosdevices/` skipping, graceful permission-error handling, and automatic ranking/hiding of helper executables (`unins*.exe`, `vcredist*`, `dxsetup.exe`, crash handlers, etc.).
- **POSIX-safe command generation**: Quotes every path, argument, and environment variable with `shlex.quote`, validates env var names, and defaults to `cd '<exe_dir>' && ...` so portable Windows apps resolve relative DLLs and assets cleanly.
- **Interactive TUI** (Textual): Live filtering, live command preview, Launch Options modal (runner, args, env vars, working directory), Path/File Browser, custom prefix modal, foreground terminal handoff, detached execution with log files, clipboard copy (`wl-copy` / `xclip` / `xsel` + terminal OSC 52), and Recent launch history.
- **Scriptable CLI**: `prefixes`, `runners`, `scan`, `cmd`, `run`, and `history` subcommands with `--json` output where applicable.

---

## TUI Preview & Shortcuts

```text
┌─ wine-manager ─────────────────────────────────────────────── [1: Main] [2: Recent] ─┐
├─────────────────────────────────┬────────────────────────────────────────────────────┤
│ Wine Prefixes (4/4)             │ Executables — /path/to/AppFolder (3)               │
│ [Filter prefixes...           ] │ [/path/to/AppFolder                    ] [Browse]  │
│ > default        [default] 64   │ [Filter .exe files...        ] [h: +2 hidden]      │
│   Office Suite   [bottles] 64   │ > MainApp.exe  (42.1 MB)                           │
│   Sample App     [steam]   64   │   bin/Tool.exe  (4.2 MB)                           │
│   Legacy32       [custom]  32   │                                                    │
├─────────────────────────────────┴────────────────────────────────────────────────────┤
│ Runner: system wine (wine-10.0) [Auto]                                               │
│ cd '/path/to/AppFolder' && WINEPREFIX='/home/user/.wine' /usr/bin/wine '.../Main.exe'│
│ [Run]  [Detached]  [Copy Cmd]  [Print & Exit]  [Options]  [Add Prefix]               │
└─ q Quit  c Options  o Browse  h Helpers  y Copy  p Print  b Detached  r Rescan  ? ──┘
```

### Keyboard Shortcuts

| Key | Scope | Action |
|-----|-------|--------|
| `1` / `2` | Global | Switch between **Main** and **Recent** tabs |
| `Tab` | Global | Move focus between panes and controls |
| `/` | Global | Focus the filter box in the active pane |
| `↑` / `↓` | List | Move selection |
| `Enter` | Main / Recent | Run selected `.exe` in foreground (suspends TUI, returns on Enter after exit) |
| `b` | Main / Recent | Run detached in background with logs saved to `~/.local/state/wine-manager/logs/` |
| `y` | Main / Recent | Copy POSIX-safe shell command to clipboard (OSC 52 + `wl-copy`/`xclip`/`xsel`) |
| `p` | Main | Exit TUI and print the generated shell command to the terminal |
| `c` | Main | Open **Launch Options** modal (pin runner, edit args, env vars, working directory) |
| `o` | Main | Open **Path / `.exe` Browser** modal |
| `h` | Main | Toggle hidden helper executables (`unins*.exe`, `vcredist*`, etc.) |
| `a` | Main | Open **Add Custom Prefix / Search Directory** modal (saves to `config.toml`) |
| `r` | Main | Rescan prefixes, runners, and executables |
| `e` | Recent | Load the selected history entry back into the Main tab for editing |
| `d` | Recent | Remove the selected entry from launch history |
| `?` / `q` | Global | Show help / Quit |

*(Single-letter shortcuts are inactive while typing inside filter boxes or modal text inputs.)*

---

## Installation (With or Without `uv`)

Requires **Linux** and **Python 3.10+**.

### Method 1: `pipx` (Recommended if you don't have `uv`)

```bash
# Debian / Ubuntu / Zorin / Pop!_OS
sudo apt update && sudo apt install -y pipx
pipx ensurepath
# Re-open your terminal (or run: source ~/.bashrc)

# Install directly from GitHub
pipx install git+https://github.com/mmalborzi1384/wine-manager.git
```

Or from a local clone:

```bash
pipx install .
```

### Method 2: `uv tool`

If `uv` is installed for your user:

```bash
# Install directly from GitHub
uv tool install git+https://github.com/mmalborzi1384/wine-manager.git

# Or from a local clone
uv tool install .
```

If you get `uv: command not found` (common on a second Linux user account, because `uv` installs per-user into `~/.local/bin/uv`):

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
uv tool install git+https://github.com/mmalborzi1384/wine-manager.git
```

### Method 3: Built-in Python `venv` + `pip` (No `uv` or `pipx` needed, PEP 668 safe)

```bash
python3 -m venv "$HOME/.local/share/wine-manager-venv"
"$HOME/.local/share/wine-manager-venv/bin/pip" install --upgrade pip
"$HOME/.local/share/wine-manager-venv/bin/pip" install git+https://github.com/mmalborzi1384/wine-manager.git
mkdir -p "$HOME/.local/bin"
ln -sf "$HOME/.local/share/wine-manager-venv/bin/wine-manager" "$HOME/.local/bin/wine-manager"
```

Make sure `$HOME/.local/bin` is on your `PATH`:

```bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc
source ~/.bashrc
```

### Method 4: System-Wide / Multi-User Install (Best for Multiple Users on One PC)

If you have two or more Linux user accounts on the same machine (for example, a coding user and a gaming/daily user), install `wine-manager` once under `/opt/wine-manager` and symlink it to `/usr/local/bin/wine-manager`. Every user can then run `wine-manager` immediately without installing `uv` or Python packages per account:

```bash
sudo python3 -m venv /opt/wine-manager
sudo /opt/wine-manager/bin/pip install --upgrade pip
sudo /opt/wine-manager/bin/pip install git+https://github.com/mmalborzi1384/wine-manager.git
sudo ln -sf /opt/wine-manager/bin/wine-manager /usr/local/bin/wine-manager
```

To install from a local folder instead of GitHub:

```bash
sudo /opt/wine-manager/bin/pip install /path/to/wine-manager
```

Each user's prefixes, runners, config, and history remain completely isolated in their own `$HOME`.

### Method 5: Development Install

```bash
git clone https://github.com/mmalborzi1384/wine-manager.git
cd wine-manager
uv sync --all-groups
uv run wine-manager
```

---

## Usage

### Interactive TUI

```bash
# Open the TUI (auto-preloads current directory if it contains .exe files)
wine-manager

# Preload a directory to scan recursively for .exe files
wine-manager /path/to/app-folder

# Preload a specific executable
wine-manager "/path/to/My App/launcher.exe"

# Unambiguous explicit subcommand (e.g. if a folder is literally named "run" or "scan")
wine-manager tui ./run
```

### CLI Subcommands

```bash
# List discovered Wine prefixes
wine-manager prefixes
wine-manager prefixes --json

# List discovered Wine and Proton runners
wine-manager runners
wine-manager runners --json

# Scan a directory (or a single .exe file)
wine-manager scan /path/to/app-folder
wine-manager scan /path/to/app-folder --max-depth 4 --include-helpers --json

# Generate a POSIX-safe shell command (great for scripts, aliases, or command substitution)
wine-manager cmd /path/to/app.exe --prefix default
wine-manager cmd /path/to/app.exe --prefix default --runner "system wine" --env WINEDEBUG=-all --arg --windowed
wine-manager cmd /path/to/app.exe --prefix /path/to/prefix --no-cd
wine-manager cmd /path/to/app.exe --prefix default --cwd /custom/workdir

# Execute directly (foreground or detached)
wine-manager run /path/to/app.exe --prefix default
wine-manager run /path/to/app.exe --prefix default --env DXVK_HUD=fps --arg --safe-mode
wine-manager run /path/to/app.exe --prefix default --detached

# Inspect launch history
wine-manager history
wine-manager history --json
```

#### Scripting example with `jq`

```bash
# Run the command generated for a specific prefix directly in bash
eval "$(wine-manager cmd "/path/to/My App/Main.exe" --prefix default)"

# List just the paths of all discovered 64-bit prefixes
wine-manager prefixes --json | jq -r '.[] | select(.arch=="win64") | .path'
```

---

## How Discovery & Safety Work

### Discovered Prefix Sources

A directory is recognized as a valid Wine prefix when it contains a `drive_c/` directory **and** at least one of `system.reg` or `user.reg`. Duplicates are removed by resolving `os.path.realpath`.

| Source | Scanned Locations | Extra Metadata |
|--------|-------------------|----------------|
| `env` | `$WINEPREFIX` | — |
| `default` | `~/.wine` | — |
| `wineprefixes` | `~/.local/share/wineprefixes/*` | — |
| `bottles` | `~/.local/share/bottles/bottles/*` & Flatpak `~/.var/app/com.usebottles.bottles/data/bottles/bottles/*` | `Name`, `Arch`, `Runner` from `bottle.yml` |
| `lutris` | `~/.config/lutris/games/*.yml`, `~/.local/share/lutris/prefixes/*`, `~/Games/*` | `name`, `game.prefix`, `wine.version` |
| `heroic` | `~/.config/heroic/GamesConfig/*.json`, Flatpak Heroic configs, `~/Games/Heroic/Prefixes/default/*` | `winePrefix`, `wineVersion.name` |
| `steam` | `~/.steam/steam`, `~/.local/share/Steam`, Flatpak Steam + secondary drives in `libraryfolders.vdf` (`compatdata/*/pfx`) | App name from `appmanifest_<appid>.acf` |
| `playonlinux` | `~/.PlayOnLinux/wineprefix/*` | — |
| `custom` | `explicit_prefixes` and `extra_prefix_dirs` (up to depth 2) in `config.toml` | — |

Architecture (`win64` / `win32` / `unknown`) is read from `#arch=` in `system.reg`, falling back to checking `drive_c/Program Files (x86)`.

### Discovered Runner Sources & Default Priority

`wine-manager` searches:
1. System `wine` and `wine64` on `PATH` (probed with `--version`, 2s timeout)
2. Lutris (`~/.local/share/lutris/runners/wine/*/bin/wine`)
3. Bottles (native & Flatpak `.../bottles/runners/*/bin/wine`)
4. Heroic (native & Flatpak `.../heroic/tools/wine/*` and `.../proton/*`)
5. Steam (`common/Proton*` across primary & secondary `libraryfolders.vdf` drives, and `compatibilitytools.d/*`)
6. Custom `extra_runners` in `config.toml`

When `--runner` is omitted (or TUI runner is set to `Auto`), selection follows this priority:
1. The prefix's `preferred_runner` (from Bottles / Lutris / Heroic metadata)
2. `default_runner` from `config.toml`
3. System `wine` (then `wine64`)
4. First compatible discovered `wine` runner, then first compatible `proton` runner

### Proton Compatibility Safety

Valve's `proton` script unconditionally uses `$STEAM_COMPAT_DATA_PATH/pfx` as its `WINEPREFIX`. Passing a regular Wine prefix like `~/.wine` would create a brand-new empty prefix at `~/.wine/pfx`. Whenever you pair a Proton runner with a non-`/pfx` prefix, `wine-manager` automatically switches to that Proton install's internal `files/bin/wine` (or `dist/bin/wine`) binary with `WINEPREFIX=<prefix>` and displays a clear note.

### Helper Executable Filtering

When scanning a folder, `wine-manager` flags common helper/redistributable executables (such as `unins*.exe`, `vcredist*.exe`, `vc_redist*.exe`, `dxsetup.exe`, `*crashhandler*.exe`, and anything under `_CommonRedist/`, `Redist/`, `DirectX/`, `__Installer/`) and sorts primary executables first (non-helpers → shallower depth → larger size). Helpers are hidden by default in the TUI (press `h` to toggle) and in `wine-manager scan` (pass `--include-helpers` to include them).

---

## Configuration & XDG Storage

`wine-manager` follows the XDG Base Directory specification:

- **Config:** `~/.config/wine-manager/config.toml` (or `$XDG_CONFIG_HOME/wine-manager/config.toml`)
- **History:** `~/.local/state/wine-manager/history.json` (up to 50 deduplicated launches)
- **Detached logs:** `~/.local/state/wine-manager/logs/<timestamp>-<exe>.log`

Example `config.toml`:

```toml
# Folders to scan 1-2 levels deep for Wine prefixes
extra_prefix_dirs = ["/mnt/data/wine-prefixes"]

# Individual Wine prefix paths
explicit_prefixes = ["/opt/my-prefix"]

# Extra Wine or Proton runner executables
extra_runners = ["/opt/wine-staging/bin/wine"]

# Optional defaults
default_prefix = "default"
default_runner = "system wine"
default_max_depth = 6
default_launch_mode = "foreground" # or "detached"
```

---

## Troubleshooting

### `uv: command not found` (especially on another user account)
`uv` installs into a single user's home directory (`~/.local/bin/uv`), so a second Linux user account won't see it. You have three easy fixes:
1. **Best for multi-user PCs:** Use [Method 4 (System-Wide Install)](#method-4-system-wide--multi-user-install-best-for-multiple-users-on-one-pc) under `/opt/wine-manager` + `/usr/local/bin/wine-manager` — no `uv` needed on any account.
2. **Per-user without `uv`:** Use [Method 1 (`pipx`)](#method-1-pipx-recommended-if-you-dont-have-uv) or [Method 3 (Python `venv`)](#method-3-built-in-python-venv--pip-no-uv-or-pipx-needed-pep-668-safe).
3. **Install `uv` for that user:** Run `curl -LsSf https://astral.sh/uv/install.sh | sh` and restart your terminal.

### `wine-manager: command not found`
Both `pipx` and `uv tool` place executables in `~/.local/bin`. Add it to your `PATH`:

```bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc
source ~/.bashrc
```

### `error: externally-managed-environment` (PEP 668)
Modern Debian/Ubuntu/Zorin systems block global `pip install`. Use `pipx`, `uv tool`, or a `venv` (Methods 1–4 above) instead.

### Clipboard copy (`y`) doesn't paste into other apps
The TUI always sends terminal OSC 52, and also uses a system clipboard helper if installed. Install the one matching your desktop session:
- **Wayland:** `sudo apt install wl-clipboard`
- **X11:** `sudo apt install xclip` (or `xsel`)

### A prefix isn't detected
Verify the directory contains both `drive_c/` and `system.reg` (or `user.reg`). If it lives outside the standard paths, press `a` inside the TUI to add it or add it to `explicit_prefixes` / `extra_prefix_dirs` in `~/.config/wine-manager/config.toml`.

### `Error: wine-manager TUI requires an interactive terminal (TTY)`
When stdout is piped or captured (e.g. `$(wine-manager ...)`), use the non-interactive `cmd` subcommand instead:

```bash
wine-manager cmd /path/to/app.exe --prefix default
```

---

## Project Structure & Development

```text
src/wine_manager/
├── cli.py                 # Click CLI entrypoint, subcommands & path routing
├── models.py              # Dataclasses & enums for prefixes, runners, launches
├── discovery/
│   ├── prefixes.py        # Read-only prefix discovery across Linux launchers
│   ├── runners.py         # Wine/Proton runner discovery & safety fallback
│   └── executables.py     # Recursive .exe scanner & helper ranking
├── runner/
│   ├── command.py         # POSIX-safe command builder, env validation & clipboard
│   └── executor.py        # Foreground & detached process execution
├── storage/
│   ├── paths.py           # XDG directory helpers
│   ├── config.py          # TOML config loader/saver
│   └── history.py         # Deduplicated JSON launch history (max 50)
└── tui/
    ├── app.py             # Textual application (Main & Recent tabs)
    ├── modals.py          # Launch Options, Browser, Add Prefix & Help modals
    └── app.tcss           # Textual stylesheet
tests/                     # Unit, integration, CLI & headless Textual Pilot tests
```

Run tests and linter:

```bash
uv run pytest -v
uv run ruff check src tests
```

---

## License

MIT — see [LICENSE](LICENSE).

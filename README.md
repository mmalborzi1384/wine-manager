# wine-manager

A clean, general-purpose Linux CLI and TUI for discovering Wine prefixes and runners, finding Windows `.exe` files (by direct path or recursive directory scan), and launching them or generating exact POSIX-safe shell commands.

## Features

- **Automatic prefix discovery** for the current user (read-only):
  - `$WINEPREFIX`, `~/.wine`, `~/.local/share/wineprefixes/*`
  - Bottles (native & Flatpak, parsing `bottle.yml`)
  - Lutris (`~/.config/lutris/games/*.yml`, `~/.local/share/lutris/prefixes/*`, `~/Games/*`)
  - Heroic (native & Flatpak `GamesConfig/*.json`, `~/Games/Heroic/Prefixes/default/*`)
  - Steam / Proton (`compatdata/*/pfx`, including secondary drives via `libraryfolders.vdf` and names from `appmanifest_*.acf`)
  - PlayOnLinux (`~/.PlayOnLinux/wineprefix/*`)
  - Custom `explicit_prefixes` and `extra_prefix_dirs` in `config.toml`
- **Automatic runner discovery** (`wine`, `wine64`, Lutris, Bottles, Heroic, Steam Proton & `compatibilitytools.d`, and custom `extra_runners`).
- **Proton safety fallback**: If a Proton script is paired with a non-`/pfx` prefix, `wine-manager` automatically falls back to Proton's internal `files/bin/wine` binary so it never creates an accidental nested `pfx/` inside an existing Wine prefix.
- **Smart `.exe` scanning**: Accepts either a direct `.exe` path or a directory to scan recursively with symlink-loop protection, graceful permission-error handling, and automatic ranking/filtering of helper installers (`unins*.exe`, `vcredist*`, `dxsetup.exe`, crash handlers, etc.).
- **POSIX-safe command generation**: Quotes all paths, arguments, and environment variables with `shlex.quote`, defaults to `cd '<exe_dir>' && ...` so portable apps resolve relative DLLs, and validates env variable identifiers.
- **Interactive TUI** (Textual): Live filtering, live command preview, Launch Options modal (runner, args, env vars, working directory), Path/File Browser, custom prefix modal, foreground terminal handoff, detached execution with log files, clipboard copy (OSC 52 + `wl-copy`/`xclip`/`xsel`), and Recent launch history.
- **Scriptable CLI**: `prefixes`, `runners`, `scan`, `cmd`, `run`, and `history` subcommands with `--json` output where applicable.

## Installation

Using [`uv`](https://docs.astral.sh/uv/):

```bash
uv tool install .
```

Or with `pipx`:

```bash
pipx install .
```

For local development:

```bash
uv sync --all-groups
uv run wine-manager
```

## Usage

### Interactive TUI

```bash
# Launch the TUI
wine-manager

# Preload a directory to scan for .exe files
wine-manager /path/to/app-folder

# Preload a specific executable
wine-manager "/path/to/My App/launcher.exe"

# Unambiguous explicit TUI subcommand (e.g. if a folder is named "run")
wine-manager tui ./run
```

### TUI Keyboard Shortcuts

| Key | Action |
|-----|--------|
| `1` / `2` | Switch between **Main** and **Recent** tabs |
| `Tab` | Move focus between panes and controls |
| `/` | Focus filter input |
| `Enter` | Run selected `.exe` in foreground (returns to TUI after exit) |
| `b` | Run detached in background (logs saved to `~/.local/state/wine-manager/logs/`) |
| `y` | Copy shell command to clipboard |
| `p` | Print shell command to terminal and exit |
| `c` | Open Launch Options modal (runner, args, env vars, working directory) |
| `o` | Open directory / `.exe` browser |
| `h` | Toggle hidden helper executables |
| `a` | Add custom prefix or prefix search directory |
| `r` | Rescan prefixes, runners, and executables |
| `e` / `d` | (Recent tab) Edit in Main / remove from history |
| `?` / `q` | Help / Quit |

### CLI Subcommands

```bash
# Discover prefixes and runners
wine-manager prefixes
wine-manager prefixes --json
wine-manager runners --json

# Scan a directory for .exe files
wine-manager scan /path/to/app-folder
wine-manager scan /path/to/app-folder --max-depth 4 --include-helpers --json

# Generate a POSIX-safe launch command (great for scripts/aliases)
wine-manager cmd /path/to/app.exe --prefix default --env WINEDEBUG=-all --arg --windowed

# Run directly (foreground or detached)
wine-manager run /path/to/app.exe --prefix default
wine-manager run /path/to/app.exe --prefix default --detached

# View launch history
wine-manager history
wine-manager history --json
```

## Configuration & State

`wine-manager` follows the XDG Base Directory specification and never modifies your Wine prefixes or scanned folders:

- Config: `~/.config/wine-manager/config.toml`
- History: `~/.local/state/wine-manager/history.json` (up to 50 deduplicated entries)
- Detached logs: `~/.local/state/wine-manager/logs/`

Example `config.toml`:

```toml
extra_prefix_dirs = ["/mnt/data/wine-prefixes"]
explicit_prefixes = ["/opt/my-prefix"]
extra_runners = ["/opt/wine-staging/bin/wine"]
default_prefix = "default"
default_max_depth = 6
default_launch_mode = "foreground"
```

## License

MIT — see [LICENSE](LICENSE).

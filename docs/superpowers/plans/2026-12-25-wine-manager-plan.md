# `wine-manager` Implementation Plan

See the approved execution plan implemented across tasks 0–8:
- Task 0: Scaffolding, dependencies, design docs, and shared test fixtures
- Task 1: Core models & XDG storage (`config.toml`, `history.json`)
- Task 2: Wine prefix discovery across standard Linux sources + Steam `libraryfolders.vdf`
- Task 3: Wine/Proton runner discovery, default selection & Proton non-`/pfx` safety fallback
- Task 4: Recursive `.exe` discovery, symlink loop protection & helper ranking
- Task 5: POSIX-safe command builder, clipboard integration, foreground & detached executors
- Task 6: Interactive Textual TUI (Main/Recent tabs, modals, live preview, async scanning)
- Task 7: Click CLI with smart path routing, non-TTY guard, and `--json` scripting support
- Task 8: README, linting, full verification suite, and live CLI smoke check

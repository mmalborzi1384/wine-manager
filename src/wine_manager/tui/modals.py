"""Modal dialogs for the wine-manager TUI."""

from __future__ import annotations

import shlex
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, DirectoryTree, Input, Label, Select, Static, Switch, TextArea

from wine_manager.models import WineRunner
from wine_manager.runner.command import parse_env_pairs


@dataclass
class LaunchOptionsResult:
    """User-edited launch options returned by LaunchOptionsModal."""

    pinned_runner: WineRunner | None
    args: list[str]
    env: dict[str, str]
    workdir: str
    use_workdir: bool


class LaunchOptionsModal(ModalScreen[LaunchOptionsResult | None]):
    """Modal for configuring runner, CLI args, env vars, and working directory."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(
        self,
        *,
        runners: Sequence[WineRunner],
        pinned_runner: WineRunner | None,
        args: Sequence[str],
        env: dict[str, str],
        workdir: str,
        use_workdir: bool,
    ) -> None:
        super().__init__()
        self._runners = list(runners)
        self._pinned_runner = pinned_runner
        self._initial_args = " ".join(shlex.quote(a) for a in args) if args else ""
        self._initial_env = "\n".join(f"{k}={v}" for k, v in env.items())
        self._initial_workdir = workdir
        self._initial_use_workdir = use_workdir

    def compose(self) -> ComposeResult:
        options: list[tuple[str, str]] = [("Auto (prefix default)", "__auto__")]
        for idx, runner in enumerate(self._runners):
            suffix = (
                f" ({runner.version})"
                if runner.version
                else f" [{runner.source}/{runner.kind.value}]"
            )
            options.append((f"{runner.name}{suffix}", str(idx)))

        selected_value = "__auto__"
        if self._pinned_runner is not None:
            for idx, runner in enumerate(self._runners):
                if runner.path == self._pinned_runner.path:
                    selected_value = str(idx)
                    break

        with Vertical(classes="modal-dialog"):
            yield Label("Launch Options", classes="modal-title")
            yield Label("Runner", classes="modal-label")
            yield Select(options, value=selected_value, id="runner-select", allow_blank=False)
            yield Label("Arguments (shell-quoted)", classes="modal-label")
            yield Input(
                value=self._initial_args, placeholder="--windowed --lang=en", id="args-input"
            )
            yield Label("Environment Variables (KEY=VALUE, one per line)", classes="modal-label")
            yield TextArea(text=self._initial_env, id="env-textarea")
            yield Label("Working Directory (cd before launch)", classes="modal-label")
            with Horizontal(id="workdir-row"):
                yield Switch(value=self._initial_use_workdir, id="workdir-switch")
                yield Input(
                    value=self._initial_workdir,
                    placeholder="Default: executable's directory",
                    id="workdir-input",
                )
            yield Static("", id="options-error", classes="error-text")
            with Horizontal(classes="modal-buttons"):
                yield Button("Cancel", id="opt-cancel")
                yield Button("Save", variant="primary", id="opt-save")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "opt-cancel":
            self.dismiss(None)
        elif event.button.id == "opt-save":
            self._submit()

    def action_cancel(self) -> None:
        self.dismiss(None)

    def _submit(self) -> None:
        error_widget = self.query_one("#options-error", Static)
        args_raw = self.query_one("#args-input", Input).value.strip()
        try:
            parsed_args = shlex.split(args_raw) if args_raw else []
        except ValueError as exc:
            error_widget.update(f"Invalid arguments: {exc}")
            return

        env_raw = self.query_one("#env-textarea", TextArea).text.splitlines()
        try:
            parsed_env = parse_env_pairs(env_raw)
        except ValueError as exc:
            error_widget.update(f"Invalid env var: {exc}")
            return

        select_val = self.query_one("#runner-select", Select).value
        pinned: WineRunner | None = None
        if isinstance(select_val, str) and select_val != "__auto__":
            try:
                pinned = self._runners[int(select_val)]
            except (ValueError, IndexError):
                pinned = None

        use_workdir = self.query_one("#workdir-switch", Switch).value
        workdir = self.query_one("#workdir-input", Input).value.strip()
        self.dismiss(
            LaunchOptionsResult(
                pinned_runner=pinned,
                args=parsed_args,
                env=parsed_env,
                workdir=workdir,
                use_workdir=use_workdir,
            )
        )


class PathBrowserModal(ModalScreen[Path | None]):
    """Directory and .exe picker modal."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def __init__(self, start_path: Path) -> None:
        super().__init__()
        self._start_path = start_path if start_path.is_dir() else start_path.parent
        if not self._start_path.is_dir():
            self._start_path = Path.home()
        self._current_dir = self._start_path

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal-dialog"):
            yield Label("Select Directory or .exe File", classes="modal-title")
            yield Static(str(self._current_dir), id="browser-current-dir")
            yield DirectoryTree(str(self._start_path), id="browser-tree")
            with Horizontal(classes="modal-buttons"):
                yield Button("Cancel", id="browse-cancel")
                yield Button("Select Directory", variant="primary", id="browse-select-dir")

    def on_directory_tree_directory_selected(self, event: DirectoryTree.DirectorySelected) -> None:
        self._current_dir = event.path
        self.query_one("#browser-current-dir", Static).update(str(event.path))

    def on_directory_tree_file_selected(self, event: DirectoryTree.FileSelected) -> None:
        if event.path.suffix.lower() == ".exe":
            self.dismiss(event.path)
        else:
            self._current_dir = event.path.parent
            self.query_one("#browser-current-dir", Static).update(str(self._current_dir))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "browse-cancel":
            self.dismiss(None)
        elif event.button.id == "browse-select-dir":
            self.dismiss(self._current_dir)

    def action_cancel(self) -> None:
        self.dismiss(None)


class AddPrefixModal(ModalScreen[tuple[str, str] | None]):
    """Modal to add a custom prefix path or search directory to config.toml."""

    BINDINGS = [Binding("escape", "cancel", "Cancel")]

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal-dialog"):
            yield Label("Add Custom Prefix or Search Directory", classes="modal-title")
            yield Label("Mode", classes="modal-label")
            yield Select(
                [
                    ("Explicit prefix directory (contains drive_c)", "explicit"),
                    ("Search directory (contains prefix folders)", "search"),
                ],
                value="explicit",
                allow_blank=False,
                id="prefix-mode-select",
            )
            yield Label("Path", classes="modal-label")
            yield Input(placeholder="/path/to/wine-prefix", id="prefix-path-input")
            yield Static("", id="add-prefix-error", classes="error-text")
            with Horizontal(classes="modal-buttons"):
                yield Button("Cancel", id="add-prefix-cancel")
                yield Button("Add & Rescan", variant="primary", id="add-prefix-save")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "add-prefix-cancel":
            self.dismiss(None)
        elif event.button.id == "add-prefix-save":
            raw_path = self.query_one("#prefix-path-input", Input).value.strip()
            if not raw_path:
                self.query_one("#add-prefix-error", Static).update("Please enter a path.")
                return
            mode = str(self.query_one("#prefix-mode-select", Select).value)
            self.dismiss((mode, raw_path))

    def action_cancel(self) -> None:
        self.dismiss(None)


class HelpModal(ModalScreen[None]):
    """Keyboard shortcut reference modal."""

    BINDINGS = [
        Binding("escape", "close", "Close"),
        Binding("?", "close", "Close"),
        Binding("q", "close", "Close"),
    ]

    def compose(self) -> ComposeResult:
        help_text = (
            "[b]Navigation[/b]\n"
            "  1 / 2      Switch between Main and Recent tabs\n"
            "  Tab        Move focus between panes and controls\n"
            "  /          Focus filter box\n"
            "  ↑ / ↓      Move selection\n\n"
            "[b]Actions (Main Tab)[/b]\n"
            "  Enter      Run selected .exe in foreground (returns here after exit)\n"
            "  b          Run detached in background with log file\n"
            "  y          Copy POSIX-safe shell command to clipboard\n"
            "  p          Print command to terminal and exit\n"
            "  c          Open Launch Options (runner, args, env, workdir)\n"
            "  o          Open Path / .exe Browser\n"
            "  h          Toggle hidden helper executables\n"
            "  a          Add custom prefix or search directory\n"
            "  r          Rescan prefixes, runners, and executables\n\n"
            "[b]Actions (Recent Tab)[/b]\n"
            "  Enter      Relaunch in foreground\n"
            "  b          Relaunch detached\n"
            "  y          Copy command\n"
            "  e          Load entry into Main tab to edit\n"
            "  d          Remove entry from history\n\n"
            "  ?          Show/hide this help    q  Quit"
        )
        with Vertical(classes="modal-dialog"):
            yield Label("wine-manager — Keyboard Shortcuts", classes="modal-title")
            yield Static(help_text)
            with Horizontal(classes="modal-buttons"):
                yield Button("Close", variant="primary", id="help-close")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(None)

    def action_close(self) -> None:
        self.dismiss(None)

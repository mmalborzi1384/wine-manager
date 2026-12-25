"""Main Textual application for wine-manager."""

from __future__ import annotations

import threading
from collections.abc import Mapping
from pathlib import Path

from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import (
    Button,
    Footer,
    Header,
    Input,
    Label,
    ListItem,
    ListView,
    Static,
    TabbedContent,
    TabPane,
)

from wine_manager.discovery.executables import scan_executables
from wine_manager.discovery.prefixes import discover_prefixes
from wine_manager.discovery.runners import (
    IncompatibleRunnerError,
    discover_runners,
    select_default_runner,
)
from wine_manager.models import (
    AppConfig,
    ExecutableEntry,
    HistoryEntry,
    LaunchConfig,
    PrefixArch,
    PrefixSource,
    RunnerKind,
    WinePrefix,
    WineRunner,
)
from wine_manager.runner.command import build_launch_command, copy_to_system_clipboard
from wine_manager.runner.executor import run_detached, run_foreground
from wine_manager.storage.config import load_config, save_config
from wine_manager.storage.history import load_history, record_launch, remove_history_entry
from wine_manager.tui.modals import (
    AddPrefixModal,
    HelpModal,
    LaunchOptionsModal,
    LaunchOptionsResult,
    PathBrowserModal,
)


def _format_size(size_bytes: int) -> str:
    if size_bytes >= 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    if size_bytes >= 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes} B"


class WineManagerApp(App[str | None]):
    """Interactive TUI for discovering Wine prefixes, scanning .exe files, and launching them."""

    TITLE = "wine-manager"
    SUB_TITLE = "Wine Prefix & Executable Launcher"
    CSS_PATH = "app.tcss"

    BINDINGS = [
        Binding("q", "quit_app", "Quit"),
        Binding("1", "show_main", "Main", show=False),
        Binding("2", "show_recent", "Recent", show=False),
        Binding("c", "open_options", "Options"),
        Binding("o", "open_browser", "Browse"),
        Binding("h", "toggle_helpers", "Helpers"),
        Binding("y", "copy_cmd", "Copy"),
        Binding("p", "print_and_exit", "Print"),
        Binding("b", "run_detached", "Detached"),
        Binding("r", "rescan", "Rescan"),
        Binding("a", "add_prefix", "Add Prefix", show=False),
        Binding("e", "edit_recent", "Edit", show=False),
        Binding("d", "delete_recent", "Delete", show=False),
        Binding("/", "focus_filter", "Filter", show=False),
        Binding("?", "show_help", "Help"),
    ]

    def __init__(
        self,
        initial_path: Path | None = None,
        *,
        config: AppConfig | None = None,
        home: Path | None = None,
        env: Mapping[str, str] | None = None,
        path_env: str | None = None,
        probe_runner_versions: bool = True,
    ) -> None:
        super().__init__()
        self._initial_path = initial_path
        self._config = config if config is not None else load_config()
        self._home = home
        self._env = env
        self._path_env = path_env
        self._probe_runner_versions = probe_runner_versions

        self._prefixes: list[WinePrefix] = []
        self._filtered_prefixes: list[WinePrefix] = []
        self._selected_prefix: WinePrefix | None = None

        self._runners: list[WineRunner] = []
        self._pinned_runner: WineRunner | None = None

        self._all_executables: list[ExecutableEntry] = []
        self._filtered_executables: list[ExecutableEntry] = []
        self._selected_executable: ExecutableEntry | None = None
        self._show_helpers = False
        self._scan_cancel: threading.Event | None = None

        self._args: list[str] = []
        self._launch_env: dict[str, str] = {}
        self._custom_workdir: str = ""
        self._use_workdir: bool = True

        self._history: list[HistoryEntry] = []
        self._filtered_history: list[tuple[int, HistoryEntry]] = []

    def compose(self) -> ComposeResult:
        yield Header(show_clock=False)
        with TabbedContent(initial="tab-main", id="tabs"):
            with TabPane("1: Main", id="tab-main"):
                with Horizontal(id="main-split"):
                    with Vertical(id="prefixes-pane"):
                        yield Label("Wine Prefixes (0)", id="prefixes-title", classes="pane-title")
                        yield Input(placeholder="Filter prefixes...", id="prefix-filter")
                        yield ListView(id="prefix-list")
                    with Vertical(id="executables-pane"):
                        yield Label("Executables", id="executables-title", classes="pane-title")
                        with Horizontal(id="path-row"):
                            yield Input(
                                placeholder="Path to .exe file or directory...",
                                id="path-input",
                            )
                            yield Button("Browse", id="browse-btn")
                        with Horizontal(id="exe-filter-row"):
                            yield Input(placeholder="Filter .exe files...", id="exe-filter")
                            yield Static("[h: helpers off]", id="helper-status")
                        yield ListView(id="exe-list")
                with Vertical(id="command-bar"):
                    yield Static("Runner: none", id="runner-status")
                    yield Static(
                        "Select a prefix and executable to preview command.", id="command-preview"
                    )
                    with Horizontal(id="action-row"):
                        yield Button("Run", variant="primary", id="btn-run")
                        yield Button("Detached", id="btn-detached")
                        yield Button("Copy Cmd", id="btn-copy")
                        yield Button("Print & Exit", id="btn-print")
                        yield Button("Options", id="btn-options")
                        yield Button("Add Prefix", id="btn-add-prefix")
            with TabPane("2: Recent", id="tab-recent"):
                with Vertical(id="recent-container"):
                    yield Label("Recent Launches", id="recent-title", classes="pane-title")
                    yield Input(placeholder="Filter history...", id="recent-filter")
                    yield ListView(id="recent-list")
                    with Horizontal(id="recent-actions"):
                        yield Button("Run", variant="primary", id="recent-btn-run")
                        yield Button("Detached", id="recent-btn-detached")
                        yield Button("Copy Cmd", id="recent-btn-copy")
                        yield Button("Edit in Main", id="recent-btn-edit")
                        yield Button("Remove", variant="error", id="recent-btn-delete")
        yield Footer()

    def on_mount(self) -> None:
        self._load_environment()
        self._reload_history()
        if self._initial_path is not None:
            path_input = self.query_one("#path-input", Input)
            path_input.value = str(self._initial_path)
            self._start_scan(self._initial_path)

    def _load_environment(self) -> None:
        self._prefixes = discover_prefixes(self._config, home=self._home, env=self._env)
        self._runners = discover_runners(
            self._config,
            home=self._home,
            path_env=self._path_env,
            probe_version=self._probe_runner_versions,
        )
        self._refresh_prefix_list()
        self._update_command_preview()

    def _active_runner(self) -> WineRunner | None:
        if self._pinned_runner is not None:
            return self._pinned_runner
        return select_default_runner(self._selected_prefix, self._runners, self._config)

    def _build_current_launch_config(self) -> LaunchConfig | None:
        if self._selected_prefix is None or self._selected_executable is None:
            return None
        runner = self._active_runner()
        if runner is None:
            return None
        workdir = Path(self._custom_workdir) if self._custom_workdir else None
        return LaunchConfig(
            prefix=self._selected_prefix,
            runner=runner,
            executable=self._selected_executable.path,
            args=list(self._args),
            env=dict(self._launch_env),
            workdir=workdir,
            use_workdir=self._use_workdir,
        )

    def _refresh_prefix_list(self) -> None:
        query = self.query_one("#prefix-filter", Input).value.strip().lower()
        self._filtered_prefixes = [
            p
            for p in self._prefixes
            if not query
            or query in p.name.lower()
            or query in p.source.value.lower()
            or query in str(p.path).lower()
        ]
        self.query_one("#prefixes-title", Label).update(
            f"Wine Prefixes ({len(self._filtered_prefixes)}/{len(self._prefixes)})"
        )
        lv = self.query_one("#prefix-list", ListView)
        lv.clear()
        for prefix in self._filtered_prefixes:
            arch_label = (
                "64"
                if prefix.arch == PrefixArch.WIN64
                else ("32" if prefix.arch == PrefixArch.WIN32 else "?")
            )
            label = f"{prefix.name}  [{prefix.source.value}] {arch_label}"
            lv.append(ListItem(Label(label)))

        if self._filtered_prefixes:
            target_idx = 0
            if self._selected_prefix is not None:
                for idx, p in enumerate(self._filtered_prefixes):
                    if p.path == self._selected_prefix.path:
                        target_idx = idx
                        break
            self._selected_prefix = self._filtered_prefixes[target_idx]
            lv.index = target_idx
        else:
            self._selected_prefix = None

    def _refresh_exe_list(self) -> None:
        query = self.query_one("#exe-filter", Input).value.strip().lower()
        hidden_helpers = sum(
            1 for e in self._all_executables if e.is_helper and not self._show_helpers
        )
        self._filtered_executables = [
            e
            for e in self._all_executables
            if (self._show_helpers or not e.is_helper)
            and (not query or query in e.relative_path.as_posix().lower())
        ]
        helper_badge = (
            "[h: helpers shown]" if self._show_helpers else f"[h: +{hidden_helpers} hidden]"
        )
        self.query_one("#helper-status", Static).update(helper_badge)

        lv = self.query_one("#exe-list", ListView)
        lv.clear()
        for exe in self._filtered_executables:
            tag = " [helper]" if exe.is_helper else ""
            label = f"{exe.relative_path.as_posix()}  ({_format_size(exe.size_bytes)}){tag}"
            lv.append(ListItem(Label(label)))

        if self._filtered_executables:
            target_idx = 0
            if self._selected_executable is not None:
                for idx, e in enumerate(self._filtered_executables):
                    if e.path == self._selected_executable.path:
                        target_idx = idx
                        break
            self._selected_executable = self._filtered_executables[target_idx]
            lv.index = target_idx
        else:
            self._selected_executable = None
        self._update_command_preview()

    def _update_command_preview(self) -> None:
        runner_status = self.query_one("#runner-status", Static)
        preview = self.query_one("#command-preview", Static)
        runner = self._active_runner()
        mode_tag = "[Pinned]" if self._pinned_runner is not None else "[Auto]"

        if runner is None:
            runner_status.update("Runner: none found")
            preview.update("No Wine/Proton runner detected. Add one in config.toml or Options.")
            return

        cfg = self._build_current_launch_config()
        if cfg is None:
            ver = f" ({runner.version})" if runner.version else ""
            runner_status.update(f"Runner: {runner.name}{ver} {mode_tag}")
            preview.update("Select a prefix and an executable to preview command.")
            return

        try:
            built = build_launch_command(cfg)
            ver = f" ({built.effective_runner.version})" if built.effective_runner.version else ""
            warn = f"  —  Note: {built.warning}" if built.warning else ""
            runner_status.update(f"Runner: {built.effective_runner.name}{ver} {mode_tag}{warn}")
            preview.update(built.shell_command)
        except IncompatibleRunnerError as exc:
            runner_status.update(f"Runner incompatible: {runner.name}")
            preview.update(str(exc))

    def _reload_history(self) -> None:
        self._history = load_history()
        self._refresh_recent_list()

    def _refresh_recent_list(self) -> None:
        query = self.query_one("#recent-filter", Input).value.strip().lower()
        self._filtered_history = []
        lv = self.query_one("#recent-list", ListView)
        lv.clear()
        for idx, entry in enumerate(self._history):
            haystack = f"{entry.executable_path} {entry.prefix_path} {entry.runner_path}".lower()
            if query and query not in haystack:
                continue
            self._filtered_history.append((idx, entry))
            exe_name = Path(entry.executable_path).name
            pfx_name = Path(entry.prefix_path).name
            missing = (
                " [missing]"
                if (
                    not Path(entry.executable_path).exists() or not Path(entry.prefix_path).exists()
                )
                else ""
            )
            lv.append(ListItem(Label(f"{exe_name}  →  {pfx_name}  (x{entry.run_count}){missing}")))

        self.query_one("#recent-title", Label).update(
            f"Recent Launches ({len(self._filtered_history)})"
        )
        if self._filtered_history:
            lv.index = 0

    def _start_scan(self, target: Path) -> None:
        if self._scan_cancel is not None:
            self._scan_cancel.set()
        cancel_event = threading.Event()
        self._scan_cancel = cancel_event
        self.query_one("#executables-title", Label).update(
            f"Executables — scanning {target.name}..."
        )
        self._scan_worker(target, cancel_event)

    @work(thread=True, exclusive=True)
    def _scan_worker(self, target: Path, cancel_event: threading.Event) -> None:
        try:
            entries = scan_executables(
                target,
                max_depth=self._config.default_max_depth,
                include_helpers=True,
                cancel_event=cancel_event,
            )
            error_msg = None
        except Exception as exc:
            entries = []
            error_msg = str(exc)

        if cancel_event.is_set():
            return
        self.call_from_thread(self._on_scan_complete, target, entries, error_msg)

    def _on_scan_complete(
        self,
        target: Path,
        entries: list[ExecutableEntry],
        error_msg: str | None,
    ) -> None:
        title = self.query_one("#executables-title", Label)
        if error_msg:
            title.update("Executables — error")
            self._all_executables = []
            self._refresh_exe_list()
            self.notify(error_msg, severity="error")
            return
        title.update(f"Executables — {target} ({len(entries)})")
        self._all_executables = entries
        self._refresh_exe_list()

    def _launch_config_from_history(self, entry: HistoryEntry) -> LaunchConfig | None:
        pfx_path = Path(entry.prefix_path)
        prefix = next((p for p in self._prefixes if p.path == pfx_path), None)
        if prefix is None:
            prefix = WinePrefix(pfx_path.name, pfx_path, PrefixSource.CUSTOM, PrefixArch.UNKNOWN)

        r_path = Path(entry.runner_path)
        runner = next((r for r in self._runners if r.path == r_path), None)
        if runner is None:
            kind = RunnerKind.PROTON if r_path.name.lower() == "proton" else RunnerKind.WINE
            runner = WineRunner(r_path.name, r_path, kind, "custom")

        return LaunchConfig(
            prefix=prefix,
            runner=runner,
            executable=Path(entry.executable_path),
            args=list(entry.args),
            env=dict(entry.env),
            workdir=Path(entry.workdir) if entry.workdir else None,
            use_workdir=entry.use_workdir,
        )

    def _current_active_launch_config(self) -> LaunchConfig | None:
        tabs = self.query_one("#tabs", TabbedContent)
        if tabs.active == "tab-recent":
            entry = self._selected_history_entry()
            if entry is None:
                return None
            return self._launch_config_from_history(entry[1])
        return self._build_current_launch_config()

    def _selected_history_entry(self) -> tuple[int, HistoryEntry] | None:
        lv = self.query_one("#recent-list", ListView)
        if lv.index is None or not (0 <= lv.index < len(self._filtered_history)):
            return None
        return self._filtered_history[lv.index]

    def _execute_foreground(self, cfg: LaunchConfig) -> None:
        try:
            built = build_launch_command(cfg)
        except Exception as exc:
            self.notify(str(exc), severity="error")
            return

        record_launch(cfg)
        self._reload_history()

        with self.suspend():
            print(f"\nRunning: {built.shell_command}\n")
            if built.warning:
                print(f"Note: {built.warning}\n")
            code = run_foreground(cfg)
            print(f"\nProcess exited with code {code}.")
            try:
                input("Press Enter to return to wine-manager...")
            except EOFError:
                pass

    def _execute_detached(self, cfg: LaunchConfig) -> None:
        try:
            result = run_detached(cfg)
        except Exception as exc:
            self.notify(str(exc), severity="error")
            return
        record_launch(cfg)
        self._reload_history()
        self.notify(f"Launched PID {result.pid} — log: {result.log_file}")

    def _copy_command(self, cfg: LaunchConfig) -> None:
        try:
            built = build_launch_command(cfg)
        except Exception as exc:
            self.notify(str(exc), severity="error")
            return
        self.copy_to_clipboard(built.shell_command)
        ok, method = copy_to_system_clipboard(built.shell_command)
        msg = f"Copied command ({method})" if ok else "Copied command (terminal OSC 52)"
        self.notify(msg)

    # --- Event handlers ---

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "prefix-filter":
            self._refresh_prefix_list()
            self._update_command_preview()
        elif event.input.id == "exe-filter":
            self._refresh_exe_list()
        elif event.input.id == "recent-filter":
            self._refresh_recent_list()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "path-input":
            raw = event.value.strip()
            if raw:
                self._start_scan(Path(raw).expanduser())

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        if event.list_view.id == "prefix-list" and event.list_view.index is not None:
            if 0 <= event.list_view.index < len(self._filtered_prefixes):
                self._selected_prefix = self._filtered_prefixes[event.list_view.index]
                self._update_command_preview()
        elif event.list_view.id == "exe-list" and event.list_view.index is not None:
            if 0 <= event.list_view.index < len(self._filtered_executables):
                self._selected_executable = self._filtered_executables[event.list_view.index]
                self._update_command_preview()

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.list_view.id in ("exe-list", "recent-list"):
            cfg = self._current_active_launch_config()
            if cfg is not None:
                self._execute_foreground(cfg)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "browse-btn":
            self.action_open_browser()
        elif bid in ("btn-run", "recent-btn-run"):
            cfg = self._current_active_launch_config()
            if cfg is not None:
                self._execute_foreground(cfg)
            else:
                self.notify("Select a prefix and executable first.", severity="warning")
        elif bid in ("btn-detached", "recent-btn-detached"):
            self.action_run_detached()
        elif bid in ("btn-copy", "recent-btn-copy"):
            self.action_copy_cmd()
        elif bid == "btn-print":
            self.action_print_and_exit()
        elif bid == "btn-options":
            self.action_open_options()
        elif bid == "btn-add-prefix":
            self.action_add_prefix()
        elif bid == "recent-btn-edit":
            self.action_edit_recent()
        elif bid == "recent-btn-delete":
            self.action_delete_recent()

    # --- Actions ---

    def action_quit_app(self) -> None:
        self.exit(None)

    def action_show_main(self) -> None:
        self.query_one("#tabs", TabbedContent).active = "tab-main"

    def action_show_recent(self) -> None:
        self._reload_history()
        self.query_one("#tabs", TabbedContent).active = "tab-recent"

    def action_focus_filter(self) -> None:
        tabs = self.query_one("#tabs", TabbedContent)
        if tabs.active == "tab-recent":
            self.query_one("#recent-filter", Input).focus()
        elif self.focused is not None and self.focused.id == "prefix-list":
            self.query_one("#prefix-filter", Input).focus()
        else:
            self.query_one("#exe-filter", Input).focus()

    def action_toggle_helpers(self) -> None:
        self._show_helpers = not self._show_helpers
        self._refresh_exe_list()

    def action_rescan(self) -> None:
        self._config = load_config()
        self._load_environment()
        raw = self.query_one("#path-input", Input).value.strip()
        if raw:
            self._start_scan(Path(raw).expanduser())
        self.notify("Rescanned prefixes and runners.")

    def action_copy_cmd(self) -> None:
        cfg = self._current_active_launch_config()
        if cfg is None:
            self.notify("Select a prefix and executable first.", severity="warning")
            return
        self._copy_command(cfg)

    def action_print_and_exit(self) -> None:
        cfg = self._current_active_launch_config()
        if cfg is None:
            self.notify("Select a prefix and executable first.", severity="warning")
            return
        try:
            built = build_launch_command(cfg)
        except Exception as exc:
            self.notify(str(exc), severity="error")
            return
        self.exit(built.shell_command)

    def action_run_detached(self) -> None:
        cfg = self._current_active_launch_config()
        if cfg is None:
            self.notify("Select a prefix and executable first.", severity="warning")
            return
        self._execute_detached(cfg)

    def action_open_options(self) -> None:
        default_wd = self._custom_workdir or (
            str(self._selected_executable.path.parent) if self._selected_executable else ""
        )

        def _on_close(result: LaunchOptionsResult | None) -> None:
            if result is None:
                return
            self._pinned_runner = result.pinned_runner
            self._args = result.args
            self._launch_env = result.env
            self._custom_workdir = result.workdir
            self._use_workdir = result.use_workdir
            self._update_command_preview()

        self.push_screen(
            LaunchOptionsModal(
                runners=self._runners,
                pinned_runner=self._pinned_runner,
                args=self._args,
                env=self._launch_env,
                workdir=default_wd,
                use_workdir=self._use_workdir,
            ),
            _on_close,
        )

    def action_open_browser(self) -> None:
        raw = self.query_one("#path-input", Input).value.strip()
        start = Path(raw).expanduser() if raw else Path.cwd()

        def _on_close(selected: Path | None) -> None:
            if selected is None:
                return
            self.query_one("#path-input", Input).value = str(selected)
            self._start_scan(selected)

        self.push_screen(PathBrowserModal(start), _on_close)

    def action_add_prefix(self) -> None:
        def _on_close(result: tuple[str, str] | None) -> None:
            if result is None:
                return
            mode, raw_path = result
            if mode == "explicit":
                if raw_path not in self._config.explicit_prefixes:
                    self._config.explicit_prefixes.append(raw_path)
            else:
                if raw_path not in self._config.extra_prefix_dirs:
                    self._config.extra_prefix_dirs.append(raw_path)
            save_config(self._config)
            self._load_environment()
            self.notify(f"Saved {raw_path} to config.toml and rescanned.")

        self.push_screen(AddPrefixModal(), _on_close)

    def action_edit_recent(self) -> None:
        if self.query_one("#tabs", TabbedContent).active != "tab-recent":
            return
        selected = self._selected_history_entry()
        if selected is None:
            return
        _, entry = selected
        self._args = list(entry.args)
        self._launch_env = dict(entry.env)
        self._custom_workdir = entry.workdir
        self._use_workdir = entry.use_workdir

        pfx_path = Path(entry.prefix_path)
        for p in self._prefixes:
            if p.path == pfx_path:
                self._selected_prefix = p
                break
        r_path = Path(entry.runner_path)
        self._pinned_runner = next((r for r in self._runners if r.path == r_path), None)

        exe_path = Path(entry.executable_path)
        self.query_one("#path-input", Input).value = str(exe_path)
        self.query_one("#tabs", TabbedContent).active = "tab-main"
        self._refresh_prefix_list()
        if exe_path.exists():
            self._start_scan(exe_path)
        self._update_command_preview()

    def action_delete_recent(self) -> None:
        if self.query_one("#tabs", TabbedContent).active != "tab-recent":
            return
        selected = self._selected_history_entry()
        if selected is None:
            return
        orig_idx, _ = selected
        remove_history_entry(orig_idx)
        self._reload_history()

    def action_show_help(self) -> None:
        self.push_screen(HelpModal())

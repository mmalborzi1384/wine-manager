"""Click CLI entrypoint and smart default routing for wine-manager."""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from pathlib import Path

import click

from wine_manager import __version__
from wine_manager.discovery.executables import scan_executables
from wine_manager.discovery.prefixes import discover_prefixes
from wine_manager.discovery.runners import (
    IncompatibleRunnerError,
    discover_runners,
    select_default_runner,
)
from wine_manager.models import LaunchConfig, WinePrefix, WineRunner
from wine_manager.runner.command import build_launch_command, parse_env_pairs
from wine_manager.runner.executor import run_detached, run_foreground
from wine_manager.storage.config import load_config
from wine_manager.storage.history import load_history, record_launch


def _format_size(size_bytes: int) -> str:
    if size_bytes >= 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    if size_bytes >= 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes} B"


def _resolve_prefix(query: str, prefixes: Sequence[WinePrefix]) -> WinePrefix:
    q = query.strip()
    q_path = Path(q).expanduser()
    for p in prefixes:
        if str(p.path) == q or p.path.resolve() == q_path.resolve():
            return p
    exact_name = [p for p in prefixes if p.name == q]
    if len(exact_name) == 1:
        return exact_name[0]
    if len(exact_name) > 1:
        options = ", ".join(str(p.path) for p in exact_name)
        raise click.ClickException(f"Ambiguous prefix name '{query}'. Matches: {options}")

    lower_name = [p for p in prefixes if p.name.lower() == q.lower()]
    if len(lower_name) == 1:
        return lower_name[0]
    if len(lower_name) > 1:
        options = ", ".join(str(p.path) for p in lower_name)
        raise click.ClickException(f"Ambiguous prefix name '{query}'. Matches: {options}")

    raise click.ClickException(
        f"Prefix '{query}' not found. Run 'wine-manager prefixes' to list discovered prefixes."
    )


def _resolve_runner(
    query: str | None,
    prefix: WinePrefix,
    runners: Sequence[WineRunner],
) -> WineRunner:
    if not runners:
        raise click.ClickException("No Wine or Proton runners found on this system.")

    if query is None:
        selected = select_default_runner(prefix, runners, load_config())
        if selected is None:
            raise click.ClickException("Could not determine a default runner.")
        return selected

    q = query.strip()
    for r in runners:
        if str(r.path) == q:
            return r
    for r in runners:
        if r.name == q or r.name.lower() == q.lower():
            return r
    matches = [
        r for r in runners if q.lower() in r.name.lower() or q.lower() in str(r.path).lower()
    ]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        options = ", ".join(f"{r.name} ({r.path})" for r in matches)
        raise click.ClickException(f"Ambiguous runner '{query}'. Matches: {options}")
    raise click.ClickException(
        f"Runner '{query}' not found. Run 'wine-manager runners' to list discovered runners."
    )


def _build_config_from_cli(
    exe: Path,
    prefix_query: str,
    runner_query: str | None,
    args: Sequence[str],
    env_items: Sequence[str],
    no_cd: bool,
    cwd: Path | None,
) -> LaunchConfig:
    cfg = load_config()
    prefixes = discover_prefixes(cfg)
    runners = discover_runners(cfg)
    prefix = _resolve_prefix(prefix_query, prefixes)
    runner = _resolve_runner(runner_query, prefix, runners)
    try:
        env_map = parse_env_pairs(env_items)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    return LaunchConfig(
        prefix=prefix,
        runner=runner,
        executable=exe.resolve(),
        args=list(args),
        env=env_map,
        workdir=cwd.resolve() if cwd is not None else None,
        use_workdir=not no_cd,
    )


def _detect_default_initial_path() -> Path | None:
    cwd = Path.cwd()
    try:
        for child in cwd.iterdir():
            if child.is_file() and child.suffix.lower() == ".exe":
                return cwd
    except OSError:
        return None
    return None


def launch_tui(initial_path: Path | None = None) -> None:
    """Launch the interactive Textual TUI, guarding against non-TTY sessions."""
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        click.echo(
            "Error: wine-manager TUI requires an interactive terminal (TTY).\n"
            "For scripts or pipes, use non-interactive subcommands such as:\n"
            "  wine-manager prefixes --json\n"
            "  wine-manager scan <dir> --json\n"
            "  wine-manager cmd <exe> --prefix <name-or-path>",
            err=True,
        )
        raise SystemExit(2)

    from wine_manager.tui.app import WineManagerApp

    app = WineManagerApp(initial_path=initial_path)
    result = app.run()
    if result:
        click.echo(result)


class WineManagerGroup(click.Group):
    """Click group that routes unknown first arguments (paths) to the TUI."""

    def resolve_command(
        self,
        ctx: click.Context,
        args: list[str],
    ) -> tuple[str | None, click.Command | None, list[str]]:
        cmd_name = args[0] if args else ""
        if cmd_name in self.commands:
            return super().resolve_command(ctx, args)
        tui_cmd = self.commands.get("tui")
        if tui_cmd is not None:
            return "tui", tui_cmd, args
        return super().resolve_command(ctx, args)


@click.group(
    cls=WineManagerGroup,
    invoke_without_command=True,
    context_settings={"help_option_names": ["-h", "--help"]},
)
@click.version_option(version=__version__, prog_name="wine-manager")
@click.pass_context
def main(ctx: click.Context) -> None:
    """Discover Wine prefixes & runners, scan .exe files, and launch or generate commands."""
    if ctx.invoked_subcommand is None:
        launch_tui(initial_path=_detect_default_initial_path())


@main.command("tui")
@click.argument("path", required=False, type=click.Path(path_type=Path))
def cmd_tui(path: Path | None) -> None:
    """Open the interactive TUI, optionally preloading a file or directory."""
    target = path.expanduser() if path is not None else _detect_default_initial_path()
    launch_tui(initial_path=target)


@main.command("prefixes")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON.")
def cmd_prefixes(as_json: bool) -> None:
    """List discovered Wine prefixes for the current user."""
    prefixes = discover_prefixes(load_config())
    if as_json:
        click.echo(json.dumps([p.to_dict() for p in prefixes], indent=2))
        return
    if not prefixes:
        click.echo("No Wine prefixes found.")
        return
    for p in prefixes:
        runner_hint = f"  (runner: {p.preferred_runner})" if p.preferred_runner else ""
        click.echo(f"{p.name:<24} [{p.source.value:<12}] {p.arch.value:<7} {p.path}{runner_hint}")


@main.command("runners")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON.")
def cmd_runners(as_json: bool) -> None:
    """List discovered Wine and Proton runners."""
    runners = discover_runners(load_config())
    if as_json:
        click.echo(json.dumps([r.to_dict() for r in runners], indent=2))
        return
    if not runners:
        click.echo("No Wine/Proton runners found.")
        return
    for r in runners:
        ver = f" ({r.version})" if r.version else ""
        click.echo(f"{r.name:<28} [{r.source:<8}/{r.kind.value:<6}] {r.path}{ver}")


@main.command("scan")
@click.argument("target", type=click.Path(exists=True, path_type=Path))
@click.option("--max-depth", type=int, default=None, show_default=True, help="Maximum scan depth.")
@click.option(
    "--include-helpers",
    is_flag=True,
    help="Include installers, uninstallers, and redistributables.",
)
@click.option("--json", "as_json", is_flag=True, help="Output as JSON.")
def cmd_scan(target: Path, max_depth: int | None, include_helpers: bool, as_json: bool) -> None:
    """Scan a directory (or single .exe) for Windows executables."""
    cfg = load_config()
    depth = max_depth if max_depth is not None else cfg.default_max_depth
    try:
        entries = scan_executables(target, max_depth=depth, include_helpers=include_helpers)
    except (FileNotFoundError, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc

    if as_json:
        click.echo(json.dumps([e.to_dict() for e in entries], indent=2))
        return
    if not entries:
        click.echo("No executables found.")
        return
    for e in entries:
        tag = " [helper]" if e.is_helper else ""
        click.echo(f"{e.relative_path.as_posix():<48} {_format_size(e.size_bytes):>10}{tag}")


@main.command("cmd")
@click.argument("exe", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--prefix", "-p", "prefix_query", required=True, help="Prefix name or path.")
@click.option("--runner", "-r", "runner_query", default=None, help="Runner name or path.")
@click.option(
    "--arg", "extra_args", multiple=True, help="Extra argument passed to the .exe (repeatable)."
)
@click.option(
    "--env", "env_items", multiple=True, help="Environment variable KEY=VALUE (repeatable)."
)
@click.option("--no-cd", is_flag=True, help="Do not prepend 'cd <workdir> &&'.")
@click.option(
    "--cwd",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    default=None,
    help="Override working directory.",
)
def cmd_build(
    exe: Path,
    prefix_query: str,
    runner_query: str | None,
    extra_args: tuple[str, ...],
    env_items: tuple[str, ...],
    no_cd: bool,
    cwd: Path | None,
) -> None:
    """Print the exact POSIX-safe shell command for launching an .exe."""
    launch_cfg = _build_config_from_cli(
        exe, prefix_query, runner_query, extra_args, env_items, no_cd, cwd
    )
    try:
        built = build_launch_command(launch_cfg)
    except (IncompatibleRunnerError, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc

    if built.warning:
        click.echo(f"Note: {built.warning}", err=True)
    click.echo(built.shell_command)


@main.command("run")
@click.argument("exe", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--prefix", "-p", "prefix_query", required=True, help="Prefix name or path.")
@click.option("--runner", "-r", "runner_query", default=None, help="Runner name or path.")
@click.option(
    "--arg", "extra_args", multiple=True, help="Extra argument passed to the .exe (repeatable)."
)
@click.option(
    "--env", "env_items", multiple=True, help="Environment variable KEY=VALUE (repeatable)."
)
@click.option("--no-cd", is_flag=True, help="Do not change directory before launching.")
@click.option(
    "--cwd",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    default=None,
    help="Override working directory.",
)
@click.option("--detached", is_flag=True, help="Run detached in background with a log file.")
def cmd_run(
    exe: Path,
    prefix_query: str,
    runner_query: str | None,
    extra_args: tuple[str, ...],
    env_items: tuple[str, ...],
    no_cd: bool,
    cwd: Path | None,
    detached: bool,
) -> None:
    """Execute an .exe with the selected Wine prefix and runner."""
    launch_cfg = _build_config_from_cli(
        exe, prefix_query, runner_query, extra_args, env_items, no_cd, cwd
    )
    try:
        if detached:
            result = run_detached(launch_cfg)
            record_launch(launch_cfg)
            if result.command.warning:
                click.echo(f"Note: {result.command.warning}", err=True)
            click.echo(f"Launched detached PID {result.pid} (log: {result.log_file})")
            return

        built = build_launch_command(launch_cfg)
        if built.warning:
            click.echo(f"Note: {built.warning}", err=True)
        record_launch(launch_cfg)
        exit_code = run_foreground(launch_cfg)
    except (IncompatibleRunnerError, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc

    raise SystemExit(exit_code)


@main.command("history")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON.")
def cmd_history(as_json: bool) -> None:
    """Show recent launch history."""
    entries = load_history()
    if as_json:
        click.echo(json.dumps([e.to_dict() for e in entries], indent=2))
        return
    if not entries:
        click.echo("No launch history yet.")
        return
    for e in entries:
        exe_name = Path(e.executable_path).name
        pfx_name = Path(e.prefix_path).name
        click.echo(f"{exe_name:<30} -> {pfx_name:<20} (x{e.run_count})  {e.last_used}")

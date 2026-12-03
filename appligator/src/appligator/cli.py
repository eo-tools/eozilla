#  Copyright (c) 2025-2026 by the Eozilla team and contributors
#  Permissions are hereby granted under the terms of the Apache 2.0 License:
#  https://opensource.org/license/apache-2-0.

from functools import cached_property
from importlib.metadata import entry_points
from types import FunctionType
from typing import TYPE_CHECKING, Annotated, cast

import typer
from typer.core import TyperCommand, TyperGroup
from typer.main import get_command

from gavicore.util.dynimp import load_extension

if TYPE_CHECKING:
    from typer._click import Context

_GENERATOR_GROUP = "eozilla.appligator.generators"
_ROOT_ARGUMENTS = {
    "generate",
    "--help",
    "--install-completion",
    "--show-completion",
}


class _GeneratorGroup(TyperGroup):
    @cached_property
    def _installed_names(self) -> list[str]:
        return sorted({entry.name for entry in entry_points(group=_GENERATOR_GROUP)})

    def list_commands(self, ctx: "Context") -> list[str]:
        return self._installed_names

    def get_command(self, ctx: "Context", cmd_name: str) -> TyperCommand | None:
        # Group help and name completion use metadata-only commands.
        if cmd_name in self._installed_names:
            return TyperCommand(name=cmd_name)
        return None

    def resolve_command(
        self, ctx: "Context", args: list[str]
    ) -> tuple[str | None, TyperCommand | None, list[str]]:
        name, *command_args = args
        try:
            callback = load_extension(
                _GENERATOR_GROUP, name, type=FunctionType, kind="generator"
            )
        except (ValueError, TypeError) as error:
            if ctx.resilient_parsing:
                return None, None, command_args
            raise typer.BadParameter(
                str(error), ctx=ctx, param_hint="GENERATOR"
            ) from error

        app = typer.Typer(add_completion=False)
        app.command(name=name)(callback)
        return name, cast(TyperCommand, get_command(app)), command_args


class _AppligatorGroup(TyperGroup):
    def parse_args(self, ctx: "Context", args: list[str]) -> list[str]:
        if (
            args == ["--version"]
            or (args and args[0] in _ROOT_ARGUMENTS)
            or (not args and ctx.resilient_parsing)
        ):
            return super().parse_args(ctx, args)
        # Existing registry-first invocations select the installed Airflow generator.
        return super().parse_args(ctx, ["generate", "airflow", *args])


cli = typer.Typer(name="appligator", cls=_AppligatorGroup, invoke_without_command=True)
"""The Appligator command-line application."""

cli.add_typer(
    typer.Typer(
        cls=_GeneratorGroup,
        no_args_is_help=True,
        subcommand_metavar="GENERATOR [ARGS]...",
    ),
    name="generate",
    help="Generate artifacts with an installed generator.",
)


@cli.callback()
def main(
    version: Annotated[
        bool, typer.Option("--version", is_eager=True, help="Show version and exit.")
    ] = False,
) -> None:
    """Generate various application formats from your processes.

    Use `generate --help` to list installed generators. Passing a process
    registry directly selects Airflow for compatibility with existing commands.
    """
    if version:
        from appligator import __version__

        typer.echo(__version__)
        raise typer.Exit(0)


if __name__ == "__main__":  # pragma: no cover
    cli()

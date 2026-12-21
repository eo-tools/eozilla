#  Copyright (c) 2025-2026 by the Eozilla team and contributors
#  Permissions are hereby granted under the terms of the Apache 2.0 License:
#  https://opensource.org/license/apache-2-0.

from collections.abc import Callable
from copy import copy
from functools import cached_property
from importlib.metadata import entry_points
from inspect import Parameter, cleandoc, signature
from pathlib import Path
from typing import Annotated, Any, cast, get_args

import typer
from typer.core import TyperCommand, TyperGroup, TyperOption
from typer.main import get_command
from typer.models import OptionInfo, ParameterInfo

from gavicore.util.dynimp import load_extension

from .config import CliInput, ConfigT, GeneratorConfig, load_config
from .generator import Generator

_GENERATOR_GROUP = "eozilla.appligator.generators"
_RESERVED_OPTIONS = {"--config-file", "--version"}
_ROOT_ARGUMENTS = {
    "generate",
    "generator",
    "--help",
    "--install-completion",
    "--show-completion",
}


def _show_version(value: bool) -> bool:
    if value:
        from appligator import __version__

        typer.echo(__version__)
        raise typer.Exit(0)
    return value


def _load_generator(name: str) -> Generator[Any]:
    # The loader checks the exported instance against this abstract class.
    return load_extension(
        _GENERATOR_GROUP,
        name,
        type=Generator,  # type: ignore[type-abstract]
        kind="generator",
    )


def _config_parameters(
    config_type: type[GeneratorConfig],
) -> tuple[list[Parameter], dict[str, Callable[[Any], object]]]:
    parameters = []
    converters = {}
    for name, field in config_type.model_fields.items():
        cli_input = next(
            (item for item in field.metadata if isinstance(item, CliInput)), None
        )
        annotation: object = field.annotation
        if cli_input is not None:
            annotation = cli_input.annotation
            if annotation is None:
                continue
            if cli_input.convert is not None:
                converters[name] = cli_input.convert
        cli_info = next(
            (item for item in field.metadata if isinstance(item, ParameterInfo)),
            typer.Option(help=field.description),
        )
        default_option = f"--{name.replace('_', '-')}"
        if (
            default_option in _RESERVED_OPTIONS
            and isinstance(cli_info, OptionInfo)
            and cli_info.default is ...
            and not cli_info.param_decls
        ):
            cli_info = copy(cli_info)
            option_name = f"generator-{default_option[2:]}"
            declaration = f"--{option_name}"
            if annotation is bool or bool in get_args(annotation):
                declaration += f"/--no-{option_name}"
            cli_info.param_decls = (declaration,)
        parameters.append(
            Parameter(
                name,
                kind=Parameter.KEYWORD_ONLY,
                default=None,
                annotation=Annotated[annotation, cli_info],  # type: ignore[valid-type]
            )
        )
    return parameters, converters


def _generator_callback(generator: Generator[ConfigT]) -> Callable[..., None]:
    generator_parameters, converters = _config_parameters(generator.config_type)

    def callback(
        _registry_spec: Annotated[
            str | None,
            typer.Argument(
                default_factory=lambda: None,
                metavar="PROCESS_REGISTRY_SPEC",
                help="Installed process registry name or a direct reference such as "
                "'my_package.processes:registry'.",
                show_default=False,
            ),
        ],
        *,
        _config_file: Annotated[
            Path | None,
            typer.Option(
                "--config-file",
                help="Path to a YAML configuration file. Explicit command-line, "
                "environment, and prompt values take precedence over file values.",
                exists=True,
                file_okay=True,
                dir_okay=False,
            ),
        ] = None,
        _version: Annotated[
            bool,
            typer.Option(
                "--version",
                callback=_show_version,
                is_eager=True,
                help="Show version and exit.",
            ),
        ] = False,
        _context: typer.Context,
        **options: Any,
    ) -> None:
        if not _registry_spec:
            typer.echo("Error: missing process registry specification.")
            raise typer.Exit(1)

        try:
            registry = generator.resolve_registry(_registry_spec)
        except (ValueError, TypeError) as error:
            raise typer.BadParameter(
                str(error), param_hint="PROCESS_REGISTRY_SPEC"
            ) from error

        overrides = {}
        for param in _context.command.params:
            name = param.name
            # Only consider parameters associated with generator config fields.
            if name is None or name not in options:
                continue
            source = _context.get_parameter_source(name)
            # Explicitly supplied values override YAML; CLI defaults do not.
            # Compare enum member names to avoid importing ParameterSource
            # from Typer's private, vendored Click implementation.
            if source is None or source.name not in {
                "COMMANDLINE",
                "ENVIRONMENT",
                "PROMPT",
            }:
                continue
            value = options[name]
            if value is None:
                continue
            try:
                overrides[name] = (
                    converters[name](value) if name in converters else value
                )
            except (TypeError, ValueError) as error:
                raise typer.BadParameter(
                    str(error), ctx=_context, param=param
                ) from error

        try:
            config = load_config(
                _config_file, generator.config_type, overrides=overrides
            )
        except (ValueError, OSError) as error:
            raise typer.BadParameter(
                str(error), param_hint="--config-file" if _config_file else None
            ) from error
        generator.generate(registry, config)

    # Typer uses this signature to combine common arguments with plugin options.
    callback_signature = signature(callback)
    cli_reference, config_file, version, context, _ = (
        callback_signature.parameters.values()
    )
    callback.__signature__ = callback_signature.replace(  # type: ignore[attr-defined]
        parameters=[
            cli_reference,
            *generator_parameters,
            config_file,
            version,
            context,
        ],
    )
    return callback


# TyperGroup hooks accept Typer's private base context type, not its public
# Context subclass. Use Any for these overrides to avoid private imports.
class _GeneratorGroup(TyperGroup):
    @cached_property
    def _installed_names(self) -> list[str]:
        return sorted({entry.name for entry in entry_points(group=_GENERATOR_GROUP)})

    def list_commands(self, ctx: Any) -> list[str]:
        return self._installed_names

    def get_command(self, ctx: Any, cmd_name: str) -> TyperCommand | None:
        if cmd_name not in self._installed_names:
            return None
        if ctx.resilient_parsing:
            return TyperCommand(name=cmd_name)

        try:
            generator = _load_generator(cmd_name)
        except (ValueError, TypeError):
            return TyperCommand(name=cmd_name)

        summary = cleandoc(type(generator).__doc__ or "").partition("\n")[0]
        return TyperCommand(name=cmd_name, short_help=summary)

    def resolve_command(
        self, ctx: Any, args: list[str]
    ) -> tuple[str | None, TyperCommand | None, list[str]]:
        name, *command_args = args
        try:
            generator = _load_generator(name)
        except (ValueError, TypeError) as error:
            if ctx.resilient_parsing:
                return None, None, command_args
            raise typer.BadParameter(
                str(error), ctx=ctx, param_hint="GENERATOR"
            ) from error

        app = typer.Typer(add_completion=False)
        app.command(name=name, help=type(generator).__doc__)(
            _generator_callback(generator)
        )
        command = cast(TyperCommand, get_command(app))
        for param in command.params:
            if (
                not isinstance(param, TyperOption)
                or param.name not in generator.config_type.model_fields
            ):
                continue
            reserved = _RESERVED_OPTIONS.intersection(
                (*param.opts, *param.secondary_opts)
            )
            if reserved:
                if ctx.resilient_parsing:
                    return None, None, command_args
                raise typer.BadParameter(
                    f"Option {min(reserved)} is reserved by Appligator. "
                    f"Choose a different option for the {param.name!r} field.",
                    ctx=ctx,
                    param_hint="GENERATOR",
                )
        return name, command, command_args


class _AppligatorGroup(TyperGroup):
    def parse_args(self, ctx: Any, args: list[str]) -> list[str]:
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

_generator_cli = typer.Typer(
    cls=_GeneratorGroup,
    no_args_is_help=True,
    subcommand_metavar="GENERATOR [ARGS]...",
    help="Generate artifacts with an installed generator.",
)
cli.add_typer(_generator_cli, name="generate")
cli.add_typer(_generator_cli, name="generator", hidden=True)


@cli.callback()
def main(
    version: Annotated[
        bool, typer.Option("--version", is_eager=True, help="Show version and exit.")
    ] = False,
) -> None:
    """Generate various application formats from your processes.

    Use `generator --help` or `generate --help` to list installed generators.
    Passing a process registry directly selects Airflow for compatibility with
    existing commands.
    """
    _show_version(version)


if __name__ == "__main__":  # pragma: no cover
    cli()

#  Copyright (c) 2025-2026 by the Eozilla team and contributors
#  Permissions are hereby granted under the terms of the Apache 2.0 License:
#  https://opensource.org/license/apache-2-0.

import sys
import warnings
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Final, Iterator, Optional, TextIO, Literal, Optional

import typer.core

from cuiman.warnings import SecretStoreFallbackWarning
from gavicore.util.cli.group import AliasedGroup
from gavicore.util.cli.parameters import (
    DOT_PATH_OPTION,
    PROCESS_ID_ARGUMENT,
    REQUEST_FILE_OPTION,
    REQUEST_INPUT_OPTION,
    REQUEST_SUBSCRIBER_OPTION,
)

from .output import OutputFormat

if TYPE_CHECKING:
    from pathlib import Path

    from cuiman.api.config import ClientConfig

DEFAULT_NAME = "cuiman"

DEFAULT_SUMMARY = """The `{name}` tool is a shell client for any web services 
compliant with OGC API - Processes, Part 1: Core Standard.
"""

DEFAULT_HELP = """{summary}

`{name}` can be used to get the available processes, get process 
details, execute processes, and manage the jobs originating from the latter. It 
herewith resembles the core functionality of the OGC API - Processes, Part 1.
For details see https://ogcapi.ogc.org/processes/.

You can use shorter command name aliases, e.g., use command name `vr`
for `validate-request`, or `lp` for `list-processes`.

The tool's exit codes are as follows:

* `0` - normal exit
* `1` - user errors, argument errors
* `2` - remote API errors 
* `3` - local network transport errors

If the `--traceback` flag is set, the original Python exception traceback
will be shown and the exit code will always be `1`. 
Otherwise, only the error message is shown. 
"""

DEFAULT_OUTPUT_FORMAT: Final = OutputFormat.yaml

CONFIG_OPTION = typer.Option(
    "--config",
    "-c",
    help="Client configuration file.",
    metavar="PATH",
)

DEBUG_OPTION = typer.Option(
    "--debug",
    "-d",
    help="Output debugging information to the browser's dev console.",
)

FORMAT_OPTION = typer.Option(
    ...,
    "--format",
    "-f",
    show_choices=True,
    help="Output format.",
    # metavar="FORMAT",
)

JOB_ID_ARGUMENT = typer.Argument(
    help="Job identifier.",
)

CONTENT_PATH_OPTION = typer.Option(
    ...,
    "--path",
    "-p",
    help="Local path to EOAP to submit.",
    exists=True,
    file_okay=True,
    dir_okay=False,
    readable=True,
    resolve_path=True,
)

ENCODING_LITERALS = Literal[
    "application/cwl", "application/cwl+json", "application/cwl+yaml"
]

ENCODING_OPTION = typer.Option(
    ..., "--encoding", help="Encoding of EOAP to submit.", show_choices=True
)

WORKFLOW_ENTRYPOINT_OPTION = typer.Option(
    ...,
    "--workflow-entrypoint",
    "-w",
    help="Point to the workflow identifier for deploying a CWL containing multiple workflow definitions.",
)


# noinspection PyShadowingBuiltins
def new_cli(
    name: str = DEFAULT_NAME,
    help: str | None = None,
    summary: str | None = None,
    version: str | None = None,
    config_type: type["ClientConfig"] | None = None,
) -> typer.Typer:
    """
    Create a server CLI instance for the given, optional name and help text.

    Args:
        name: The name of the CLI application. Defaults to `cuiman`.
        help: Optional CLI application help text. If not provided, the default
            `cuiman` help text will be used.
        summary: A one-sentence human-readable description of the tool that
            will be used by the default help text. Hence, used only,
            if `help` is not provided. Should end with a dot '.'.
        version: Optional version string. If not provided, the
            `cuiman` version will be used.
        config_type: Application settings class. It supplies the CLI's schema,
            defaults, environment namespace, and default profile location.
            If omitted, `ClientConfig` is loaded when a command needs it.
    Return:
        a `typer.Typer` instance
    """
    t = typer.Typer(
        name=name,
        cls=AliasedGroup,
        help=(
            help
            or DEFAULT_HELP.format(
                name=name,
                summary=(summary or DEFAULT_SUMMARY.format(name=name)),
            )
        ),
        invoke_without_command=True,
        context_settings={},
        rich_markup_mode="rich",
        # no_args_is_help=True,  # check: it shows empty error msg
    )

    @t.callback()
    def main(
        ctx: typer.Context,
        version_: Annotated[
            bool, typer.Option("--version", help="Show version and exit.")
        ] = False,
        traceback: Annotated[
            bool,
            typer.Option(
                "--traceback", "--tb", help="Show server exception traceback, if any."
            ),
        ] = False,
        # add global options here...
        # verbose: bool = typer.Option(False, "--verbose", "-v",
        #                              help="Verbose output"),
    ):
        if version_:
            from cuiman import __version__ as default_version

            if version:
                typer.echo(f"{name} {version} ({DEFAULT_NAME} {default_version})")
            else:
                typer.echo(default_version)
            return

        ctx.with_resource(_format_secret_store_warnings())

        def get_client(config_path: str | None):
            # defer importing
            from cuiman import Client
            from cuiman.api.auth.secret_store import SecretStoreError

            from .config import get_config

            try:
                config = get_config(
                    config_path,
                    config_type=_get_config_type(config_type),
                    cli_name=name,
                )
            except (SecretStoreError, ValueError) as exc:
                typer.echo(str(exc), err=True)
                raise typer.Exit(code=1) from exc
            # "pragma: no cover" is here because coverage reports
            # the next line as uncovered, but that's definitely no true.
            return Client(config=config)  # pragma: no cover

        ctx.ensure_object(dict)
        # ONLY set context values if they haven't already been set,
        # for example, by a test
        for k, v in dict(
            get_client=get_client,
            traceback=traceback,
            cli_name=name,
            # add global options here...
            # verbose=verbose,
        ).items():
            if k not in ctx.obj:
                ctx.obj[k] = v

    @t.command()
    def configure(
        api_url: Annotated[
            str | None,
            typer.Option(
                "--api-url",
                help="The URL of a service complying to the OGC API - Processes.",
            ),
        ] = None,
        auth_type: Annotated[
            str | None,
            typer.Option(
                "--auth-type",
                "-a",
                help="The authorisation method for the API "
                "(none|basic|token|login|oauth2|oidc|api-key).",
            ),
        ] = None,
        login_url: Annotated[
            str | None,
            typer.Option(
                "--login-url",
                help="The proprietary login endpoint URL.",
            ),
        ] = None,
        token_url: Annotated[
            str | None,
            typer.Option(
                "--token-url",
                help="The OAuth2 token endpoint URL.",
            ),
        ] = None,
        grant_type: Annotated[
            str | None,
            typer.Option(
                "--grant-type",
                help="The OAuth2 grant type (password|client_credentials).",
            ),
        ] = None,
        client_id: Annotated[
            str | None,
            typer.Option(
                "--client-id",
                help="OAuth2 or OIDC client ID.",
            ),
        ] = None,
        issuer_url: Annotated[
            str | None,
            typer.Option(
                "--issuer-url",
                help="The OpenID Connect issuer URL.",
            ),
        ] = None,
        scopes: Annotated[
            list[str] | None,
            typer.Option(
                "--scope",
                help="An OpenID Connect resource scope; repeat for multiple scopes.",
            ),
        ] = None,
        access_token_header: Annotated[
            str | None,
            typer.Option(
                "--access-token-header",
                help="Custom header for static/proprietary tokens; empty means Bearer.",
            ),
        ] = None,
        api_key_header: Annotated[
            str | None,
            typer.Option(
                "--api-key-header", help="Header used for API-key authentication."
            ),
        ] = None,
        config_file: Annotated[str | None, CONFIG_OPTION] = None,
    ):
        """Configure the client tool.

        Prompts require an interactive terminal. In notebook shell commands or
        other noninteractive environments, supply all configuration options.
        """
        from .config import configure_client_with_prompt

        try:
            config_path = configure_client_with_prompt(
                config_path=config_file,
                config_type=_get_config_type(config_type),
                interactive=sys.stdin.isatty(),
                api_url=api_url,
                auth_type=auth_type,
                login_url=login_url,
                token_url=token_url,
                grant_type=grant_type,
                client_id=client_id,
                issuer_url=issuer_url,
                scopes=scopes,
                access_token_header=access_token_header,
                api_key_header=api_key_header,
            )
        except ValueError as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(code=1) from exc
        typer.echo(f"Client configuration written to {config_path}")
        _offer_login_after_config(config_path, config_type=config_type, cli_name=name)

    @t.command()
    def login(
        config_file: Annotated[str | None, CONFIG_OPTION] = None,
        no_browser: Annotated[
            bool,
            typer.Option(
                "--no-browser",
                help="Print the OIDC authorization URL instead of opening a browser.",
            ),
        ] = False,
        force: Annotated[
            bool,
            typer.Option("--force", help="Sign in again, allowing credential prompts."),
        ] = False,
        no_input: Annotated[
            bool,
            typer.Option(
                "--no-input",
                help="Never prompt or open a browser; use supplied credentials.",
            ),
        ] = False,
    ):
        """Reuse or obtain credentials and save them in the OS keyring."""
        from .client import handle_auth_errors
        from .config import login_client_with_prompt

        with handle_auth_errors(name):
            login_client_with_prompt(
                config_file,
                config_type=_get_config_type(config_type),
                no_browser=no_browser,
                force=force,
                interactive=not no_input,
            )

    @t.command()
    def logout(
        config_file: Annotated[str | None, CONFIG_OPTION] = None,
    ):
        """Remove the locally stored credentials for this configuration."""
        from .client import handle_auth_errors
        from .config import logout_client

        with handle_auth_errors(name):
            logout_client(config_file, config_type=_get_config_type(config_type))

    @t.command()
    def generate_client(
        ctx: typer.Context,
        name: Annotated[
            str,
            typer.Argument(
                help="Service name used for generated module and class names.",
            ),
        ],
        output_dir: Annotated[
            str,
            typer.Option(
                "--output-dir",
                "-o",
                help="Directory where generated modules will be written.",
            ),
        ] = ".",
        config_file: Annotated[Optional[str], CONFIG_OPTION] = None,
    ):
        """Generate the Python code for service-specific, higher-level client functions.

        The command generates classes for both sync and async clients, which
        have methods that directly represent the processes of the currently configured
        processing service.
        """
        from cuiman.api.service_client import (
            fetch_process_descriptions,
            write_service_client_modules,
        )

        from .client import use_client

        with use_client(ctx, config_file) as client:
            process_descriptions = fetch_process_descriptions(client)

        paths = write_service_client_modules(name, process_descriptions, output_dir)
        typer.echo(f"Generated sync client:  {paths['sync']}")
        typer.echo(f"Generated async client: {paths['async']}")

    @t.command()
    def list_processes(
        ctx: typer.Context,
        config_file: Annotated[Optional[str], CONFIG_OPTION] = None,
        output_format: Annotated[OutputFormat, FORMAT_OPTION] = DEFAULT_OUTPUT_FORMAT,
    ):
        """List available processes."""
        from .client import use_client
        from .output import get_renderer, output

        with use_client(ctx, config_file) as client:
            process_list = client.get_processes()
        output(get_renderer(output_format).render_process_list(process_list))

    @t.command()
    def get_process(
        ctx: typer.Context,
        process_id: Annotated[str, PROCESS_ID_ARGUMENT],
        config_file: Annotated[Optional[str], CONFIG_OPTION] = None,
        output_format: Annotated[OutputFormat, FORMAT_OPTION] = DEFAULT_OUTPUT_FORMAT,
    ):
        """Get process details."""
        from .client import use_client
        from .output import get_renderer, output

        with use_client(ctx, config_file) as client:
            process_description = client.get_process(process_id)
        output(
            get_renderer(output_format).render_process_description(process_description)
        )

    @t.command()
    def create_request(
        ctx: typer.Context,
        process_id: Annotated[Optional[str], PROCESS_ID_ARGUMENT] = None,
        dotpath: Annotated[bool, DOT_PATH_OPTION] = False,
        config_file: Annotated[Optional[str], CONFIG_OPTION] = None,
        output_format: Annotated[OutputFormat, FORMAT_OPTION] = DEFAULT_OUTPUT_FORMAT,
    ):
        """
        Create an execution request (template) for a given process.

        The generated template comprises generated default values for all inputs.
        Note that they might not necessarily be valid.
        The generated template request may serve as a starting point for the actual,
        valid execution request.
        """
        from .client import use_client
        from .output import get_renderer, output

        with use_client(ctx, config_file) as client:
            request = client.create_execution_request(process_id, dotpath=dotpath)

        output(get_renderer(output_format).render_execution_request_valid(request))

    @t.command()
    def validate_request(
        process_id: Annotated[Optional[str], PROCESS_ID_ARGUMENT] = None,
        dotpath: Annotated[bool, DOT_PATH_OPTION] = False,
        request_inputs: Annotated[Optional[list[str]], REQUEST_INPUT_OPTION] = None,
        request_file: Annotated[Optional[str], REQUEST_FILE_OPTION] = None,
        output_format: Annotated[OutputFormat, FORMAT_OPTION] = DEFAULT_OUTPUT_FORMAT,
    ):
        """
        Validate a process execution request.

        The execution request to be validated may be read from a file given
        by `--request`, or from `stdin`, or from the `process_id` argument
        with zero, one, or more `--input` (or `-i`) options.

        The `process_id` argument and any given `--input` options will override
        settings with the same name found in the given request file or `stdin`, if any.
        """
        from gavicore.util.request import ExecutionRequest

        from .output import get_renderer, output

        request = ExecutionRequest.create(
            process_id=process_id,
            dotpath=dotpath,
            inputs=request_inputs,
            request_path=request_file,
        )
        output(get_renderer(output_format).render_execution_request_valid(request))

    @t.command()
    def execute_process(
        ctx: typer.Context,
        process_id: Annotated[Optional[str], PROCESS_ID_ARGUMENT] = None,
        dotpath: Annotated[bool, DOT_PATH_OPTION] = False,
        request_inputs: Annotated[Optional[list[str]], REQUEST_INPUT_OPTION] = None,
        request_subscribers: Annotated[
            Optional[list[str]], REQUEST_SUBSCRIBER_OPTION
        ] = None,
        request_file: Annotated[Optional[str], REQUEST_FILE_OPTION] = None,
        config_file: Annotated[Optional[str], CONFIG_OPTION] = None,
        output_format: Annotated[OutputFormat, FORMAT_OPTION] = DEFAULT_OUTPUT_FORMAT,
    ):
        """
        Execute a process in asynchronous mode.

        The execution request to be submitted may be read from a file given
        by `--request`, or from `stdin`, or from the `process_id` argument
        with zero, one, or more `--input` (or `-i`) options.

        The `process_id` argument and any given `--input` options will override
        settings with same name found in the given request file or `stdin`, if any.
        """
        from gavicore.util.request import ExecutionRequest

        from .client import use_client
        from .output import get_renderer, output

        request = ExecutionRequest.create(
            process_id=process_id,
            dotpath=dotpath,
            inputs=request_inputs,
            subscribers=request_subscribers,
            request_path=request_file,
        )
        with use_client(ctx, config_file) as client:
            job = client.execute_process(
                process_id=request.process_id, request=request.to_process_request()
            )
        output(get_renderer(output_format).render_job_info(job))

    @t.command()
    def list_jobs(
        ctx: typer.Context,
        config_file: Annotated[Optional[str], CONFIG_OPTION] = None,
        output_format: Annotated[OutputFormat, FORMAT_OPTION] = DEFAULT_OUTPUT_FORMAT,
    ):
        """List all jobs."""
        from .client import use_client
        from .output import get_renderer, output

        with use_client(ctx, config_file) as client:
            job_list = client.get_jobs()
        output(get_renderer(output_format).render_job_list(job_list))

    @t.command()
    def get_job(
        ctx: typer.Context,
        job_id: Annotated[str, JOB_ID_ARGUMENT],
        config_file: Annotated[Optional[str], CONFIG_OPTION] = None,
        output_format: Annotated[OutputFormat, FORMAT_OPTION] = DEFAULT_OUTPUT_FORMAT,
    ):
        """Get job details."""
        from .client import use_client
        from .output import get_renderer, output

        with use_client(ctx, config_file) as client:
            job = client.get_job(job_id)
        output(get_renderer(output_format).render_job_info(job))

    @t.command()
    def dismiss_job(
        ctx: typer.Context,
        job_id: Annotated[str, JOB_ID_ARGUMENT],
        config_file: Annotated[Optional[str], CONFIG_OPTION] = None,
        output_format: Annotated[OutputFormat, FORMAT_OPTION] = DEFAULT_OUTPUT_FORMAT,
    ):
        """Cancel a running or delete a finished job."""
        from .client import use_client
        from .output import get_renderer, output

        with use_client(ctx, config_file) as client:
            job = client.dismiss_job(job_id)
        output(get_renderer(output_format).render_job_info(job))

    @t.command()
    def get_job_results(
        ctx: typer.Context,
        job_id: Annotated[str, JOB_ID_ARGUMENT],
        config_file: Annotated[Optional[str], CONFIG_OPTION] = None,
        output_format: Annotated[OutputFormat, FORMAT_OPTION] = DEFAULT_OUTPUT_FORMAT,
    ):
        """Get job results."""
        from .client import use_client
        from .output import get_renderer, output

        with use_client(ctx, config_file) as client:
            job_results = client.get_job_results(job_id)
        output(get_renderer(output_format).render_job_results(job_results))

    @t.command()
    def deploy_process(
        ctx: typer.Context,
        content_path: Annotated[Path, CONTENT_PATH_OPTION],
        encoding: Annotated[ENCODING_LITERALS, ENCODING_OPTION],
        w: Annotated[Optional[str], WORKFLOW_ENTRYPOINT_OPTION] = None,
        config_file: Annotated[Optional[str], CONFIG_OPTION] = None,
        output_format: Annotated[OutputFormat, FORMAT_OPTION] = DEFAULT_OUTPUT_FORMAT,
    ):
        """Deploy a new process encoded as an EOAP."""
        from .client import use_client
        from .output import get_renderer, output

        with open(content_path, "rb") as f:
            content = f.read()

        with use_client(ctx, config_file) as client:
            process_summary = client.deploy_process(content, encoding, w)
        output(get_renderer(output_format).render_process_summary(process_summary))

    @t.command()
    def replace_process(
        ctx: typer.Context,
        process_id: Annotated[str, PROCESS_ID_ARGUMENT],
        content_path: Annotated[Path, CONTENT_PATH_OPTION],
        encoding: Annotated[ENCODING_LITERALS, ENCODING_OPTION],
        w: Annotated[Optional[str], WORKFLOW_ENTRYPOINT_OPTION] = None,
        config_file: Annotated[Optional[str], CONFIG_OPTION] = None,
        output_format: Annotated[OutputFormat, FORMAT_OPTION] = DEFAULT_OUTPUT_FORMAT,
    ):
        """Replace an existing mutable process encoded as an EOAP."""
        from .client import use_client
        from .output import get_renderer, output

        with open(content_path, "rb") as f:
            content = f.read()

        with use_client(ctx, config_file) as client:
            process_summary = client.replace_process(process_id, content, encoding, w)
        output(get_renderer(output_format).render_process_summary(process_summary))

    @t.command()
    def undeploy_process(
        ctx: typer.Context,
        process_id: Annotated[str, PROCESS_ID_ARGUMENT],
        config_file: Annotated[Optional[str], CONFIG_OPTION] = None,
        output_format: Annotated[OutputFormat, FORMAT_OPTION] = DEFAULT_OUTPUT_FORMAT,
    ):
        """Delete an existing mutable process."""
        from .client import use_client

        with use_client(ctx, config_file) as client:
            client.undeploy_process(process_id)

    @t.command()
    def get_formal_description(
        ctx: typer.Context,
        ṕrocess_id: Annotated[str, PROCESS_ID_ARGUMENT],
        config_file: Annotated[Optional[str], CONFIG_OPTION] = None,
        output_format: Annotated[OutputFormat, FORMAT_OPTION] = DEFAULT_OUTPUT_FORMAT,
    ):
        """Get the formal description of a mutable process."""
        from .client import use_client
        from .output import get_renderer, output

        with use_client(ctx, config_file) as client:
            formal_description = client.get_formal_description(ṕrocess_id)
        output(
            get_renderer(output_format).render_application_package(formal_description)
        )

    @t.command()
    def show_app(
        ctx: typer.Context,
        config_file: Annotated[Optional[str], CONFIG_OPTION] = None,
        debug: Annotated[bool, DEBUG_OPTION] = False,
    ):
        """Show the client app in a browser."""
        from .client import use_client

        with use_client(ctx, config_file) as client:
            client.show_app(display="browser", debug=debug)
            _wait_until_interrupted()

    return t


@contextmanager
def _format_secret_store_warnings() -> Iterator[None]:
    """Format fallback warnings during a command without triggering storage."""
    previous = warnings.showwarning

    def showwarning(
        message: Warning | str,
        category: type[Warning],
        filename: str,
        lineno: int,
        file: TextIO | None = None,
        line: str | None = None,
    ) -> None:
        if issubclass(category, SecretStoreFallbackWarning):
            typer.echo(f"Warning: {message}", err=True)
        else:
            previous(message, category, filename, lineno, file, line)

    warnings.showwarning = showwarning
    try:
        yield
    finally:
        warnings.showwarning = previous


def _get_config_type(config_type: type["ClientConfig"] | None) -> type["ClientConfig"]:
    """Resolve the default settings class only for commands that need settings."""
    if config_type is None:
        from cuiman.api.config import ClientConfig

        return ClientConfig
    return config_type


def _offer_login_after_config(
    config_path: "Path",
    *,
    config_type: type["ClientConfig"] | None = None,
    cli_name: str | None = None,
) -> None:
    """Offer interactive login when the new configuration requires it."""
    config_type = _get_config_type(config_type)
    configured_config = config_type.from_file(config_path)
    assert configured_config is not None
    if (
        configured_config.auth.auth_type != "none"
        and sys.stdin.isatty()
        and typer.confirm("Log in now?", default=False)
    ):
        from .client import handle_auth_errors
        from .config import login_client_with_prompt

        with handle_auth_errors(cli_name):
            login_client_with_prompt(config_path, config_type=config_type)


def _wait_until_interrupted() -> None:
    """Used by 'cuiman show-app'."""
    import time

    typer.echo("App is running. Press Ctrl+C to stop.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        typer.echo("Stopping app.")


cli: typer.Typer = new_cli()
"""The default CLI instance."""

if __name__ == "__main__":  # pragma: no cover
    cli()

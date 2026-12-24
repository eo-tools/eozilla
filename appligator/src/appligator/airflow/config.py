#  Copyright (c) 2026 by the Eozilla team and contributors
#  Permissions are hereby granted under the terms of the Apache 2.0 License:
#  https://opensource.org/license/apache-2-0.

from pathlib import Path
from typing import Annotated

import typer
from pydantic import Field

from appligator.config import CliInput, GeneratorConfig

from .models import ConfigMapMount, PvcMount, Toleration

DEFAULT_DAGS_FOLDER = Path(__file__).parents[4].resolve() / "eozilla-airflow/dags"
"""Default output folder for generated DAG files."""


def _optional_text(value: str | None) -> str | None:
    return value or None


def _parse_pvc_mount(spec: str) -> PvcMount:
    parts = spec.split(":", 2)
    if len(parts) != 3:
        typer.echo(
            f"Error: --pvc-mount must be name:claim_name:mount_path, got: {spec!r}"
        )
        raise typer.Exit(1)
    return PvcMount(name=parts[0], claim_name=parts[1], mount_path=parts[2])


def _parse_config_map_mount(spec: str) -> ConfigMapMount:
    parts = spec.split(":", 3)
    if len(parts) not in (3, 4):
        typer.echo(
            f"Error: --config-map-mount must be "
            f"name:config_map_name:mount_path[:sub_path], got: {spec!r}"
        )
        raise typer.Exit(1)
    name, config_map_name, mount_path, *sub_path = parts
    return ConfigMapMount(
        name=name,
        config_map_name=config_map_name,
        mount_path=mount_path,
        sub_path=sub_path[0] if sub_path else None,
    )


def _parse_node_selector(specs: list[str]) -> dict[str, str]:
    labels = {}
    for spec in specs:
        key, separator, value = spec.partition("=")
        if not separator:
            typer.echo(f"Error: --node-selector must be key=value, got: {spec!r}")
            raise typer.Exit(1)
        labels[key] = value
    return labels


def _parse_toleration(spec: str) -> Toleration:
    parts = spec.split(":", 3)
    if len(parts) < 2:
        typer.echo(
            f"Error: --toleration must be key:operator[:value[:effect]], got: {spec!r}"
        )
        raise typer.Exit(1)
    key, operator, *optional = parts
    value, effect = [*optional, None, None][:2]
    return Toleration(
        key=key, operator=operator, value=value or None, effect=effect or None
    )


class AirflowConfig(GeneratorConfig):
    """Options for generating Airflow DAG files and their optional Docker image."""

    dags_folder: Annotated[
        Path,
        typer.Option(
            help="An Airflow DAGs folder to which to write the outputs.",
            show_default=str(DEFAULT_DAGS_FOLDER),
        ),
    ] = DEFAULT_DAGS_FOLDER
    image_name: Annotated[
        str | None,
        typer.Option(
            callback=_optional_text,
            help="Name of the Docker image that Airflow will use to run the workflows.",
        ),
    ] = None
    skip_build: Annotated[
        bool,
        typer.Option(
            help="Skip building the Docker image and only generate DAG files.",
            show_default="skip-build",
        ),
    ] = True
    secret_names: Annotated[
        list[str],
        typer.Option(
            "--secret-name",
            help="Kubernetes secret to inject as environment variables into every pod. Repeatable.",
        ),
    ] = Field(default_factory=list)
    dag_name: Annotated[
        str | None,
        typer.Option(
            callback=_optional_text,
            help="Custom DAG file name without the .py extension. Defaults to the "
            "process ID. For multiple processes, each gets a <dag-name>_<process_id>.py suffix.",
        ),
    ] = None
    cpu_request: Annotated[
        str | None,
        typer.Option(
            callback=_optional_text,
            help="CPU request for every pod (e.g. '500m', '1').",
        ),
    ] = None
    memory_request: Annotated[
        str | None,
        typer.Option(
            callback=_optional_text,
            help="Memory request for every pod (e.g. '256Mi', '1Gi').",
        ),
    ] = None
    cpu_limit: Annotated[
        str | None,
        typer.Option(
            callback=_optional_text, help="CPU limit for every pod (e.g. '2')."
        ),
    ] = None
    memory_limit: Annotated[
        str | None,
        typer.Option(
            callback=_optional_text, help="Memory limit for every pod (e.g. '2Gi')."
        ),
    ] = None
    pvc_mounts: Annotated[
        list[PvcMount],
        typer.Option(
            "--pvc-mount",
            parser=_parse_pvc_mount,
            metavar="TEXT",
            help="Mount a PersistentVolumeClaim into every pod. "
            "Format: name:claim_name:mount_path. Repeatable.",
        ),
    ] = Field(default_factory=list)
    config_map_mounts: Annotated[
        list[ConfigMapMount],
        typer.Option(
            "--config-map-mount",
            parser=_parse_config_map_mount,
            metavar="TEXT",
            help="Mount a ConfigMap into every pod. "
            "Format: name:config_map_name:mount_path[:sub_path]. Repeatable.",
        ),
    ] = Field(default_factory=list)
    node_selector: Annotated[
        dict[str, str],
        CliInput(list[str], _parse_node_selector),
        typer.Option(
            help="Node selector label for every pod. Format: key=value. Repeatable."
        ),
    ] = Field(default_factory=dict)
    tolerations: Annotated[
        list[Toleration],
        typer.Option(
            "--toleration",
            parser=_parse_toleration,
            metavar="TEXT",
            help="Toleration for every pod. Format: key:operator[:value[:effect]]. Repeatable.",
        ),
    ] = Field(default_factory=list)

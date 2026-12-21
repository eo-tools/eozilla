#  Copyright (c) 2026 by the Eozilla team and contributors
#  Permissions are hereby granted under the terms of the Apache 2.0 License:
#  https://opensource.org/license/apache-2-0.

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

from pydantic import AliasChoices, AliasPath, BaseModel, ConfigDict
from pydantic_core import PydanticUndefined


class GeneratorConfig(BaseModel):
    """Base model for the settings declared by an Appligator generator."""

    model_config = ConfigDict(extra="forbid")


@dataclass(frozen=True)
class CliInput:
    """Provide an alternate CLI input type and optional conversion for a field.

    Set the annotation to None to expose a field through YAML and Python only.
    """

    annotation: object
    convert: Callable[[Any], object] | None = None


ConfigT = TypeVar("ConfigT", bound=GeneratorConfig)
"""The concrete configuration model of a generator."""


def _replace_at_path(data: object, path: list[str | int], value: object) -> object:
    if not path:
        return value

    key, *remaining_path = path
    if isinstance(key, int) and not isinstance(data, dict):
        items = list(data) if isinstance(data, list) else []
        if key < -len(items):
            items[:0] = [None] * (-key - len(items))
        elif key >= len(items):
            items.extend([None] * (key + 1 - len(items)))
        items[key] = _replace_at_path(items[key], remaining_path, value)
        return items

    mapping = dict(data) if isinstance(data, dict) else {}
    mapping[key] = _replace_at_path(mapping.get(key), remaining_path, value)
    return mapping


def _apply_override(
    data: dict[str | int, object],
    config_type: type[GeneratorConfig],
    name: str,
    value: object,
) -> None:
    field = config_type.model_fields.get(name)
    if (
        field is None
        or field.validation_alias is None
        or config_type.model_config.get("validate_by_alias") is False
    ):
        data[name] = value
        return

    alias = field.validation_alias
    choices = alias.choices if isinstance(alias, AliasChoices) else [alias]
    paths = [
        AliasPath(choice) if isinstance(choice, str) else choice for choice in choices
    ]
    if config_type.model_config.get(
        "validate_by_name", config_type.model_config.get("populate_by_name", False)
    ):
        paths.append(AliasPath(name))

    # Use the same input path as Pydantic would use for the YAML value.
    path = next(
        (
            path
            for path in paths
            if path.search_dict_for_path(data) is not PydanticUndefined
        ),
        paths[0],
    )
    key, *remaining_path = path.path
    data[key] = _replace_at_path(data.get(key), remaining_path, value)


def load_config(
    path: Path | None,
    config_type: type[ConfigT],
    *,
    overrides: Mapping[str, object] | None = None,
) -> ConfigT:
    """Validate settings from optional YAML with overrides keyed by model field name."""
    data: dict[str | int, object] = {}
    if path is not None:
        import yaml

        if not path.exists():
            raise FileNotFoundError(f"Config file not found: {path}")

        try:
            loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as error:
            raise ValueError(f"Invalid YAML in {path}: {error}") from error

        if loaded is not None:
            if not isinstance(loaded, dict):
                raise ValueError(f"Config file must contain a YAML mapping: {path}")
            data = loaded

    for name, value in (overrides or {}).items():
        _apply_override(data, config_type, name, value)
    return config_type.model_validate(data)

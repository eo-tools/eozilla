#  Copyright (c) 2025-2026 by the Eozilla team and contributors
#  Permissions are hereby granted under the terms of the Apache 2.0 License:
#  https://opensource.org/license/apache-2-0.

import builtins
import importlib
from importlib.metadata import entry_points
from inspect import isclass
from typing import Optional, TypeVar

T = TypeVar("T")


# noinspection PyShadowingBuiltins
def get_extensions(name: str, type: type[T]) -> list[tuple[str, type[T]]]:
    """
    Load the installed extension classes in an entry point group.

    Args:
        name: The entry point group to search.
        type: The expected base class of each extension.

    Returns:
        A list of (entry point name, extension class) pairs, or an empty list
        if the group has no entries.

    Raises:
        TypeError: If an entry point refers to a non-class value or an
            incompatible class.
        ImportError: If an entry point's module cannot be imported.
        AttributeError: If an entry point's target attribute is missing.

    Other exceptions raised while loading an entry point propagate to the caller.
    """
    extensions: list[tuple[str, builtins.type[T]]] = []
    for entry_point in entry_points(group=name):
        extension: object = entry_point.load()
        if not isclass(extension) or not issubclass(extension, type):
            raise TypeError(
                f"Entry point {entry_point.name!r} in group {name!r} "
                f"must refer to a subclass of {type.__qualname__}, "
                f"but points to {entry_point.value!r}."
            )
        extensions.append((entry_point.name, extension))
    return extensions


# noinspection PyShadowingBuiltins
def load_extension(
    group: str, name: str, *, type: type[T], kind: str = "extension"
) -> T:
    """
    Load a named entry point and validate its instance type.

    Args:
        group: The entry point group to search.
        name: The name of the entry point to load.
        type: The expected type of the loaded object.
        kind: A label for the extension in error messages.

    Returns:
        The loaded object of the expected type.

    Raises:
        ValueError: If the entry point is missing, registered more than once,
            or fails to load.
        TypeError: If the loaded object has an incompatible type.
    """
    matches = tuple(entry_points(group=group, name=name))
    if not matches:
        raise ValueError(f"Unknown {kind} {name!r} in entry-point group {group!r}.")
    if len(matches) > 1:
        targets = ", ".join(repr(entry_point.value) for entry_point in matches)
        raise ValueError(
            f"Duplicate {kind} {name!r} in entry-point group {group!r}: {targets}."
        )

    (entry_point,) = matches
    try:
        value: object = entry_point.load()
    except Exception as e:
        raise ValueError(
            f"Cannot load {kind} {name!r} from {entry_point.value!r}."
        ) from e
    if not isinstance(value, type):
        raise TypeError(
            f"{kind.capitalize()} {name!r} from {entry_point.value!r} must be an "
            f"instance of {type.__name__}, but got type {builtins.type(value).__name__}."
        )
    return value


# noinspection PyShadowingBuiltins
def import_value(
    ref: str,
    *,
    type: type[T],
    name: str,
    example: Optional[str] = None,
) -> T:
    """
    Dynamically import a value given by its reference `ref`.

    Args:
        ref: A value reference of the form "<module>:<attr>".
        type: Expected type of the reference
        name: Name of the reference (for error messages)
        example: An example reference (for error messages)

    Returns:
        The imported value.

    Raises:
        ValueError: if the `ref` syntax is invalid, or the module
            cannot be imported, or attribute cannot be found.
        TypeError: if the loaded value is not an instance of
            the expected type.
    """
    example = example or "path.to.module:attr"

    try:
        module_name, attr_ref = ref.split(":", maxsplit=1)
    except ValueError as e:
        raise ValueError(
            f"The {name} reference must be passed in the form {example!r}, "
            f"but got {ref!r}."
        ) from e

    try:
        module = importlib.import_module(module_name)
    except ImportError as e:
        raise ValueError(f"Cannot import module {module_name!r}.") from e

    value = module
    partial_spec = module_name
    for i, attr_name in enumerate(attr_ref.split(".")):
        try:
            value = getattr(value, attr_name)
        except AttributeError as e:
            raise ValueError(
                f"{'Module' if i == 0 else 'Object'} {partial_spec!r} "
                f"has no attribute {attr_name!r}."
            ) from e
        partial_spec += (":" if i == 0 else ".") + attr_name

    if not isinstance(value, type):
        raise TypeError(
            f"The reference {ref!r} should refer to a {name} of type "
            f"{type.__name__}, but got type {builtins.type(value).__name__}."
        )

    return value

#  Copyright (c) 2025-2026 by the Eozilla team and contributors
#  Permissions are hereby granted under the terms of the Apache 2.0 License:
#  https://opensource.org/license/apache-2-0.

from abc import ABC, abstractmethod
from typing import Generic, ParamSpec

from procodile import ProcessRegistry

P = ParamSpec("P")


class Generator(ABC, Generic[P]):
    """Generate artifacts from a process registry and generator-specific options."""

    # noinspection PyMethodMayBeStatic
    def resolve_registry(self, reference: str) -> ProcessRegistry:
        """Resolve a CLI registry reference before generation.

        Override this method to accept custom references. Raise `ValueError` or
        `TypeError` when the supplied reference cannot be resolved.
        """
        return ProcessRegistry.resolve_reference(reference)

    @abstractmethod
    def generate(
        self, registry: ProcessRegistry, /, *args: P.args, **kwargs: P.kwargs
    ) -> None:
        """Generate artifacts from an already resolved registry."""


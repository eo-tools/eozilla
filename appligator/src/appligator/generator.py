#  Copyright (c) 2025-2026 by the Eozilla team and contributors
#  Permissions are hereby granted under the terms of the Apache 2.0 License:
#  https://opensource.org/license/apache-2-0.

from abc import ABC, abstractmethod
from typing import Generic, ParamSpec, TypeVar

S = TypeVar("S")
P = ParamSpec("P")


class Generator(ABC, Generic[S, P]):
    """Generate artifacts from a generator-specific source and options."""

    @abstractmethod
    def resolve_source(self, reference: str) -> S:
        """Resolve the CLI reference to the source passed to `generate`.

        Raise `ValueError` or `TypeError` when the reference cannot be resolved.
        """

    @abstractmethod
    def generate(self, source: S, /, *args: P.args, **kwargs: P.kwargs) -> None:
        """Generate artifacts from the resolved source."""

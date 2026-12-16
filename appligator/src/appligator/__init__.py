#  Copyright (c) 2025-2026 by the Eozilla team and contributors
#  Permissions are hereby granted under the terms of the Apache 2.0 License:
#  https://opensource.org/license/apache-2-0.

from importlib.metadata import version

from .generator import Generator

__version__ = version("appligator")


__all__ = [
    "Generator",
    "__version__",
]

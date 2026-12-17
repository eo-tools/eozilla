#  Copyright (c) 2026 by the Eozilla team and contributors
#  Permissions are hereby granted under the terms of the Apache 2.0 License:
#  https://opensource.org/license/apache-2-0.

"""Deprecated import path for Process. Use `procodile.WorkflowStep` instead."""

import warnings

from .workflow_step import WorkflowStep as Process

__all__ = ["Process"]

warnings.warn(
    (
        "procodile.process is deprecated since version 0.5.0; "
        "import WorkflowStep from procodile instead."
    ),
    DeprecationWarning,
    stacklevel=2,
)

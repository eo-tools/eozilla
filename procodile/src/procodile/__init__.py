#  Copyright (c) 2025-2026 by the Eozilla team and contributors
#  Permissions are hereby granted under the terms of the Apache 2.0 License:
#  https://opensource.org/license/apache-2-0.

"""Processes development API."""

import warnings
from importlib.metadata import version
from typing import TYPE_CHECKING

__version__ = version("procodile")

from gavicore.util.request import ExecutionRequest

from .artifacts import ArtifactRef, ArtifactStore, ExecutionContext
from .job import Job, JobCancelledException, JobContext
from .registry import ProcessRegistry
from .workflow import (
    FromMain,
    FromStep,
    Workflow,
    WorkflowStepRegistry,
)
from .workflow_step import WorkflowStep

if TYPE_CHECKING:
    Process = WorkflowStep
    """Deprecated alias for [WorkflowStep][procodile.WorkflowStep]."""

__all__ = [
    "ArtifactRef",
    "ArtifactStore",
    "__version__",
    "ExecutionRequest",
    "ExecutionContext",
    "FromStep",
    "FromMain",
    "Job",
    "JobContext",
    "JobCancelledException",
    "Process",
    "ProcessRegistry",
    "WorkflowStep",
    "WorkflowStepRegistry",
    "Workflow",
]


def __getattr__(name: str) -> type[WorkflowStep]:
    """Resolve the deprecated Process alias on access."""
    if name == "Process":
        warnings.warn(
            (
                "procodile.Process is deprecated since version 0.5.0; "
                "use procodile.WorkflowStep instead."
            ),
            DeprecationWarning,
            stacklevel=2,
        )
        return WorkflowStep
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    """Include the deprecated Process alias in module discovery."""
    return sorted(set(globals()) | set(__all__))

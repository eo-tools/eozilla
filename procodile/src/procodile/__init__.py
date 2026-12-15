#  Copyright (c) 2025-2026 by the Eozilla team and contributors
#  Permissions are hereby granted under the terms of the Apache 2.0 License:
#  https://opensource.org/license/apache-2-0.

from importlib.metadata import version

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

"""Processes development API."""

Process = WorkflowStep
"""Compatibility alias for [WorkflowStep][procodile.WorkflowStep]."""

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

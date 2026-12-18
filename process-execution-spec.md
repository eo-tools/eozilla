# Process registry and execution interfaces

## Scope

Implement this design on `forman/278-process_registry_refactoring` as part of the existing draft review. Eozilla should be able to describe and execute an OGC process regardless of how it was authored. Procodile supplies the first implementation through Python function invocations. Wraptile proves the contract by serving a Python workflow through its existing thread and process executors. Shell commands and remote APIs are future implementations. The EOAP migration below is reference code for a later change in that repository.

## Ownership

| Package | Responsibility |
| --- | --- |
| **gavicore** | Public execution interfaces and shared OGC models. All consumers and extensions import the contracts from `gavicore.execution`. |
| **procodile** | Lightweight Python authoring and execution framework. Owns `WorkflowRegistry`, `Workflow`, `WorkflowStep`, `Job`, `JobContext`, and the adapter that exposes a Python workflow as an executable process. |
| **wraptile** | OGC routes, job IDs, run lookup and dismissal, and HTTP error mapping. The local execution adapter owns pool scheduling, worker reconciliation, and access to a Python job's status and results. |
| **eozilla-eoap** | CWL package validation, persistent deployment, replacement and undeployment, CWL execution, and artifact management. Implements the gavicore interfaces through its own process and run adapters. |

## Public contract

`ProcessRegistry` is a read-only mapping interface for executable process definitions. `ProcessCatalog` is the description-only mapping for consumers that need metadata. A registry can be backed by a mutable or persistent store. A catalog derived from a registry can be a live view with descriptions obtained on lookup.

```python
from collections.abc import Mapping
from typing import Protocol, TypeAlias

from gavicore.models.core import (
    JobInfo,
    JobResults,
    ProcessDescription,
    ProcessRequest,
)


class ProcessRun(Protocol):
    """A handle for one submitted execution."""

    async def get_info(self) -> JobInfo:
        """Return the current status snapshot."""
        ...

    async def get_results(self) -> JobResults:
        """Retrieve the outputs of a successful run."""
        ...

    async def request_cancel(self) -> None:
        """Request cancellation of the run."""
        ...


class ExecutableProcess(Protocol):
    """A process definition with an execution backend."""

    @property
    def description(self) -> ProcessDescription:
        """Return the OGC process description."""
        ...

    async def submit(
        self, request: ProcessRequest, *, job_id: str
    ) -> ProcessRun:
        """Validate and submit one execution using the caller's job ID."""
        ...


ProcessRegistry: TypeAlias = Mapping[str, ExecutableProcess]
"""Executable process definitions keyed by their public process IDs."""

ProcessCatalog: TypeAlias = Mapping[str, ProcessDescription]
"""OGC process descriptions keyed by their public process IDs."""
```

- The registry key matches the process description's `id`. Status snapshots use that process ID and the job ID supplied to `submit()`. An adapter may track a different backend ID internally.
- `ExecutionRequest` remains the CLI and client input model. Its process ID selects the entry and `to_process_request()` normalizes the inputs before submission. An HTTP execution route already obtains the ID from the URL and passes the existing `ProcessRequest` body through.
- `submit()` returns after acceptance. Backend-specific input validation happens before acceptance. A failure during submission does not register a run. Execution failures after acceptance appear in the run's status.
- `get_results()` may perform I/O to read published outputs. Consumers check for `successful` first. A local adapter publishes successful status together with usable results. If a dismissed run is removed from the service, late completion cannot put it back.
- `request_cancel()` requests cancellation. The run can continue until its backend honors the request. The service owns the OGC dismissal response and retention policy. The Python adapter keeps the current cooperative cancellation and queued-future cancellation behavior.

## Python implementation

1. Make `procodile.WorkflowRegistry` a `Mapping[str, Workflow]`. Its `main` and `process` decorators register workflows, with dependent steps authored as they are today. `registry[id]` and `registry.items()` expose the workflow definitions. `registry.process_catalog` exposes a live `ProcessCatalog` using each workflow's description.
2. Keep the existing Python-specific responsibilities in `Job.create()` and `Job.run()`, including schema defaults, Python argument binding, `JobContext` injection, and reporting. `procodile.WorkflowProcess` binds a `Workflow` to an injected scheduler. Its `submit()` calls `Job.create(workflow, request, job_id=job_id)` and passes the job to the scheduler. The scheduler interface lives in Procodile because it accepts a Procodile `Job`.
3. Use workflow definitions in Procodile's CLI and Appligator's Airflow generator. Airflow generation needs the step graph. A description-only generator can use the catalog. CLI flags, command names, and the existing registry getter configuration key stay compatible.

## Wraptile integration

Expose a gavicore registry internally as `LocalService.executables`. Accept an `executables=` registry from extensions and adapt existing Python registry inputs to a live mapping of `WorkflowProcess` instances at the service boundary. Keep the existing `process_registry=` configuration path and Python authoring access during migration. The adapter resolves each workflow at lookup time so later decorator registrations are visible. Listing and describe operations read `entry.description`.

The execute route looks up the entry, allocates a unique service job ID, calls `submit(request, job_id=...)`, and stores the returned `ProcessRun` by job ID. Use an allocator that does not derive IDs from the current number of runs, since dismissal can remove entries. Job list, status, results, and dismissal operate on retained run handles. The HTTP layer keeps the existing not-found, invalid input, result-not-ready, failed and dismissed responses.

The local adapter owns the future and publishes the completed status and results together. Threads run the existing `Job.run()`. Process workers continue to resolve the service reference, reconstruct the Python job from the workflow ID and request, and return status and results to the parent. Pool selection, configuration and worker import requirements remain part of the local implementation. A registry lookup happens for submission. Later status and result requests use the run handle even if the registry entry has changed.

## Registry compatibility and migration

| Existing use | Migration |
| --- | --- |
| `procodile.ProcessRegistry()` and the authoring decorators | Use `procodile.WorkflowRegistry()` with the same decorators. |
| `registry.get_workflow(id)` and `registry.workflows()` | Use `registry[id]` and the workflow mapping itself. |
| Code that reads OGC descriptions | Type the consumer as `gavicore.execution.ProcessCatalog` and supply `registry.process_catalog` or another description mapping. |
| Code that lists and submits executable processes | Type the consumer as `gavicore.execution.ProcessRegistry` and bind workflow definitions to the execution backend. |
| Installed registry names and `module:attribute` references | Use `WorkflowRegistry.resolve_reference()`. Keep `eozilla.procodile.process_registries` and accept legacy and new registry exports. Unwrap legacy exports without copying their workflows. |

Keep `procodile.ProcessRegistry` constructible as a deprecated compatibility wrapper. Emit `DeprecationWarning` with the caller's stack location on construction or explicit use of the legacy resolver. The wrapper delegates authoring and workflow access to the same underlying `WorkflowRegistry`. Preserve the legacy executable facade for mapping lookups as on the pre-refactor base. The current review branch's description-returning lookup moves to `process_catalog`. This is a deliberate release-compatibility choice because those two lookup behaviors differ. Retain the existing `procodile.Process` and `procodile.process.Process` deprecation paths for callers that consume the facade. Document both migrations in the changelog.

The old import keeps its class semantics during the deprecation window. The name `ProcessRegistry` in gavicore always denotes the executable mapping type.

## EOAP migration

EOAP already separates deployed CWL definitions from their executions. `EoapProcess.description` supplies OGC metadata. `LocalEaopRegistry` loads and mutates deployed packages, and `LocalEoapService` builds an EOAP-specific job that stages artifacts and invokes the CWL runner. A live adapter can expose the same definitions through the gavicore registry while deploy, replace, undeploy, and formal package responses continue to use EOAP's own registry. [EOAP process](https://github.com/eo-tools/eozilla-eoap/blob/main/src/eozilla_eoap/procolike/eoap_process.py) · [EOAP registry](https://github.com/eo-tools/eozilla-eoap/blob/main/src/eozilla_eoap/procolike/local_eoap_registry.py) · [EOAP service](https://github.com/eo-tools/eozilla-eoap/blob/main/src/eozilla_eoap/service/eoap_service.py)

### Migration code for the executable registry

Add the following adapter in the EOAP service package once the gavicore contracts exist. `start` is the service's extracted job factory and scheduler. Keeping the map live lets DRU endpoints continue writing to the original registry.

```python
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass

from gavicore.execution import ExecutableProcess, ProcessRun
from gavicore.models.core import ProcessDescription, ProcessRequest

from eozilla_eoap.procolike import EoapProcess

StartEoap = Callable[[EoapProcess, ProcessRequest, str], ProcessRun]


@dataclass(frozen=True)
class EoapExecutable:
    process: EoapProcess
    start: StartEoap

    @property
    def description(self) -> ProcessDescription:
        return self.process.description

    async def submit(
        self, request: ProcessRequest, *, job_id: str
    ) -> ProcessRun:
        return self.start(self.process, request, job_id)


@dataclass(frozen=True)
class EoapExecutables(Mapping[str, ExecutableProcess]):
    deployed: Mapping[str, EoapProcess]
    start: StartEoap

    def __getitem__(self, process_id: str) -> ExecutableProcess:
        return EoapExecutable(self.deployed[process_id], self.start)

    def __iter__(self) -> Iterator[str]:
        return iter(self.deployed)

    def __len__(self) -> int:
        return len(self.deployed)
```

In `LocalEoapService.__init__`, type the deployed registry as a registry of `EoapProcess` definitions, such as the existing `LocalEaopRegistry`. Bind `self.executables = EoapExecutables(process_registry, self._start_eoap)` and keep `self.runs: dict[str, ProcessRun] = {}`. The execute route submits through the live map. Keep the existing 404 and 400 translations around this code.

```python
process = self.executables[process_id]
job_id = str(uuid4())
run = await process.submit(process_request, job_id=job_id)
self.runs[job_id] = run
return await run.get_info()
```

### Migration code for the run and scheduler

Use the EOAP job in the local run adapter. This excerpt assumes the existing worker completion callback has been moved into the scheduler and publishes a single result future after reconciling the parent job's status. The result future carries `JobResults | None` just like the current EOAP job. The scheduler marks queued cancellation as dismissed and maps worker exceptions to failed status before publishing completion.

```python
import asyncio
from concurrent.futures import Future
from dataclasses import dataclass

from gavicore.models.core import JobInfo, JobResults, JobStatus

from eozilla_eoap.procolike import Job


@dataclass
class EoapRun:
    job: Job
    completion: Future[JobResults | None]

    async def get_info(self) -> JobInfo:
        info = self.job.job_info.model_copy(deep=True)
        if info.status == JobStatus.successful and not self.completion.done():
            return info.model_copy(update={"status": JobStatus.running, "finished": None})
        return info

    async def get_results(self) -> JobResults:
        if (await self.get_info()).status != JobStatus.successful:
            raise RuntimeError("The EOAP run has no successful result.")
        results = await asyncio.shield(asyncio.wrap_future(self.completion))
        if results is None:
            raise RuntimeError("The EOAP job completed without results.")
        return results

    async def request_cancel(self) -> None:
        self.job.cancel()
        if self.job.future is not None:
            self.job.future.cancel()
```

Extract `_start_eoap` from the current `execute_process`. Its implementation keeps the existing runner and artifact directory and queues the job using the existing executor. `_enqueue_eoap` retains the current pool selection and returns the reconciled completion future described above.

```python
def _start_eoap(
    self, process: EoapProcess, request: ProcessRequest, job_id: str
) -> ProcessRun:
    with self._pin_package(process, job_id) as pinned:
        job = Job.create(
            pinned,
            request,
            cwl_runner=self.cwl_runner,
            job_id=job_id,
            persistency_directory=self.persitency_directory,
        )
        completion = self._enqueue_eoap(job, pinned, request)
    return EoapRun(job, completion)
```

The current worker re-resolves by process ID, and the runner reads `process.source` during execution. The adapter must pin the CWL bytes as well as the Python definition. This example uses a service-local lock shared by deployment, replacement, undeployment, and snapshot creation. Use the same storage-level synchronization as deployment if several server processes share the registry. A stale selection raises a conflict before acceptance and the caller can retry. A missing entry still follows the service's 404 path. [EOAP worker](https://github.com/eo-tools/eozilla-eoap/blob/main/src/eozilla_eoap/service/eoap_service.py#L496) · [CWL runner](https://github.com/eo-tools/eozilla-eoap/blob/main/src/eozilla_eoap/cwltool/runner.py#L263)

```python
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from shutil import copyfile, rmtree
from tempfile import mkdtemp
from urllib.request import url2pathname


class PackageChangedError(Exception):
    """The selected deployment was replaced before submission."""


@contextmanager
def _pin_package(
    self, process: EoapProcess, job_id: str
) -> Iterator[EoapProcess]:
    # Configure this root separately from the artifact manager's job directories.
    directory = Path(mkdtemp(prefix=f"{job_id}-", dir=self._snapshot_directory))
    try:
        package = directory / "package.cwl"
        with self._deployment_lock:
            if self.process_registry[process.description.id] is not process:
                raise PackageChangedError(process.description.id)
            source = Path(url2pathname(process.source, require_scheme=True))
            copyfile(source, package)
        yield replace(process, source=package.resolve().as_uri())
    except BaseException:
        rmtree(directory, ignore_errors=True)
        raise
```

In the process-pool submission, pass the immutable copy's location and entrypoint in place of the old process ID lookup. The import-based worker still resolves the service for its configuration. Replace its registry lookup with this reconstruction before calling the existing `Job.create()`.

```python
import yaml


def load_pinned_eoap(package: Path, entrypoint: str) -> EoapProcess:
    with package.open(encoding="utf-8") as stream:
        contents = yaml.safe_load(stream)
    process = EoapProcess.create(package.parent, contents, entrypoint)
    return replace(process, source=package.resolve().as_uri())
```

The scheduler owns the copy after it accepts the job. Clean it up after worker completion, including cancellation or failure. Map `PackageChangedError` to a conflict response in the EOAP execute route. That keeps the selected definition and its CWL bytes consistent even if replacement happens between lookup and submission.

Switch EOAP status and results handlers to the run map. Keep the EOAP-specific dismissal policy in its service, including its wait for running work and artifact deletion for terminal jobs. Have that wait use the reconciled completion future asynchronously. The EOAP job still owns input conversion, CWL invocation, stage-in and stage-out, and reporting. Persistence of deployed packages and persistence of run history remain independent.

## Acceptance checks

- **Gavicore** exercises registry and catalog typing with an implementation that needs no Python workflow types.
- **Procodile** covers single-step and multi-step authoring, workflow lookup, the live description catalog, legacy facade lookups and warnings, and installed and direct lookup for legacy and new registries.
- **Wraptile** runs describe, submit, status, results, and dismiss through its normal HTTP entry points. Cover invalid inputs, unknown processes and jobs, pending results, execution failure, and both executor modes. Confirm that a late worker result cannot reinsert a dismissed run.
- **Appligator** continues to generate DAGs from registered Python workflows through both reference forms.
- **Later EOAP migration** deploys a packed CWL, describes and runs it, then replaces or undeploys it while an earlier run is queued. A new submission sees the change and the earlier run still uses its pinned package. Exercise both pools, status, successful results, dismissal and artifact cleanup.

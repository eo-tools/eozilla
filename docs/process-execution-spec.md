# Process registry and execution interfaces

!!! note "Temporary design draft"
    This page records the proposed design for [Eozilla #278](https://github.com/eo-tools/eozilla/issues/278).
    The implementation starts from `main`. The diagrams show the proposed design.

## Scope

Eozilla should be able to describe an OGC process, submit it, and track its
runs independently of how the process was authored or where it runs.
Procodile supplies the first adapter for Python workflows. Wraptile exercises
it through the existing thread and process executors. Appligator generators
resolve the source needed to generate their artifacts.

EOAP execution and CWL-to-Airflow generation are future scenarios. They
exercise different parts of the design. An EOAP execution backend would
implement the Gavicore execution contracts. A CWL-to-Airflow generator would
resolve CWL definitions as its own source.

## Starting point on `main`

| Area | Behavior on `main` | Proposed change |
| --- | --- | --- |
| Procodile definitions | `ProcessRegistry` stores `Workflow` objects. Mapping lookup returns a callable `Process` facade whose function runs the whole workflow. `get_workflow()` and `workflows()` expose the definitions. | Make the definitions the primary lookup on `WorkflowRegistry`. Expose public process descriptions in a separate catalog. |
| Python job execution | `Job.create()` takes the facade. The Procodile CLI and Wraptile use it to start a Python job. | Prepare and run jobs directly from the `Workflow` and its main step. |
| Wraptile service | The local service submits to thread or process pools and keeps Python jobs and their results. | Submit through an executable-process registry and retain run handles. Keep Python-specific pool and worker handling in the local scheduler. |
| Appligator generation | Generator discovery and selection are already in place. `Generator.resolve_registry()` supplies a Procodile registry. Airflow then reads workflow definitions from it. | Give each generator a source type and let it resolve that source. Airflow takes a mapping of Python workflows. |

A **process** is an OGC API resource. A **workflow** is a Python definition
that Procodile can execute. A **workflow step** is a Python callable and its
execution metadata. Source names such as `Process` in the baseline refer to
the current Python API.

## Ownership

| Package | Responsibility |
| --- | --- |
| **gavicore** | Public execution interfaces and shared OGC models. All consumers and extensions import the contracts from `gavicore.execution`. |
| **procodile** | Owns Python workflow authoring, `Job` and `JobContext`, the scheduler interface for Python jobs, and the adapter that exposes a workflow as an executable process. |
| **wraptile** | Owns OGC routes, job IDs, run retention and dismissal, and HTTP error mapping. The service submits through `ExecutableProcess` and reads status and results through `ProcessRun`. Its local Python scheduler manages worker pools and reconciles worker results. |
| **appligator** | Owns the `Generator` interface, plugin discovery, and the generation CLI. Each generator declares and resolves its own source. The Airflow generator consumes Python workflow definitions. A future EOAP generator can declare the source it needs to produce an application package. |
| **cuiman** | Owns the OGC API clients and job monitoring. Uses Gavicore request and response models over HTTP. |
| **eozilla-eoap** | CWL package validation, persistent deployment, replacement and undeployment, CWL execution, and artifact management. A future adapter would implement the Gavicore execution interfaces. |

### Interfaces and their consumers

#### Gavicore

The execution contracts share OGC models with the service API. The
[EOAP migration](#eoap-migration) shows how another backend can implement
the same execution contracts.

```mermaid
classDiagram
    direction TB
    namespace Gavicore {
        class ProcessCatalog {
            <<type alias>>
        }
        class ProcessRegistry {
            <<type alias>>
        }
        class ExecutableProcess {
            <<interface>>
            +ProcessDescription description
            +submit(request: ProcessRequest, job_id: str) ProcessRun
        }
        class ProcessRun {
            <<interface>>
            +get_info() JobInfo
            +get_results() JobResults
            +request_cancel() None
        }
        class InvalidProcessRequest {
            <<exception>>
        }
        class Service {
            <<abstract>>
            +get_processes() ProcessList
            +get_process(process_id) ProcessDescription
            +execute_process(process_id, request: ProcessRequest) JobInfo
            +get_job(job_id) JobInfo
            +get_job_results(job_id) JobResults
        }
        class ProcessList
        class ProcessDescription
        class InputDescription
        class ProcessRequest
        class JobInfo
        class JobResults
    }

    ProcessCatalog --> "0..*" ProcessDescription : maps process IDs
    ProcessRegistry --> "0..*" ExecutableProcess : maps process IDs
    ExecutableProcess --> ProcessDescription : describes the process
    ExecutableProcess ..> ProcessRequest : validates inputs
    ExecutableProcess ..> ProcessRun : returns on acceptance
    ExecutableProcess ..> InvalidProcessRequest : raises on invalid input
    ProcessRun ..> JobInfo : reports status
    ProcessRun ..> JobResults : returns outputs
    ProcessDescription --> "0..*" InputDescription : describes inputs
    Service ..> ProcessList : lists processes
    Service ..> ProcessDescription : describes a process
    Service ..> ProcessRequest : accepts inputs
    Service ..> JobInfo : reports status
    Service ..> JobResults : serves outputs
```

#### Procodile

`WorkflowRegistry` supplies Python definitions and exposes a catalog of
process descriptions. `WorkflowProcess` prepares a Python job and hands it
to the scheduler interface, shown as `JobScheduler`.

```mermaid
classDiagram
    direction TB
    namespace Procodile {
        class WorkflowRegistry
        class Workflow
        class WorkflowStepRegistry
        class WorkflowStep
        class WorkflowProcess
        class Job {
            +create(workflow: Workflow, request: ProcessRequest, job_id: str) Job
            +run()
        }
        class JobContext {
            <<abstract>>
        }
        class JobScheduler {
            <<interface>>
            +submit(job: Job, request: ProcessRequest) ProcessRun
        }
    }
    namespace Gavicore {
        class ProcessCatalog
        class ProcessDescription
        class ExecutableProcess
        class InvalidProcessRequest
        class ProcessRequest
        class ProcessRun
        class JobInfo
        class JobResults
    }

    WorkflowRegistry --> "0..*" Workflow : maps workflow IDs
    WorkflowRegistry --> ProcessCatalog : exposes descriptions
    Workflow --> WorkflowStepRegistry : holds the step registry
    WorkflowStepRegistry --> "1..*" WorkflowStep : registers main and dependent steps
    Workflow --> ProcessDescription : exposes metadata
    WorkflowProcess ..|> ExecutableProcess
    WorkflowProcess --> Workflow : binds for execution
    WorkflowProcess ..> Job : prepares
    WorkflowProcess --> JobScheduler : delegates scheduling
    WorkflowProcess ..> InvalidProcessRequest : translates validation errors
    JobScheduler ..> ProcessRun : returns a run handle
    Job --|> JobContext
    Job --> Workflow : executes
    Job ..> ProcessRequest : binds inputs
    Job --> JobInfo : tracks status
    Job ..> JobResults : produces outputs
```

#### Appligator

Each generator defines its source type. The Airflow generator reads Python
step dependencies and records each callable's module and qualified name
in the DAG tasks. Workers resolve those references at runtime. The generator
uses Gavicore input descriptions to build DAG parameters.

```mermaid
classDiagram
    direction TB
    namespace Appligator {
        class Generator {
            <<abstract>>
            +resolve_source(reference)
            +generate(source)
        }
        class AirflowGenerator
    }
    namespace Procodile {
        class WorkflowRegistry
        class Workflow
        class WorkflowStepRegistry
        class WorkflowStep
    }
    namespace Gavicore {
        class InputDescription
    }

    AirflowGenerator --|> Generator
    AirflowGenerator ..> WorkflowRegistry : resolves the source reference
    AirflowGenerator ..> Workflow : generates one DAG per workflow
    Workflow --> WorkflowStepRegistry : supplies the step graph
    WorkflowStepRegistry --> "1..*" WorkflowStep : supplies callable references
    AirflowGenerator ..> InputDescription : builds DAG parameters
```

#### Wraptile

`LocalService` uses Gavicore's registry and run interfaces for the OGC API.
For Python workflows it binds definitions to the local scheduler. The
diagram calls the scheduler and run adapter `LocalScheduler` and `LocalRun`.

```mermaid
classDiagram
    direction TB
    namespace Wraptile {
        class ServiceBase {
            <<abstract>>
        }
        class LocalService
        class LocalScheduler
        class LocalRun
    }
    namespace Gavicore {
        class Service {
            <<abstract>>
        }
        class ProcessRegistry
        class ExecutableProcess
        class ProcessRun
        class InvalidProcessRequest
    }
    namespace Procodile {
        class WorkflowRegistry
        class WorkflowProcess
        class JobScheduler {
            <<interface>>
        }
        class Job
    }

    LocalService --|> ServiceBase
    ServiceBase --|> Service
    LocalService --> ProcessRegistry : looks up by process ID
    LocalService ..> ExecutableProcess : submits
    LocalService --> "0..*" ProcessRun : retains by job ID
    LocalService ..> InvalidProcessRequest : maps to HTTP 400
    LocalService ..> WorkflowRegistry : adapts Python definitions
    LocalService ..> WorkflowProcess : binds workflows for submission
    LocalService --> LocalScheduler : configures the worker pool
    LocalScheduler ..|> JobScheduler
    LocalScheduler ..> Job : schedules the prepared job
    LocalScheduler ..> LocalRun : creates the local run handle
    LocalRun ..|> ProcessRun
```

#### Cuiman

Cuiman's clients use the OGC HTTP API with Gavicore's request, description,
status, and result models. The job monitor tracks the latest status snapshot.

```mermaid
classDiagram
    direction TB
    namespace Cuiman {
        class Client {
            +get_processes() ProcessList
            +get_process(process_id) ProcessDescription
            +execute_process(process_id, request: ProcessRequest) JobInfo
            +get_job(job_id) JobInfo
            +get_job_results(job_id) JobResults
        }
        class AsyncClient {
            +get_processes() ProcessList
            +get_process(process_id) ProcessDescription
            +execute_process(process_id, request: ProcessRequest) JobInfo
            +get_job(job_id) JobInfo
            +get_job_results(job_id) JobResults
        }
        class JobMonitor
    }
    namespace Gavicore {
        class ProcessList
        class ProcessDescription
        class ProcessRequest
        class JobInfo
        class JobResults
    }

    Client ..> ProcessList : lists processes
    Client ..> ProcessDescription : describes a process
    Client ..> ProcessRequest : submits inputs
    Client ..> JobInfo : reads job status
    Client ..> JobResults : retrieves outputs
    AsyncClient ..> ProcessList
    AsyncClient ..> ProcessDescription
    AsyncClient ..> ProcessRequest
    AsyncClient ..> JobInfo
    AsyncClient ..> JobResults
    JobMonitor --> JobInfo : tracks latest status
```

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


class InvalidProcessRequest(ValueError):
    """Raised when an executable process rejects the request inputs."""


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
        """Validate and submit one execution using the caller's job ID.

        Raise InvalidProcessRequest if the backend rejects the inputs.
        """
        ...


ProcessRegistry: TypeAlias = Mapping[str, ExecutableProcess]
"""Executable process definitions keyed by their public process IDs."""

ProcessCatalog: TypeAlias = Mapping[str, ProcessDescription]
"""OGC process descriptions keyed by their public process IDs."""
```

- The registry key matches the process description's `id`. Status snapshots use that process ID and the job ID supplied to `submit()`. An adapter may track a different backend ID internally.
- `ExecutionRequest` remains the CLI and client input model. Its process ID selects the entry and `to_process_request()` normalizes the inputs before submission. An HTTP execution route already obtains the ID from the URL and passes the existing `ProcessRequest` body through.
- `submit()` validates inputs before acceptance and returns a run handle once accepted. Each adapter translates its backend's input validation errors into `gavicore.execution.InvalidProcessRequest` with a caller-facing message. The service maps that exception to HTTP 400 and registers only accepted runs. Execution failures after acceptance appear in the run's status.
- `get_results()` may perform I/O to read published outputs. Consumers check for `successful` first. A local adapter publishes successful status together with usable results. If a dismissed run is removed from the service, late completion cannot put it back.
- `request_cancel()` requests cancellation. The run can continue until its backend honors the request. The service owns the OGC dismissal response and retention policy. The Python adapter keeps the current cooperative cancellation and queued-future cancellation behavior.

## Python implementation

1. Reuse the workflow definitions and authoring decorators on `main`. Rename
   the Python step type `Process` to `WorkflowStep`. Make
   `procodile.WorkflowRegistry` a read-only `Mapping[str, Workflow]` whose
   `main` and `process` decorators register workflows. Expose a live
   `ProcessCatalog` as `registry.process_catalog`. Each catalog lookup derives
   a fresh description with the registered workflow ID, the main step's
   inputs, and the terminal user step's outputs.
2. Change `Job.create()` to take a `Workflow` and bind inputs using its main
   step. Have `Job.run()` call `Workflow.run()` directly. Keep schema defaults,
   Python argument binding, `JobContext` injection, callbacks and cancellation
   behavior. Use the workflow mapping for the Procodile CLI's local execution
   and the catalog for listing and describing processes. Keep the current
   flags, commands, `get_process_registry` configuration key and exit code 1
   on job failure.
3. Add `gavicore.execution` and bind Python workflows to it with
   `procodile.WorkflowProcess`. Its `submit()` calls
   `Job.create(workflow, request, job_id=job_id)` and translates Pydantic
   input validation errors into `InvalidProcessRequest`. On successful
   validation, it passes the prepared job and original request to the
   scheduler. Procodile owns the scheduler interface because it accepts a
   Python `Job`. Wraptile supplies the worker-pool implementation.

## Wraptile integration

Expose a gavicore registry internally as `LocalService.executables`. Accept an `executables=` registry from extensions and adapt existing Python registry inputs to a live mapping of `WorkflowProcess` instances at the service boundary. Keep the existing `process_registry=` configuration path and Python authoring access during migration. The adapter resolves each workflow at lookup time so later decorator registrations are visible. Listing and describe operations read `entry.description`.

Keep the identity of a supplied Python registry even when it is empty.
Registrations added after service construction must appear in subsequent
lookups.

The execute route looks up the entry, allocates a unique service job ID, calls `submit(request, job_id=...)`, and stores the returned `ProcessRun` by job ID. Use an allocator that does not derive IDs from the current number of runs, since dismissal can remove entries. Job list, status, results, and dismissal operate on retained run handles. The HTTP layer keeps the existing not-found, invalid input, result-not-ready, failed and dismissed responses.

The local adapter owns the future and publishes the completed status and results together. Threads run the prepared job. The scheduler gives spawned workers the service reference, workflow ID, original request and job ID so they can reconstruct the job and return status and results to the parent. Pool selection, configuration and worker import requirements remain part of the local implementation. Later status and result requests use the run handle even if the registry entry has changed.

### Submitting a process and retrieving results

The service uses the same submission and result flow for Python workflows and
extension backends.

```mermaid
sequenceDiagram
    actor Client
    participant Service as Wraptile service
    participant Registry as ProcessRegistry
    participant Process as ExecutableProcess
    participant Run as ProcessRun

    Client->>Service: POST /processes/{id}/execution
    Service->>Registry: Look up the process ID
    Registry-->>Service: ExecutableProcess
    Service->>Service: Allocate a job ID
    Service->>Process: submit(request, job_id)
    alt Inputs rejected
        Process-->>Service: InvalidProcessRequest
        Service-->>Client: HTTP 400
    else Accepted
        Process-->>Service: ProcessRun
        Service->>Service: Retain the run by job ID
        Service->>Run: get_info()
        Run-->>Service: JobInfo
        Service-->>Client: HTTP 201 with JobInfo
    end

    opt Client requests results for an accepted run
        Client->>Service: GET /jobs/{jobId}/results
        Service->>Service: Look up the retained run
        Service->>Run: get_info()
        Run-->>Service: JobInfo
        alt Run succeeded
            Service->>Run: get_results()
            Run-->>Service: JobResults
            Service-->>Client: JobResults
        else Run is pending, failed, or dismissed
            Service-->>Client: Error for the current job status
        end
    end
```

### Scheduling a local Python workflow

`WorkflowProcess` prepares the job in Procodile. The local scheduler in
Wraptile controls the pool, reconciles worker completion, and publishes the
status and results through the run handle.

```mermaid
sequenceDiagram
    participant Process as WorkflowProcess
    participant Job as Procodile Job
    participant Scheduler as Wraptile local scheduler
    participant Worker
    participant Run as Local run adapter

    Process->>Job: Job.create(workflow, request, job_id)
    Job-->>Process: Prepared Python job
    Process->>Scheduler: Submit the prepared job and original request
    alt Thread pool
        Scheduler->>Worker: Queue the prepared job
    else Process pool
        Scheduler->>Worker: Queue service reference, workflow ID, request, and job ID
    end
    Scheduler-->>Process: ProcessRun on acceptance

    alt Thread pool
        Worker->>Job: Run the prepared job
    else Spawned process
        Worker->>Worker: Import the service and look up the workflow
        Worker->>Job: Recreate and run the Python job
    end
    Job-->>Worker: Final status and any results
    Worker-->>Scheduler: Worker completion
    Scheduler->>Run: Publish final status and results together
```

## Appligator integration

After registry lookup and local execution have migrated, generalize the
existing `Generator` plug-in interface. Replace `resolve_registry(reference)`
with `resolve_source(reference)`. A generator defines the source type returned
by its resolver and accepted by `generate(source, ...)`. The CLI passes the
reference to the selected generator and forwards the resolved source and
options to generation. Keep the generator entry point group, Airflow command
forms and CLI options.

`AirflowGenerator.resolve_source()` resolves installed registry names and
`module:attribute` references to workflow definitions. Its
`generate()` takes a `Mapping[str, Workflow]`. A generator that only needs
descriptions could choose a `ProcessCatalog` as its source. Future EOAP
package generation and CWL-to-Airflow generation can each define a source
appropriate to the artifacts they produce.

## Migration from `main`

| Existing use | Migration |
| --- | --- |
| `procodile.ProcessRegistry()` and the authoring decorators | Use `procodile.WorkflowRegistry()` with the same decorators. |
| `registry.get_workflow(id)` and `registry.workflows()` | Use `registry[id]` and the workflow mapping itself. |
| `registry[id].description` and other OGC metadata access through the facade | Type the consumer as `gavicore.execution.ProcessCatalog` and supply `registry.process_catalog` or another description mapping. |
| `Job.create(registry[id], request)` with a `Process` facade | Pass the `Workflow` from the workflow mapping to `Job.create()`. |
| Code that lists and submits executable processes | Type the consumer as `gavicore.execution.ProcessRegistry` and bind workflow definitions to the execution backend. |
| Installed registry names and `module:attribute` references | Use `WorkflowRegistry.resolve_reference()`. Keep `eozilla.procodile.process_registries` and accept legacy and new registry exports. Unwrap legacy exports without copying their workflows. |
| An Appligator plug-in that implements `resolve_registry()` or takes a registry in `generate()` | Implement `resolve_source()` and declare the type passed to `generate()`. |

For limited compatibility, keep `procodile.ProcessRegistry` constructible as a
deprecated wrapper. It delegates authoring and workflow access to a shared
`WorkflowRegistry` and returns the callable facade from mapping lookups, as on
`main`. Provide `procodile.Process` and `procodile.process.Process` as
deprecated aliases for `WorkflowStep`. Warn at the caller's location when an
alias is imported, the legacy registry is constructed, or its resolver is
called explicitly. Document the import, job and generator migrations in the
changelog.

## EOAP migration

These examples illustrate a future execution backend for design review.
The first Eozilla implementation uses the Python backend.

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

In `LocalEoapService.__init__`, type the deployed registry as a registry of `EoapProcess` definitions, such as the existing `LocalEaopRegistry`. Bind `self.executables = EoapExecutables(process_registry, self._start_eoap)` and keep `self.runs: dict[str, ProcessRun] = {}`. The execute route submits through the live map. Map a missing entry to HTTP 404 and `InvalidProcessRequest` to HTTP 400.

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
from pydantic import ValidationError

from gavicore.execution import InvalidProcessRequest


def _start_eoap(
    self, process: EoapProcess, request: ProcessRequest, job_id: str
) -> ProcessRun:
    with self._pin_package(process, job_id) as pinned:
        try:
            job = Job.create(
                pinned,
                request,
                cwl_runner=self.cwl_runner,
                job_id=job_id,
                persistency_directory=self.persitency_directory,
            )
        except ValidationError as error:
            raise InvalidProcessRequest(str(error)) from error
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
- **Procodile** covers single-step and multi-step authoring, workflow lookup, live descriptions,
  legacy lookup and warnings, both registry reference forms, and CLI exit status on job failure.
- **Wraptile** covers describe, submit, status, results and dismissal through HTTP for Python
  jobs and for an executable registry supplied by an extension. Confirm HTTP 400 and no
  retained run on rejected input. Exercise unknown processes and jobs, pending results,
  execution failure, and both pool modes. Cover registrations added to a supplied empty
  registry and unique job IDs across dismissal. Confirm that a late worker result cannot
  reinsert a dismissed run.
- **Appligator** generates DAGs with the expected Python callable references from workflows
  resolved through either reference form. A generator with an independently defined source
  type can be selected and invoked through the same CLI.
- **Later EOAP migration** deploys a packed CWL, describes and runs it, then replaces or undeploys it while an earlier run is queued. A new submission sees the change and the earlier run still uses its pinned package. Exercise both pools, status, successful results, dismissal and artifact cleanup.

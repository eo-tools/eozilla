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

The existing EOAP service in `eozilla-cwltool` is the reference for a later
adapter to the Gavicore execution contracts. A future CWL-to-Airflow generator
would resolve CWL definitions as its own source independently of that adapter.

## Starting point on `main`

| Area | Behavior on `main` | Proposed change |
| --- | --- | --- |
| Procodile definitions | `ProcessRegistry` stores `Workflow` objects. Mapping lookup returns a callable `Process` facade whose function runs the whole workflow. `get_workflow()` and `workflows()` expose the definitions. | Make the definitions the primary lookup on `WorkflowRegistry`. Expose public process descriptions in a separate catalog. |
| Python job execution | `Job.create()` takes the facade. The Procodile CLI and Wraptile use it to start a Python job. | Prepare and run jobs directly from the `Workflow` and its main step. |
| Wraptile service | The local service submits to thread or process pools and keeps Python jobs and their results. | Submit through an executable-process registry and retain run handles. Supply a scheduling function for Python jobs and manage worker pools in Wraptile. |
| Appligator generation | Generator discovery and selection are already in place. `Generator.resolve_registry()` supplies a Procodile registry. Airflow then reads workflow definitions from it. | Give each generator a source type and let it resolve that source. Airflow takes a mapping of Python workflows. |

A **process** is an OGC API resource. A **workflow** is a Python definition
that Procodile can execute. A **workflow step** is a Python callable and its
execution metadata. Source names such as `Process` in the baseline refer to
the current Python API.

## Ownership

| Package | Responsibility |
| --- | --- |
| **gavicore** | Public execution interfaces and shared OGC models. All consumers and extensions import the contracts from `gavicore.execution`. |
| **procodile** | Owns Python workflow authoring, `Job` and `JobContext`, and the adapter that validates requests and prepares Python jobs. The adapter takes a scheduling function. |
| **wraptile** | Owns OGC routes, job IDs, run retention and dismissal, and HTTP error mapping. The service submits through `ExecutableProcess` and reads status and results through `ProcessRun`. Wraptile supplies the Python scheduling function, manages worker pools, and reconciles worker results. |
| **appligator** | Owns the `Generator` interface, plugin discovery, and the generation CLI. Each generator declares and resolves its own source. The Airflow generator consumes Python workflow definitions. A future EOAP generator can declare the source it needs to produce an application package. |
| **cuiman** | Owns the OGC API clients and job monitoring. Uses Gavicore request and response models over HTTP. |
| **eozilla-cwltool** | Owns CWL package validation, deployment storage and access policy, CWL execution and runtime configuration, and artifact management. A future adapter would implement the Gavicore execution interfaces. |

### Key relationships

#### From process ID to run (Gavicore)

The registry looks up a reusable process definition. Each accepted submission
returns a handle for that execution.

```mermaid
classDiagram
    direction TB
    class ProcessRegistry
    class ExecutableProcess {
        <<interface>>
    }
    class ProcessRun {
        <<interface>>
    }
    ProcessRegistry --> ExecutableProcess : lookup by ID
    ExecutableProcess ..> ProcessRun : submit returns
```

#### Two views of registered workflows (Procodile)

The registry supplies Python definitions. Its live catalog derives a public
process description from the same workflow on each lookup.

```mermaid
classDiagram
    direction TB
    WorkflowRegistry --> Workflow : lookup by ID
    WorkflowRegistry --> ProcessCatalog : live view
    ProcessCatalog --> ProcessDescription : lookup by ID
```

#### A generator chooses its source (Appligator)

`Generator` lets each implementation resolve the source it needs. Airflow uses
Python workflow definitions so its DAG tasks can reference the step callables.

```mermaid
classDiagram
    direction TB
    class Generator {
        <<abstract>>
        +resolve_source(reference)
        +generate(source)
    }
    AirflowGenerator --|> Generator
    AirflowGenerator ..> Workflow : reads definitions
```

#### Keeping track of accepted runs (Wraptile)

After submission, `LocalService` uses the retained handle to serve status,
results, and dismissal. Those operations only need the job ID.

```mermaid
classDiagram
    direction TB
    LocalService --> "0..*" ProcessRun : retains by job ID
```

#### Reading job status (Cuiman)

Both client variants read the same Gavicore status model from the OGC HTTP API.

```mermaid
classDiagram
    direction TB
    Client ..> JobInfo : get_job
    AsyncClient ..> JobInfo : get_job
```

## Public contract

`ProcessRegistry` uses Python's read-only `Mapping` interface so consumers can list
executable processes and look them up by ID using ordinary mapping operations.
A dictionary or a live view over a deployment registry can supply that
interface. Authoring and deployment operations belong to the owning registry.
`ProcessCatalog` is the description-only mapping for consumers that need
metadata. A catalog derived from a registry can be a live view with descriptions
obtained on lookup.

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
- `submit()` validates inputs before acceptance and returns a run handle once accepted. Each adapter prepares work in the form its backend accepts and translates input validation errors into `gavicore.execution.InvalidProcessRequest` with a caller-facing message. The service maps that exception to HTTP 400 and registers only accepted runs. Execution failures after acceptance appear in the run's status.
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
   `procodile.WorkflowProcess`. Its constructor takes a workflow and a
   scheduling callable, stored as `self.schedule`. Its `submit()` prepares the
   job with `Job.create(workflow, request, job_id=job_id)` and translates
   Pydantic input validation errors from job preparation into
   `InvalidProcessRequest`. Once validation succeeds, it returns the result
   of `self.schedule(job, request)`.

The callable takes the prepared job and the original request. It queues the
job and returns a `ProcessRun` once the queue accepts it.

```python
from collections.abc import Callable

ScheduleJob = Callable[[Job, ProcessRequest], ProcessRun]
```

## Wraptile integration

Expose a gavicore registry internally as `LocalService.executables`. Accept an `executables=` registry from extensions and adapt existing Python registry inputs to a live mapping of `WorkflowProcess` instances at the service boundary. Keep the existing `process_registry=` configuration path and Python authoring access during migration. The adapter resolves each workflow at lookup time so later decorator registrations are visible. Listing and describe operations read `entry.description`.

When adapting a Python workflow, `LocalService` passes its bound scheduling
method to the adapter. The method uses the service's configured worker pool.

```python
WorkflowProcess(workflow, schedule=self._schedule_python_job)
```

Keep the identity of a supplied Python registry even when it is empty.
Registrations added after service construction must appear in subsequent
lookups.

The execute route looks up the entry, allocates a unique service job ID, calls `submit(request, job_id=...)`, and stores the returned `ProcessRun` by job ID. Use an allocator that does not derive IDs from the current number of runs, since dismissal can remove entries. Job list, status, results, and dismissal operate on retained run handles. The HTTP layer keeps the existing not-found, invalid input, result-not-ready, failed and dismissed responses.

The local run adapter owns the future and publishes the completed status and
results together. For a thread, `_schedule_python_job()` queues the prepared
job. For a spawned worker, it queues the service reference, workflow ID,
original request and job ID so the worker can reconstruct the job and return
status and results to the parent. Later status and result requests use the
run handle even if the registry entry has changed.

### Accepting or rejecting a submission

Wraptile uses the same submission flow for Python workflows and extension
backends. A rejected request creates no retained run.

```mermaid
sequenceDiagram
    actor Client
    participant Service as Wraptile
    participant Process as ExecutableProcess

    Client->>Service: POST /processes/{id}/execution
    Service->>Service: Look up process and allocate job ID
    Service->>Process: submit(request, job_id)
    alt Inputs rejected
        Process-->>Service: InvalidProcessRequest
        Service-->>Client: HTTP 400
    else Accepted
        Process-->>Service: ProcessRun
        Service->>Service: Retain the run by job ID
        Service-->>Client: HTTP 201 with JobInfo
    end
```

### Retrieving results for a retained run

The retained handle supplies both the status snapshot and the results.

```mermaid
sequenceDiagram
    actor Client
    participant Service as Wraptile
    participant Run as ProcessRun

    Client->>Service: GET /jobs/{jobId}/results
    Service->>Service: Find run by job ID
    Service->>Run: get_info()
    Run-->>Service: JobInfo
    alt Run succeeded
        Service->>Run: get_results()
        Run-->>Service: JobResults
        Service-->>Client: JobResults
    else Another job status
        Service-->>Client: Error for the current status
    end
```

### Scheduling a local Python workflow

`WorkflowProcess.submit()` validates the request and prepares the Python job.
It calls the injected `_schedule_python_job` method, which queues work in
Wraptile's worker pool and returns a concrete `ProcessRun` implementation on
acceptance. `submit()` returns that same run handle to `LocalService`, which
retains it by job ID.

```mermaid
sequenceDiagram
    participant Service as LocalService
    participant Process as WorkflowProcess
    participant Scheduler as Wraptile scheduler
    participant Worker as Worker pool

    Service->>Process: Inject _schedule_python_job
    Service->>Process: submit(request, job_id)
    Process->>Process: Validate inputs and prepare Python job
    Process->>Scheduler: schedule(job, request)
    alt Thread pool
        Scheduler->>Worker: Queue the prepared job
    else Process pool
        Scheduler->>Worker: Queue reference, IDs, and request
    end
    Scheduler-->>Process: ProcessRun on acceptance
    Process-->>Service: Return the same ProcessRun
    Service->>Service: Retain the run by job ID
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
`generate()` takes a `Mapping[str, Workflow]`. It builds DAG parameters
from the workflow's input descriptions. Workers resolve each step callable
from the module and qualified name recorded in its DAG task. A generator
that only needs descriptions could choose a `ProcessCatalog` as its source.
Future EOAP package generation and CWL-to-Airflow generation can each define
a source appropriate to the artifacts they produce.

## Migration from `main`

| Existing use | Migration |
| --- | --- |
| `procodile.ProcessRegistry()` and the authoring decorators | Use `procodile.WorkflowRegistry()` with the same decorators. |
| `registry.get_workflow(id)` and `registry.workflows()` | Use `registry[id]` and the workflow mapping itself. |
| `registry[id].description` and other OGC metadata access through the facade | Type the consumer as `gavicore.execution.ProcessCatalog` and supply `registry.process_catalog` or another description mapping. |
| `Job.create(registry[id], request)` with a `Process` facade | Pass the `Workflow` from the workflow mapping to `Job.create()`. |
| Code that lists and submits executable processes | Type the consumer as `gavicore.execution.ProcessRegistry`. For Python workflows, wrap each `Workflow` in a `WorkflowProcess` with the backend's scheduling callable. |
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

## Integration with `eozilla-cwltool`

The roadmap proposes harmonizing the duplicated process, job, and registry
code. The shared Gavicore contracts give the Python and CWL services a common
way to discover, submit, and track work. Procodile and `eozilla-cwltool` can
keep the code that prepares and executes their respective jobs. Compare the
existing EOAP interfaces with these contracts before moving shared code into
core. Once both backends use the contracts, evaluate which run-handling code
can be shared in Wraptile.
[Proposed roadmap](https://github.com/eozilla/eozilla-cwltool/blob/df4d130bced1d267485f7fa77126ae9b53f2f43b/docs/development-roadmap.md#harmonization-with-the-core-eozilla-repository)

| Roadmap area | Fit with the execution interfaces |
| --- | --- |
| Process descriptions and input models | `ExecutableProcess` exposes the OGC description and submission. `EoapProcess` owns CWL-to-OGC schema conversion and creation of its Pydantic input model. |
| Jobs, runners, and runtime configuration | The EOAP adapter returns a `ProcessRun` backed by its existing `Job`. The job uses `Runner.run()` to execute CWL. Runner configuration belongs to `eozilla-cwltool`. |
| Registry persistence and access management | `ProcessRegistry` gives execution consumers a read-only view over the EOAP registry. The EOAP service owns deployment CRUD and applies its access policy at the service boundary. The registry owns storage and transaction semantics. |
| Service and artifact lifecycle | `LocalEoapService` continues to use `ServiceBase` and `DruService`. The CWL service owns stage-in, output selection, publication, and cleanup through its job and artifact manager. The run handle exposes status and `JobResults`. |

Core implementation starts with the Python adapter and exercises the shared
contract with an extension-supplied executable. Adopting it in the EOAP
service is a follow-up. The roadmap's runtime configuration, STAC handling,
result publication, access management, and OGC conformance work belong in
`eozilla-cwltool` and can proceed independently. For example, the EOAP adapter
can expose the currently supported results through `ProcessRun`. As the
service adds output filtering and remote publication, a successful run exposes
`JobResults` with the requested outputs and usable published references.

The examples use the current `eozilla_eoap` import namespace and file-backed
registry in `eozilla-cwltool`. The EOAP service continues to read the deployed
package directly when serving the formal package response.
[EOAP process](https://github.com/eozilla/eozilla-cwltool/blob/main/src/eozilla_eoap/procolike/eoap_process.py) · [EOAP registry](https://github.com/eozilla/eozilla-cwltool/blob/main/src/eozilla_eoap/procolike/local_eoap_registry.py) · [EOAP service](https://github.com/eozilla/eozilla-cwltool/blob/main/src/eozilla_eoap/service/eoap_service.py)

### Migration code for the executable registry

Add the following adapter in the EOAP service package once the gavicore
contracts exist. `EoapExecutables` provides the `ProcessRegistry` view over
`LocalEaopRegistry`. Each lookup wraps the currently deployed `EoapProcess` with
`start`, the service's extracted job factory and scheduler. The deployment
endpoints write to `LocalEaopRegistry`, so subsequent lookups see replacements
and removals.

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

The current worker re-resolves by process ID, and the runner reads
`process.source` during execution. Before accepting a run, the adapter must
retain the selected deployment and its self-contained packed CWL. Future
deployment request formats can resolve to the same packed CWL representation.
[EOAP worker](https://github.com/eozilla/eozilla-cwltool/blob/main/src/eozilla_eoap/service/eoap_service.py#L495) · [CWL runner](https://github.com/eozilla/eozilla-cwltool/blob/main/src/eozilla_eoap/cwltool/runner.py#L263)

The example below is for a single service instance using `LocalEaopRegistry`.
It uses a service-local lock shared by deploy, replace, undeploy, and snapshot
creation. The object's identity stands for the deployment selected at lookup.
A stale selection raises a conflict before acceptance and the caller can retry.
A missing entry follows the service's 404 path. With the roadmap's planned
database-backed registry, acquire a stable deployment revision and coordinate
its retention with the registry's replacement and removal transactions. The
worker must be able to read that revision's CWL until the run finishes.

`copyfile()` snapshots the CWL bytes for the run. `dataclasses.replace()`
creates a new `EoapProcess` with that snapshot's URI. The registry entry keeps
its deployed URI. The new instance shares the input model class and description,
which the job reads during execution.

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
  Verify that valid input passes the prepared job and original request to the scheduling callable
  and returns its run handle. Verify that invalid input raises `InvalidProcessRequest` before
  calling it.
- **Wraptile** covers describe, submit, status, results and dismissal through HTTP for Python
  jobs and for an executable registry supplied by an extension. Confirm HTTP 400 and no
  retained run on rejected input. Exercise unknown processes and jobs, pending results,
  execution failure, and both pool modes. Cover registrations added to a supplied empty
  registry and unique job IDs across dismissal. Confirm that a late worker result cannot
  reinsert a dismissed run.
- **Appligator** generates DAGs with the expected Python callable references from workflows
  resolved through either reference form. A generator with an independently defined source
  type can be selected and invoked through the same CLI.
- **Later `eozilla-cwltool` adapter** deploys a packed CWL through the existing
  EOAP service, describes and submits it through the executable view, and reads
  status and results through `ProcessRun`. Replace or undeploy the package
  while an earlier run is queued. A new submission sees the committed change
  and the earlier run still uses its pinned package. Exercise both pools,
  dismissal, and artifact cleanup.

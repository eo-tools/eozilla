# Decouple process registries from Python execution

Handover for the implemented [Eozilla #278](https://github.com/eo-tools/eozilla/issues/278) refactoring, based on the generator interface introduced in [PR #276](https://github.com/eo-tools/eozilla/pull/276). The [glossary](GLOSSARY.md) defines process, workflow, and workflow step.

## Goal

Separate process discovery, generator inputs, and local Python job preparation. Before this refactoring, Wraptile used a callable object for both discovery and job creation. Appligator's base `Generator` required the concrete process registry, and the Airflow generator used that registry to read the workflow graph and derive Python function references. [Registry](procodile/src/procodile/registry.py) · [Generator](appligator/src/appligator/generator.py) · [Airflow conversion](appligator/src/appligator/airflow/ir.py) · [Airflow worker](appligator/src/appligator/airflow/run_step.py)

The refactoring changes the interfaces directly and migrates callers in the workspace. CWL-to-Airflow remains a future feature. A CWL generator can use the generator interface to resolve a packed CWL document and entry point as its source. [EOAP example project](https://github.com/eo-tools/eozilla-eoap)

## Process registry lookup

- `ProcessRegistry` is a read-only `Mapping[str, ProcessDescription]`. The registry key matches `description.id` and an unknown key raises `KeyError`.
- The description uses the main step's inputs and the terminal step's outputs. A main-only workflow uses its main step for both. Workflow dependency validation determines the terminal step.
- Each lookup returns a fresh description, so a later `.step()` registration is reflected in subsequent lookups.
- The Procodile CLI and Wraptile use this mapping for process discovery. [Registry](procodile/src/procodile/registry.py) · [Procodile CLI](procodile/src/procodile/cli/cli.py) · [Wraptile LocalService](wraptile/src/wraptile/services/local/local_service.py)

## Generator sources

`Generator[S, P]` declares a source type alongside the parameter specification for options. `resolve_source(reference)` returns the source that `generate(source, /, ...)` accepts. The CLI loads the plugin, resolves the reference, and forwards the source and options. It reports resolution errors against the source argument. [Generator](appligator/src/appligator/generator.py) · [CLI](appligator/src/appligator/cli.py)

```python
source = generator.resolve_source(reference)
generator.generate(source, **options)
```

- A metadata generator can accept a plain mapping of descriptions.
- The existing Airflow generator can resolve a Python registry reference to a mapping of its existing `Workflow` objects. It uses their step dependencies and Python function references to build its current Airflow IR. Generated tasks pass the module and qualified name to `run_step.py`, which resolves and calls the function at runtime. Supplying the workflow explicitly preserves the information needed for DAG and image generation. [Airflow generator](appligator/src/appligator/airflow/generator.py) · [Airflow conversion](appligator/src/appligator/airflow/ir.py)
- A future CWL generator can use a packed CWL document as its source. It can define its own lowering to Airflow when that feature is implemented.

## Local workflow execution

`get_workflow(id)` returns the Python `Workflow`. Each Python function and its execution metadata are represented by a `WorkflowStep`. `Job.create` takes the workflow and request and prepares inputs using the main step's Python binding. `Job.run` injects `JobContext`, invokes the workflow, and wraps its normalized outputs in `JobResults`. [Job](procodile/src/procodile/job.py) · [Workflow](procodile/src/procodile/workflow.py) · [WorkflowStep](procodile/src/procodile/workflow_step.py)

```python
description = registry[process_id]
workflow = registry.get_workflow(process_id)
job = Job.create(workflow, request, job_id=job_id)
```

The Procodile CLI, Wraptile's local submission handler, and its spawned worker use this path. Wraptile validates requests before submission and returns HTTP 404 for an unknown process or HTTP 400 for an invalid request. Threads run the prepared job. Spawned workers re-import the service and reconstruct the job from the service reference, workflow ID, request, and job ID. [Wraptile LocalService](wraptile/src/wraptile/services/local/local_service.py)

## Verification

- `pixi run test-procodile` passed 156 tests, and `pixi run test-wraptile` passed 134 with four skipped. Tests cover description isolation, late step registration, job input validation, `JobContext`, and both worker modes.
- `pixi run test-appligator` passed 171 tests, including the metadata-only generator and the multistep Airflow DAG test. It reported the same seven CLI failures as before the refactoring. The renderer emits invalid Python for schema keys such as `x-ui-order`. [DAG parameter renderer](appligator/src/appligator/airflow/renderer.py)
- `pixi run checks` and the strict documentation build passed.

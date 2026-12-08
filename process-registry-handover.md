# Decouple process registries from Python execution

Implementation handover for [Eozilla #278](https://github.com/eo-tools/eozilla/issues/278), based on the generator interface introduced in [PR #276](https://github.com/eo-tools/eozilla/pull/276).

## Goal

Separate process discovery, generator inputs, and local Python job preparation. Today `ProcessRegistry` projects a workflow into a `Process` by copying the main step and replacing its function with `workflow.run`. Wraptile uses that object for both discovery and job creation. Appligator's base `Generator` is typed to the same concrete registry. The Airflow generator uses the registry to read the workflow graph and derive module and qualified names for the functions that its worker calls. [Registry](procodile/src/procodile/registry.py) · [Generator](appligator/src/appligator/generator.py) · [Airflow conversion](appligator/src/appligator/airflow/ir.py) · [Airflow worker](appligator/src/appligator/airflow/run_step.py)

Eozilla is pre-1.0, so change the interfaces directly and migrate callers in the workspace. CWL-to-Airflow is a future feature and a design scenario for this refactoring. A future generator should be able to resolve a packed CWL document and entry point as its source. This work covers the Eozilla interfaces. [EOAP example project](https://github.com/eo-tools/eozilla-eoap)

## 1. Return descriptions from registry lookup

- Change `ProcessRegistry` to expose `Mapping[str, ProcessDescription]` using the existing Gavicore model. The registry key matches `description.id` and an unknown key raises `KeyError`.
- Project the public inputs from the main step and the public outputs from the terminal step. A main-only workflow uses its main step for both. Reuse the existing dependency validation when identifying the terminal step.
- Return description values independently of the Python step objects. Ensure a lookup made before a later `.step()` registration cannot leave stale output metadata.
- Route Procodile CLI listing and description commands and Wraptile's process discovery through this mapping. [Registry](procodile/src/procodile/registry.py) · [Procodile CLI](procodile/src/procodile/cli/cli.py) · [Wraptile LocalService](wraptile/src/wraptile/services/local/local_service.py)

## 2. Let each generator resolve its own source

Give `Generator` a type parameter for its source alongside the existing parameter specification for options. Make `resolve_source(reference)` return the source type that `generate(source, /, ...)` accepts. The CLI loads the plugin, passes the source reference to it, and forwards the resolved source and options. Keep source resolution errors attributable to the CLI argument. [Generator](appligator/src/appligator/generator.py) · [CLI](appligator/src/appligator/cli.py)

```python
source = generator.resolve_source(reference)
generator.generate(source, **options)
```

- A metadata generator can accept a plain mapping of descriptions.
- The existing Airflow generator can resolve a Python registry reference to a mapping of its existing `Workflow` objects. It uses their step dependencies and Python function references to build its current Airflow IR. Generated tasks pass the module and qualified name to `run_step.py`, which resolves and calls the function at runtime. Supplying the workflow explicitly preserves the information needed for DAG and image generation. [Airflow generator](appligator/src/appligator/airflow/generator.py) · [Airflow conversion](appligator/src/appligator/airflow/ir.py)
- A future CWL generator can use a packed CWL document as its source. It can define its own lowering to Airflow when that feature is implemented.

## 3. Prepare local jobs from Python workflows

Use the existing explicit workflow lookup for execution. `Job.create` takes the Python workflow and request and prepares inputs using the main step's Python binding. `Job.run` injects `JobContext` and invokes the workflow. Remove the registry's callable facade and use the same public description projection for discovery and job result handling. [Job](procodile/src/procodile/job.py) · [Workflow](procodile/src/procodile/workflow.py)

```python
description = registry[process_id]
workflow = registry.get_workflow(process_id)
job = Job.create(workflow, request, job_id=job_id)
```

Use this path in the Procodile CLI, Wraptile's local submission handler, and its spawned worker. Validate requests before submission and preserve the service's 404 and 400 responses. Threads run the prepared job. Spawned workers re-import the service and reconstruct the job from the service reference, process ID, request, and job ID. [Wraptile LocalService](wraptile/src/wraptile/services/local/local_service.py)

## Implementation order and verification

1. **Land steps 1 and 3 together.** Update in-workspace callers of `registry[id]` and `Job.create`. Cover main-only and multistep descriptions, registration after an initial lookup, and description isolation. Exercise Python defaults, Pydantic model inputs, explicit and ambient `JobContext`, and both Wraptile worker modes.
2. **Land step 2 next.** Exercise an installed test generator whose resolver returns a description mapping without Python callables or jobs. Verify source resolution errors and generator options through the CLI. Cover the existing Airflow generator with a multistep Python workflow and check the emitted dependencies and function references. Update the Procodile and Appligator usage docs and changelog.
3. **Run the package checks separately.** Use `pixi run test-procodile`, `pixi run test-wraptile`, `pixi run test-appligator`, and `pixi run checks`. The investigation baseline was 155 passing Procodile tests, 133 passing Wraptile tests with four skipped, and 171 passing Appligator tests with seven CLI failures. The investigation reproduced invalid generated Python for schema keys such as `x-ui-order`. Compare the Airflow test results against that baseline. [DAG parameter renderer](appligator/src/appligator/airflow/renderer.py)

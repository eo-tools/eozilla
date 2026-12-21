# Appligator Usage

## Installation

Eozilla Appligator is distributed by the Python package `appligator`.
Depending on your package manager, use one of the following:

```bash
pip install appligator
```

```bash
conda install appligator
```

```bash
pixi add appligator
```

## Overview

Appligator takes a [Procodile](../procodile/index.md) `ProcessRegistry` and
transforms its workflows into artifacts that can be run by workflow orchestrators.
Currently Appligator targets [Apache Airflow](https://airflow.apache.org/) and
produces two kinds of output:

- **Airflow DAG files** — standalone Python DAG definitions ready to drop into
  an Airflow DAGs folder, with each workflow step executed as a
  `KubernetesPodOperator` task.
- **Docker images** — container images carrying your workflow code and its
  dependencies (optional, controlled by `--skip-build` / `--no-skip-build`).

---

## Usage Recipe

### 1. Define a process registry

Follow the [Procodile usage guide](../procodile/usage.md) to create a
`ProcessRegistry` with one or more workflows. For example, in
`my_app/processes.py`:

```python
from procodile import ProcessRegistry

registry = ProcessRegistry()

@registry.main(id="my_workflow")
def my_workflow(path: str, factor: float = 1.0) -> dict:
    ...
```

### 2. Generate Airflow DAG files

Pass the installed registry name or a direct `module.path:attribute` reference
to `appligator` and choose a destination DAGs folder.
[Publishing a process registry](../procodile/usage.md#publishing-a-process-registry)

```commandline
appligator generate airflow my_app.processes:registry \
    --dags-folder /path/to/airflow/dags \
    --image-name myrepo/myimage:latest
```

The existing `appligator my_app.processes:registry` form also selects Airflow.
Run `appligator generator --help` or `appligator generate --help` to list installed
generators with a short description of each.
Run `appligator generate airflow --help` for the supported options.

For each process in the registry, Appligator writes a standalone Python DAG
file to `--dags-folder`. The file name defaults to `<process_id>.py`; use
`--dag-name` to override it. With multiple processes and a custom name, each
file gets a `<dag-name>_<process_id>.py` suffix.

### 3. Build the Docker image

By default, `--skip-build` is active and no image is built. To build the image
as part of the same run, add `--no-skip-build`:

```commandline
appligator generate airflow my_app.processes:registry \
    --dags-folder /path/to/airflow/dags \
    --image-name myrepo/myimage:latest \
    --no-skip-build
```

For production, build a pixi-based image separately using
[`appligator.airflow.gen_dockerfile.generate`](gen_dockerfile.md).
This produces a lean, reproducible two-stage image and lets you control when
and how the build happens (e.g. in a CI pipeline).

## Registering a generator

Subclass `appligator.GeneratorConfig` to define the generator's settings.
Declare that model as `config_type` and implement `generate(registry, config)`.
Appligator reads `--config-file` as YAML and validates the merged settings using
the selected generator's model before calling `generate`.

Appligator derives flags and their help text from the config fields and their
descriptions. For example, `output_folder` becomes `--output-folder`.
Use `Annotated` with `typer.Option` or `typer.Argument` to customize names,
parsing, or positional arguments. Use `CliInput` from `appligator.config` when
a field needs a different CLI input type. For example, Airflow's node selector
accepts repeated `key=value` strings and converts them to a dictionary.
`CliInput(None)` keeps a field available in YAML and Python only.
Appligator provides the process registry argument, `--config-file`, and
`--version` for every generator. Explicit command-line arguments, configured
environment variables (`typer.Option(envvar=...)`), and interactive prompt values
override YAML settings. Command-line values take precedence over environment
variables. If no explicit value or YAML setting is provided, the model default
applies.
Generator fields called `config_file` or `version` get `--generator-config-file`
or `--generator-version` by default. Custom option names must leave
`--config-file` and `--version` available for Appligator.

```python
from pydantic import Field

from appligator import Generator, GeneratorConfig
from procodile import ProcessRegistry


class ListProcessesConfig(GeneratorConfig):
    prefix: str = Field(default="", description="Filter by process ID prefix.")


class ListProcesses(Generator[ListProcessesConfig]):
    """List processes in the registry."""

    config_type = ListProcessesConfig

    def generate(
        self, registry: ProcessRegistry, /, config: ListProcessesConfig
    ) -> None:
        for process_id in registry:
            if process_id.startswith(config.prefix):
                print(process_id)


generator = ListProcesses()
```

Register the instance in the generator package's `pyproject.toml`.

```toml
[project.entry-points."eozilla.appligator.generators"]
list-processes = "my_package.cli:generator"
```

To migrate an existing generator, move the generation settings into a
`GeneratorConfig` subclass and declare its type on the generator. Move any
Typer annotations to the corresponding config fields and read settings from the
config object in `generate`. The entry point continues to export a generator
instance.

After installing the package, `appligator generate --help` lists
`list-processes` with the first line of its class docstring. Run
`appligator generate list-processes --help` to see its full description,
arguments, and options.
[Typer command options](https://typer.tiangolo.com/tutorial/commands/options/)

Appligator calls `resolve_registry(reference)` with the first CLI argument.
The default implementation accepts installed registry names and direct
`module.path:attribute` references. Override the method to accept custom
references and return a `ProcessRegistry`. You can delegate standard references
to `super().resolve_registry(reference)`. Raise `ValueError` or `TypeError` to
report a lookup failure on the CLI.

## Kubernetes configuration

Appligator forwards several Kubernetes settings to every generated
`KubernetesPodOperator` task.

### Resource requests and limits

```commandline
appligator my_app.processes:registry \
    --image-name myrepo/myimage:latest \
    --cpu-request 500m --memory-request 1Gi \
    --cpu-limit 2 --memory-limit 4Gi
```

### Secrets

Inject Kubernetes secrets as environment variables into every pod.
The flag is repeatable:

```commandline
appligator my_app.processes:registry \
    --image-name myrepo/myimage:latest \
    --secret-name app-credentials \
    --secret-name other-secret
```

### Persistent Volume Claims

Mount a PVC into every pod using `name:claim_name:mount_path`. Repeatable:

```commandline
appligator my_app.processes:registry \
    --image-name myrepo/myimage:latest \
    --pvc-mount output:my-output-pvc:/mnt/output
```

### ConfigMaps

Mount a ConfigMap using `name:config_map_name:mount_path` or
`name:config_map_name:mount_path:sub_path`. Repeatable:

```commandline
appligator my_app.processes:registry \
    --image-name myrepo/myimage:latest \
    --config-map-mount settings:app-settings:/app/settings.yaml:settings.yaml
```

### Node selector

Pin every pod to a specific node pool using `key=value` pairs. Repeatable:

```commandline
appligator my_app.processes:registry \
    --image-name myrepo/myimage:latest \
    --node-selector pool=airflow-workers-big
```

### Tolerations

Add Kubernetes tolerations to every pod using the format
`key:operator[:value[:effect]]`. Repeatable:

```commandline
appligator my_app.processes:registry \
    --image-name myrepo/myimage:latest \
    --toleration airflow/component:Equal:worker:NoSchedule
```

---

## Using a config file

For repeated or production runs it is more practical to keep all options in a
versioned YAML file rather than spelling them out on the command line every time.

Create an `appligator-config.yaml` next to your workflow code:

```yaml
dags_folder: dags
skip_build: true
image_name: myrepo/myimage:latest
dag_name: my_workflow

secret_names:
  - app-credentials

cpu_request: 500m
memory_request: 1Gi
cpu_limit: "1"
memory_limit: 2Gi

pvc_mounts:
  - name: output
    claim_name: output-pvc
    mount_path: /mnt/output

config_map_mounts:
  - name: app-settings
    config_map_name: app-settings
    mount_path: /opt/pixi/app_settings.yaml
    sub_path: app_settings.yaml   # omit to mount the whole ConfigMap as a directory

node_selector:
  pool: airflow-workers-big

tolerations:
  - key: airflow/component
    operator: Equal
    value: worker
    effect: NoSchedule
```

Then run:

```commandline
appligator my_app.processes:registry --config-file appligator-config.yaml
```

Any flag supplied explicitly on the command line overrides the corresponding
value from the file:

```commandline
appligator my_app.processes:registry \
    --config-file appligator-config.yaml \
    --image-name myrepo/myimage:dev
```

All fields in the config file are optional. An empty file (or a file
containing only `{}`) is valid and simply means "no defaults".

In Python, construct an `AirflowConfig` from `appligator.airflow.config`
or pass its class to `appligator.config.load_config(path, AirflowConfig)`.
Pass the resulting model to `AirflowGenerator.generate(registry, config)`.

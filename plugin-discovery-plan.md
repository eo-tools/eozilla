# Eozilla plugin discovery plan

`gavicore.util.dynimp.get_extensions` loads all registered classes in an
entry-point group. Wraptile and Procodile use `load_extension` to load a single
named instance. [Issue #274](https://github.com/eo-tools/eozilla/issues/274)

## Deferred named lookup for classes

Given an entry-point group, a plugin name, and an expected base class, look up
matching registrations before importing any plugin.

- If no registration matches, report the requested group and name.
- If multiple registrations match, report the conflicting registrations and
  their distributions when available.
- If exactly one registration matches, load only that entry point and validate
  its class against the expected base class.

Test that missing and duplicate names are diagnosed before imports and that an
unloadable registration elsewhere in the group does not block a valid lookup.

## Proposed Appligator generator commands

Today, `appligator <registry> [OPTIONS]` generates an Airflow DAG for each
process in the registry. It accepts both installed registry names and direct
`module:registry` references. It uses `--skip-build` by default, can also build
images with `--no-skip-build`, and gives explicit CLI options precedence over
YAML defaults. The current CLI and its config model both know about Airflow and
Kubernetes options. [Appligator usage](docs/appligator/usage.md)

### CLI and option ownership

Expose each generator as a command under `appligator generate`. List installed
names in `appligator generate --help` and show a generator's typed options,
defaults, and help under `appligator generate <name> --help`.

```console
appligator generate --help
appligator generate airflow --help
appligator generate airflow my_processes --dags-folder ./dags
appligator generate airflow my_processes --dags-folder ./dags --build-image --image-name myrepo/workflows:v1
```

Appligator owns command selection and discovery. Each generator provides a
Typer command adapter that declares and validates its own arguments and options
and calls its Python generation method. The Airflow adapter exposes options such as
`--dags-folder`, `--dag-name`, and Kubernetes settings. A generator for another
format can declare its own input, such as a notebook path. This keeps options
available through the common CLI and scoped to the generator that understands
them. [Typer subcommands](https://typer.tiangolo.com/tutorial/subcommands/add-typer/)

### Registration and loading

Use `eozilla.appligator.generators` as the entry-point group. Register one
`airflow` generator for the existing Airflow implementation.
Keep the Python generation interface independent of Typer so a caller can pass
a source and typed options and receive the generated artifact references.
Registry-based generators can reuse `ProcessRegistry.resolve_reference()`.
Allow each generator to declare which source types it accepts.
[Generator contract in issue #269](https://github.com/eo-tools/eozilla/issues/269)

Read entry-point metadata to list generator names and resolve the selected name
before loading its command adapter. Report unknown, duplicate, or unloadable
generators with the relevant name. Keep general help and `--version` usable
without Airflow or other generator imports. Test this explicitly because Click's
default group help can resolve lazy subcommands to obtain their descriptions.
[Click lazy subcommands](https://click.palletsprojects.com/en/stable/complex/#what-triggers-lazy-loading)

### Airflow DAGs and runtime images

Generate a DAG for each process in the registry. By default, the DAGs refer to
the image selected by `--image-name`, YAML configuration, or the generator
default. With `--build-image`, build that image once for the whole registry and
use the same image reference in every generated DAG.

Assemble the build context in a temporary directory for each invocation and
clean it up when the build ends. Include the main functions, workflow steps,
and runtime dependencies of all processes in the registry. Preserve importable
package paths so workflows from different packages can share the image. Finish
the build before writing DAG files. The generator can then report the image
reference alongside the DAG paths.

### Airflow compatibility and extraction

- Keep `appligator <registry> [OPTIONS]` as an Airflow compatibility invocation.
  The core CLI forwards this form to the installed `airflow` generator. Its
  adapter preserves existing flags, YAML precedence, and DAG filenames. Map
  `--no-skip-build` to the same registry-wide build as `--build-image`.
- Reserve `generate` for the new command group. Plan to support
  `appligator [OPTIONS] -- generate` if an installed registry uses that name.
- Move all Airflow code to the separate `eo-tools/eozilla-airflow` repository.
  Move the generator registration, CLI adapter, configuration models, DAG
  rendering, image and Dockerfile builders, task runner, Wraptile service, and
  Airflow-specific tests and demos. Appligator core owns the generic generator
  interface, discovery, and command routing. Users install the external plugin
  for either Airflow invocation. [Airflow extraction in issue #203](https://github.com/eo-tools/eozilla/issues/203)
- At extraction, replace the workspace-relative DAG folder default with the
  plugin's default. Prefer an explicit `--dags-folder`, then
  `AIRFLOW__CORE__DAGS_FOLDER` when set, then `./dags`.

### Verification

- Verify discovery using an independently installed test generator with its own
  option. Exercise general help, generator-specific help, option validation, and
  generation. Use a broken, unselected registration to verify lazy loading.
- Exercise both Airflow CLI forms with a multi-process registry. Check the
  prebuilt-image path, one build for the complete registry when requested, and
  a consistent image reference across the generated DAGs. Check that a failed
  image build leaves existing DAG files intact.
- After extraction, verify that general help, `--version`, and other generators
  work in an environment without the Airflow plugin. Airflow invocations should
  identify the missing plugin and explain how to install it.

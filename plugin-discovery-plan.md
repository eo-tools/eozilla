# Eozilla plugin discovery plan

`gavicore.util.dynimp.get_extensions` loads all registered classes in an
entry-point group. Wraptile and Procodile use `load_extension` to load a single
named instance. [Issue #274](https://github.com/eo-tools/eozilla/issues/274)

## Appligator generator commands

Today, `appligator <registry> [OPTIONS]` generates an Airflow DAG for each
process in the registry. It accepts both installed registry names and direct
`module:registry` references. It uses `--skip-build` by default, can also build
images with `--no-skip-build`, and gives explicit CLI options precedence over
YAML defaults. The Airflow callback and its config model own the Airflow and
Kubernetes options. [Appligator usage](docs/appligator/usage.md)

### CLI and option ownership

Expose each generator as a command under `appligator generate`. List installed
names in `appligator generate --help` and show a generator's typed options,
defaults, and help under `appligator generate <name> --help`.

```console
appligator generate --help
appligator generate airflow --help
appligator generate airflow my_processes --dags-folder ./dags
appligator generate airflow my_processes --dags-folder ./dags --no-skip-build
```

Appligator owns command selection and discovery. Each generator registers a
Typer callback that declares its arguments and options and calls its Python
generation code. The Airflow callback exposes options such as
`--dags-folder`, `--dag-name`, and Kubernetes settings. A generator for another
format can declare its own input, such as a notebook path. This keeps options
available through the common CLI and scoped to the generator that understands
them. [Typer subcommands](https://typer.tiangolo.com/tutorial/subcommands/add-typer/)

### Registration and loading

Use `eozilla.appligator.generators` as the entry-point group. Register one
`airflow` generator for the existing Airflow implementation.
The entry-point target is the typed CLI callback. Generators own their
programmatic interfaces and accepted sources. Registry-based generators can use
`ProcessRegistry.resolve_reference()`.
[Generator contract in issue #269](https://github.com/eo-tools/eozilla/issues/269)

Read entry-point metadata to list generator names and resolve the selected name
before loading its command adapter. Report unknown, duplicate, or unloadable
generators with the relevant name. Keep general help and `--version` usable
without Airflow or other generator imports. Test this explicitly because Click's
default group help can resolve lazy subcommands to obtain their descriptions.
[Click lazy subcommands](https://click.palletsprojects.com/en/stable/complex/#what-triggers-lazy-loading)

### Airflow DAGs and runtime images

Generate a DAG for each process in the registry. The existing `--skip-build`
default uses the image selected by `--image-name`, YAML configuration, or the
generator default. `--no-skip-build` invokes the existing image builder in the
per-process DAG loop. Both command forms run the same Airflow callback.

### Airflow compatibility and extraction

- Keep `appligator <registry> [OPTIONS]` as an Airflow compatibility invocation.
  The core CLI forwards this form to the installed `airflow` generator. Its
  adapter preserves existing flags, YAML precedence, and DAG filenames.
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
- Exercise both Airflow CLI forms. Check DAG output with the default
  `--skip-build` and verify that `--no-skip-build` calls the existing builder.
- After extraction, verify that general help, `--version`, and other generators
  work in an environment without the Airflow plugin. Airflow invocations should
  identify the missing plugin and explain how to install it.

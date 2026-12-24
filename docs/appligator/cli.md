# Appligator CLI

Generate various application formats from your processes.

Use `generator --help` or `generate --help` to list installed generators.
Passing a process registry directly selects Airflow for compatibility with
existing commands.

**Usage**:

```console
$ appligator [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `--version`: Show version and exit.
* `--install-completion`: Install completion for the current shell.
* `--show-completion`: Show completion for the current shell, to copy it or customize the installation.
* `--help`: Show this message and exit.

**Commands**:

* `generate`: Generate artifacts with an installed...
* `generator`: Generate artifacts with an installed...

## `appligator generate`

Generate artifacts with an installed generator.

**Usage**:

```console
$ appligator generate [OPTIONS] GENERATOR [ARGS]...
```

**Options**:

* `--help`: Show this message and exit.

**Commands**:

* `airflow`: Generate Airflow 3+ DAGs from the given process registry.

### `appligator generate airflow`

**Usage**:

```console
$ appligator generate airflow [OPTIONS]
```

**Options**:

* `--help`: Show this message and exit.

## `appligator generator`

Generate artifacts with an installed generator.

**Usage**:

```console
$ appligator generator [OPTIONS] GENERATOR [ARGS]...
```

**Options**:

* `--help`: Show this message and exit.

**Commands**:

* `airflow`: Generate Airflow 3+ DAGs from the given process registry.

### `appligator generator airflow`

**Usage**:

```console
$ appligator generator airflow [OPTIONS]
```

**Options**:

* `--help`: Show this message and exit.

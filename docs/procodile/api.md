# Procodile API

The Procodile Python API is provided by the `procodile` package.

::: procodile.ProcessRegistry

::: procodile.Workflow
    options:
      members:
        - description
        - main_step
        - step

::: procodile.WorkflowStep

`procodile.Process` and the former import path `procodile.process.Process` are
deprecated aliases for `procodile.WorkflowStep`. Accessing the top-level alias
or importing the old module emits a `DeprecationWarning`.

::: procodile.Job

::: procodile.JobContext

::: procodile.JobCancelledException

::: procodile.cli.new_cli

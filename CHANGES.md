## Changes in version 0.5.0 (in development)

### Enhancements

- **Cuiman** client now supports submitting new processes to a running service
  as defined by OGC API - Processes - Part 2: Deploy, Replace, Undeploy draft
  specification. The addressed service must support the new endpoints and
  HTTP methods defined in the draft specification, otherwise HTTP 405 will
  be returned. Additionally, mutable processes can be replaced, deleted
  and their formal description queried in the form of an OGC Application
  Packages. This comes with the restriction that only processes encoded as
  Earth Observation Applicatoin Packages (CWL + additional metadata) are
  supported as of now. (#219)

- Established a plugin architecture based on standard entry points. (#274)
  The following entry points have been introduced and can now be used to 
  specify Eozilla extensions by a plugin package's `pyproject.toml`:
  - **Cuiman** discovers job result openers through entry point
    `eozilla.cuiman.job_result_readers`. (#270) 
  - **Wraptile** discovers services through `eozilla.wraptile.services`.
    Wraptile registers its existing local testing service as `testing`, so it
    can be started with `wraptile run -- testing`. (#272)
  - **Procodile** and **Appligator** discover used process registries through 
    `eozilla.procodile.process_registries`. (#271)
  - **Appligator** discovers generators through `eozilla.appligator.generators`.
    Entry points export `appligator.Generator` instances that receive a resolved
    process registry and can override registry resolution. Airflow is available
    under `appligator generate airflow`. Registry-first invocations still select
    Airflow. (#269)

- The **Cuiman** client's opener API has been revised. (#243)
  The changes are  

  - `Client` and `AsyncClient` now use `read_job_result()`.
    Their `open_job_result()` methods remain temporarily as deprecated helpers
    that forward calls and emit `DeprecationWarning`.

  - Breaking API changes: imports move from
    `cuiman.api.opener` to `cuiman.api.reader`, with reader class and error 
    names. Configuration uses `extra_job_result_readers`, 
    `register_job_result_reader()`, and `get_job_result_reader_registry()`. 
    `JobOptions.opener_options` becomes `reader_options`. 
    No other compatibility aliases are provided.
    See the [reader guide](docs/cuiman/guides/readers.md).

  - Custom readers implement `accept_job_result()` and `read_job_result()`; 
    path readers implement `read_path_like()`. Each concrete
    reader, including subclasses, must declare a unique `reader_id`. Callers 
    can select a reader with `reader_id`; inherited `option_policy` continues 
    to govern backend options independently of reader identity.

  - `Client` and `AsyncClient` accept already retrieved `JobResults`, 
    selecting an output without polling, process lookup, refetching the result
    document, or modifying the supplied results. Reusing the original result 
    object preserves available URL context for relative STAC links, including 
    across clients. A sole output is selected automatically; multiple outputs 
    require `output_name`.

  - When `read_job_result()` is called with a `data_type` it either returns a 
    compatible value or raises `JobResultReadError`.
    Unsupported representation conversions, such as a Zarr dataset result to 
    `data_type=pandas.DataFrame`, will raise.

  - `read_job_result()` uses media types ahead of filename suffixes when 
    choosing readers. Explicit `engine` options override inferred defaults; 
    unsupported overrides raise. Zarr dataset reads infer the xarray `"zarr"` 
    engine and preserve lazy loading.

### Fixes

- **Wraptile CLI** now shows the service argument metavar and service-specific
  options in the top-level `--help` usage.

- **Procodile** now exits with status 1 when an `execute-process` job is not successful.
  The job status and error message are still available as JSON on stdout (#280).

- **Cuiman** now checks keyring backend availability before storing
  credentials. If no usable backend is available, it uses an in-memory store
  and warns when saving credentials so login can proceed on headless
  systems. Credential reads and logout do not emit this warning.
  Credentials are lost when the process exits and cannot be reused
  by separate CLI invocations. The CLI displays a clean warning on stderr;
  Python callers receive a filterable `SecretStoreFallbackWarning`. (#257)

- **Cuiman** allows its app to connect when a service's landing page returns
  HTTP 404 but authenticated process discovery works. A warning identifies the
  missing required landing page without claiming service conformance.

- **Cuiman and Eozilla App** now report actionable errors when upstream API
  redirects or changes to the app's connection settings would bypass Cuiman's
  authenticated API proxy. Redirects are blocked before the browser can encounter
  misleading CORS errors, and connection recovery preserves the proxy URL and
  Python-managed authentication. (#258)

- **Cuiman's Eozilla App** now opens the bounding-box map for process inputs
  declared as four-number arrays with `format: bbox` and no explicit widget.
  The GUI generation guide documents both ways to select the map editor.
  (#265, [eozilla-app #114](https://github.com/eozilla/eozilla-app/issues/114))

### Other Changes

- The repo's GitHub organsisation name changed from `eo-tools` to `eozilla`.
  Links have been updated accordingly.
- Updated dependency `pixi-pycharm = ">=0.0.12"` to fix Pixi's PyCharm integration
  for Windows OS.
- Added `./.github/CODEOWNERS` file.
- Updated dependency `authlib >=1.9.1,<2` (was `>=1.8,<1.9`) to pick up
  security fixes, including CVE-2026-96760.
- Re-aligned description of schema from generation with the
  implementation in [`eozilla-app`](https://github.com/eozilla/eozilla-app). (#262)


## Changes in version 0.4.0

- **Appligator** now formats generated Airflow DAG source through the `pyruff`
  Python API, including DAGs produced through the direct `gen_workflow_dag()` API.

- Restructured **Gavicore** and **Wraptile** around 
  OGC API – Processes Part 1: Core and Part 2: Deploy, Replace, 
  Undeploy. (#168)
  This is a breaking change: former module paths and package-level class 
  exports are removed without compatibility aliases: 
  - Split Gavicore models and service interfaces into 
    `gavicore.models.core|dru` and `gavicore.service.core|dru` modules, 
    retaining shared error helpers.
  - Split Wraptile routes into `wraptile.routes.core|dru`, with the 
    application-package response class alongside DRU routes.

- **Cuiman** opens selected inline or linked STAC results as native PySTAC Items,
  ItemCollections, Collections, and Catalogs through the optional `stac` extra.
  Job-result selection preserves raw outputs, requires `output_name` when results
  are ambiguous, and retains valid null selections. Both clients also open an
  exact PySTAC Asset through their configured readers without job lookup or
  metadata rediscovery. Asset readers validate supported `x-options`, xarray-assets,
  and AWS Storage hints; receiving-client hooks provide scoped reader options and
  S3 access without exposing credentials in metadata or errors. Applications can
  compose the built-in STAC opener with ordered, isolated transformations.
  Wraptile's local testing service provides inline and linked STAC processes with
  HTTP-served Zarr/CSV products, demonstrated by a guide, runnable example, and
  notebook. Resolves #217.

- **Procodile** no longer drops $ref schema references when building process 
  descriptions. (#239)

- **Cuiman and Eozilla App** now support runtime branding and configuration. (#244)
  Customize the `title`, `favicon`, header `icon`, and `icon_position` 
  through `ClientConfig.branding`; local images are served through authenticated 
  endpoints. 
  See the [runtime configuration guide](docs/eozilla-app/runtime-configuration.md).

- Profiles saved by **Cuiman CLI's** `configure` command now omit settings equal 
  to class defaults while retaining public authentication metadata. 

- **Cuiman Applications** with complete defaults can now set
  `require_config_file = False` to log in without first running `configure` or
  creating a profile file; keyring credentials are reused across commands.
  Python API calls still allow missing files. The `ClientConfig.create()`
  argument `require_file` is renamed to `require_config_file`.

- Updated **Cuiman** with the [app v0.3.0](https://github.com/eozilla/eozilla-app/releases/tag/v0.3.0),
  including multiple improvements.

## Changes in version 0.3.1

- Updated **Cuiman** with the [app v0.2.1](https://github.com/eozilla/eozilla-app/releases/tag/v0.2.1)
  that fixes map editor rendering in dark mode. 


## Changes in version 0.3.0

### Enhancements

The **Cuiman** client has been largely enhanced:

- Now supporting application branding in login guidance, notebook links,
  browser debug messages, and app-launch errors through optional
  `ClientConfig.display_name` and `cli_name` class metadata. CLI recovery messages
  use the name passed to `new_cli()`, with neutral wording where branding is
  unavailable. Custom-version output in **Cuiman** and **Wraptile** now includes
  the branded command name while retaining the underlying library version.

- Client applications build on Cuiman can now select an isolated `ClientConfig` 
  namespace through `Client`, `AsyncClient`, and `new_cli(config_type=...)`. 
  Application field defaults, profile paths, schemas, dotenv/environment settings, 
  and result extensions no longer require mutating global `ClientConfig` defaults.
  Configuration sources resolve once and consistently across Python clients,
  CLI commands, and launched apps.
  Custom job result opener classes can be declared statically through the
  subclass's `extra_job_result_openers` iterable.

- We now share one authentication lifecycle across the Python API, CLI,
  and launched app. Persistent Authlib HTTPX2 clients handle OAuth2 password and
  client-credentials grants and OIDC authorization code with PKCE, including
  expiry, refresh, signing, and revocation. Processing requests authenticate
  lazily without prompting; explicit `login()` permits prompts or browser login.
  `client.token` returns a snapshot of the live OAuth token. App requests borrow
  the same client and observe its refreshed credentials.

- Credentials are now kept in the operating-system keyring, scoped to the
  configuration profile and processing API URL. `cuiman configure` stores public
  settings; `cuiman login` and `cuiman logout` manage credentials for Basic, static
  tokens, API keys, proprietary login, OAuth2, and OIDC. Login reuses credentials
  by default, with `--force`, `--no-input`, and `--no-browser` controls. Explicit
  saving reports failures; optional refresh saves warn while retaining the live
  token. OIDC logout revokes tokens when the provider supports it. (#205)

- The authentication configuration uses distinct nested models and typed
  OAuth2 grants. Configure reuses current public defaults and rejects options
  unrelated to the selected authentication type. OAuth2/OIDC use one complete
  `oauth_token` mapping; static tokens, proprietary login, and API keys retain
  their purpose-specific settings. (#176)

- Client app launches now keep processing-service credentials on the
  Cuiman app server. The browser exchanges a short-lived, single-use `launch`
  code for an HttpOnly session cookie and makes same-origin requests through
  the app-server proxy. The initial URL no longer carries timestamp or
  WebSocket parameters; after the exchange it retains only a non-sensitive
  `cuiman=1` marker, so reloading preserves Cuiman mode. The WebSocket URL is
  derived from the browser-visible app URL, including Jupyter Server Proxy
  path prefixes. Login and OAuth credentials are resolved server-side; neither
  authentication headers nor service configuration are put in the app URL or
  browser storage. Cuiman manages sign-out in this mode. This is a breaking
  protocol change: the legacy `service` query parameter is no longer
  supported. (#198)

- The documentation has been updated to provide maintained Cuiman API, App, CLI, 
  and result opener guides with reusable, tested examples and static screenshots. 
  Examples follow the current authentication, App, and built-in opener interfaces. 
  The strict MkDocs build no longer copies or renders notebooks; original 
  notebooks remain available for independent exploration.


### Fixes

- Fixed Mermaid diagram rendering in the markdown documentation.

- Several fixes have been applied to the **Cuiman** client:

  - It defers client configuration, authentication, and notebook imports
    until a CLI command needs them. Help, version output, and command discovery
    no longer load the client runtime. Public Python API imports remain supported.

  - It now registers its Pillow image opener by default and gives it
    precedence over xarray for supported images, including PNG and JPEG job
    results. Explicit requests for an xarray dataset remain supported.

  - It resolves fresh configuration sources once and preserves resolved
    snapshots when wrapping clients or applying overrides. Explicit default-valued
    settings keep their precedence; required application fields and input aliases
    work through the shared resolver. Keyring lookup can be requested after an
    earlier secret-free resolution without rereading sources. CLI configuration
    preserves saved application fields. Dotenv filtering uses Pydantic Settings'
    namespace and extra-field policies (requires version 2.14.2 or later).

  - Errors occurring in notebooks now remain visible as structured API errors 
    without crashing and disabling IPython's custom exception handler.

  - It detects deprecated or illegal configuration files through parsing
    and model validation, including customized client schemas. Invalid files now
    produce one actionable `configure` message without exposing their contents.
    Removed legacy-field heuristics; files that validate are accepted, while writes
    continue to omit credentials.

  - The configuration now fails with an actionable message when a prompt
    needs a terminal, avoiding hangs in notebook commands such as `!cuiman configure`.
    Fully specified commands still work without a terminal; notebook users can
    also invoke the configuration prompts directly through Python.

  - It now replaces previous authentication settings when a configuration
    source explicitly selects `auth_type`. Python client overrides no longer
    inherit incompatible fields such as a saved `login_url` when selecting OIDC.
    Matching keyring tokens are retained after resolving a complete auth override.

  - It serializes API and app requests on their shared client, preventing
    duplicate concurrent login or refresh operations. Close waits for active
    requests. Cancelling a queued async login, close, or logout leaves the active
    client's credentials untouched; once logout starts, local cleanup and closure
    finish even if provider revocation fails or is cancelled.

  - It's launched-app proxy now rejects path-traversal segments, so a
    browser request cannot escape the configured processing API base path.

  - The app proxy now retains the API root's trailing slash, matching
    Python client requests. This fixes app connection failures with HTTP 404 when
    a processing service distinguishes paths such as `/process` and `/process/`.

  - Added missing `ipython` dependency. (#188)

### Other changes

- **Cuiman** makes a breaking authentication configuration and helper-API change.
  OAuth2/OIDC require a client ID and replace separate access/refresh-token fields
  with `oauth_token`. The redundant `use_bearer` field and CLI switch are removed;
  static/proprietary tokens use an optional `access_token_header` instead.
  Incompatible profiles must be configured again and credentials saved by login.
  One-shot OAuth/OIDC helpers, `TokenResult`, and custom renewal machinery are
  removed in favor of the client lifecycle. Processing-service 401 responses are
  no longer renewed and replayed, and failed refresh does not fall back to a
  password grant. See [authentication](docs/cuiman/authentication.md) for details.

- Updated installation instructions. (#189)

- Enabled ruff's `TC010` check, which rejects annotations such as
  `x: "Foo" | None` that are invalid at runtime on Python versions before 3.14.


## Changes in version 0.2.0

### Enhancements

**Wraptile** enhancements:

- The wraptile's Airflow service now supports OAuth2 service-to-service
  authentication for the wraptile-Airflow hop, against any OIDC-compliant
  identity provider. When `OIDC_TOKEN_URL` and `OIDC_CLIENT_ID` are set, it
  performs a **two-step token exchange**: it mints a `client_credentials` token
  at the identity provider, then exchanges it at Airflow's `/auth/token` for an
  **Airflow-issued** JWT, which authenticates the actual API calls. The Airflow
  JWT is cached and refreshed shortly before expiry, independently of the
  provider token. Falls back to the existing username/password flow against
  Airflow's native token endpoint when those env vars are unset. Token retrieval
  lives in the new `wraptile.services.airflow.tokens` module.

**Cuiman** enhancements:

- Added an experimental CLI command `cuiman generate-client NAME` that generates 
  the Python code for a client service-specific, higher-level client functions.
  The generated classes have methods that directly represent the processes 
  of the currently configured processing service. (#115) 
- Replaced the [Panel](https://panel.holoviz.org/)-based GUI by a modern
  web interface, the [Eozilla App](https://github.com/eozilla/eozilla-app).
  - Updated `notebooks/cuiman-gui.ipynb` to demonstrate new app-based GUI.
  - Added subpackage `cuiman.app` that implements the new app-based GUI.
  - Added PyPI dependency [`remotestate`](https://pypi.org/project/remotestate/) 
    that allows for interactivity between Python and the app's UI state.
- The app GUI also works in remote JupyterLab and JupyterHub deployments when
  [`jupyter-server-proxy`](https://jupyter-server-proxy.readthedocs.io/) is
  available: `client.show_app()` routes its local app server and loopback URLs
  from its client configuration through the Jupyter proxy, including when
  opening the app in a browser. Local notebook use is unchanged. (#172)

**Gavicore** enhancements:

- The `gavicore.model.ApiError` docstrings have been improved and made consistent
  with [RFC7807](https://datatracker.ietf.org/doc/html/rfc7807). The function
  `create_api_error` in the new module `gavicore.service.errors` can be used to 
  build compliant instances. (#163)

### Fixes

- Fixed test isolation in `cuiman`'s client tests: the default-transport tests
  no longer read the developer's real `~/.eozilla/config`, which could inject a
  logged-in token into the request headers and fail the assertion that an
  unauthenticated client sends none. (#167)
- The **wraptile** job cancellation operation (`DELETE /jobs/{jobId}`) now returns a job info with 
  state `"dismissed"`, no matter whether the job was successfully terminated or really already ended 
  (which may take a while). This behaviour is specified by the OGC Api - Processes - Part 1: Core. 
  So the Eozilla interpretation of this status is a weaker "cancellation requested". (#174)

### Other changes

- Simplified the root Pixi task definitions by flattening cmd-only tasks.
- We require `typer >=0.26` and no longer depend on `click`. 
  See https://typer.tiangolo.com/tutorial/click/.
- Fixed typing in `gavicore.uitil.cli.AliasedGroup` wrt `typer >=0.26.8`.
- GitHub CI is now also performed for branches named `feature/**`.

Most other changes relate to the replacement of the Panel-based UI: 

- Removed deprecated `wraptile.gui.*` 
- Removed deprecated `gavicore.ui` (actually _moved_ to https://github.com/bcdev/schema2ui)
- Removed also `gavicore.util` modules that where only used by the former panel UI:
  - gavicore.util.json
  - gavicore.util.text
  - gavicore.util.undefined
 - Updated documentation accordingly
 - Regenerated CLI docs
 - No longer requiring `panel`, `param`, and other dependencies such as `datamodel-code-generator`.


## Changes in version 0.1.2

### Enhancements

- **Appligator** enhancements:
  - It now supports node selectors and tolerations for generated pods via
    `--node-selector key=value` and `--toleration key:operator[:value[:effect]]` CLI
    options (both repeatable and configurable via `appligator-config.yaml`).
  - In `run_step.py`: function resolution now delegates to
    `gavicore.util.dynimp.import_value` for consistent dynamic-import error
    handling, keeping only the procodile-specific Workflow-registry fallback as
    bespoke logic.
  - Updated Appligator documentation accordingly.
- Added `ImageOpener` to **Cuiman**'s job result opener framework, supporting
  all PIL-compatible image formats from both local paths and S3-compatible
  object storage (via the optional `s3fs` package).
- Documented the release process. (#149)

- **Wraptile** defines the routes needed to support the Deployment, Replacement,
  Undeployment (Deletion) and formal description of processes as described by
  the OGC API - Processes - Part 2: Deploy, Replace, Undeploy draft specification
  - wraptile's fastapi app instance is now loaded eagerly, i.e. a call to `get_service`
    is performed on startup to trigger the dependency injection when a DRU-capable
    service implementation is detected
  - added new routes and HTTP methods:
    - HTTP POST to `/processes`
    - HTTP PUT to `/processes/{processId}`
    - HTTP DELETE to `/processes/{processId}`
    - HTTP GET to `/processes/{processId}/package`
  - add a new reponse class `OgcApplicationPackageResponse`

- **Gavicore** defines the interface and models needed to implement a DRU
  compliant service accepting CWL-encoded processes

### Fixes

- Fixed **Cuiman**'s automatic app display selection to detect an initialized
  IPython interactive shell, instead of only checking whether IPython is
  installed. (#130)

### Other changes

For upcoming **Cuiman 0.2.0** we decided to no longer use the `panel` library
for the Cuiman GUI. Therefore, the following items have been deprecated and will 
be removed in Eozilla 0.2.0:

- the `gavicore.ui` package and the `schema2ui` tool,
- the `cuiman.gui` package,
- the `ClientConfig` hook methods,
  - `accept_process()`, 
  - `accept_input()`, and
  - `is_advanced_input()`. 


### Enhancements

- Added new **Cuiman** CLI tool (`cuiman generate-client`) to generate higher-level 
  client functions for given service. The command generates both a sync and async
  Python API of the currently configured service. (#115) 
  

## Changes in version 0.1.1

### Enhancements

- Users can now store and reload process requests using the Cuiman GUI. (#40)
- Wraptile server enhancements:
  - Optional and unset properties are now excluded from JSON responses. (#108)
  - CORS is configured so that the server can be accessed from browsers 
    running web apps (enforcing token auth, disallowing cookies auth). (#107)
  - Wraptile's Airflow service now maps Airflow DAG `Param` definitions to
    OGC process input descriptions, so `cuiman`'s GUI renders input fields
    (including type, title, description, default value, and nullable object params)
    for Airflow-backed processes.

### Fixes

- Addressed various regressions in the new `gavicore` GUI generator. (#101)
- Added missing API docs to `docs/cuiman/api.md` (deployed shortly after 0.1.0 release)
- Fixed the PyPI release workflow (applied shortly after 0.1.0 release)
- Fixed nullable input fields showing an empty label in the `cuiman` GUI.
- Fixed test `appligator\tests\airflow\test_gen_dockerfile.py` failing on Windows OS.

### Other changes

- Python version is **python >=3.11** in all workspaces.
- Adjusted list of authors in all workspaces.
- Added a context diagram to documentation index page and README.
- Removed prefix.dev authorization parameters from CI workflow. (#103)
- All model classes in `gavicore.models` are now extensible, i.e., not 
  restricted to their defined attributes. (#110)


## Changes in version 0.1.0

### Enhancements

- Enhanced **Cuiman** authentication with full OAuth2 Resource Owner Password
  Credentials (ROPC) support, including automatic token refresh and improved
  `cuiman configure` usability (#59):
  - Added `client_id`, `client_secret`, and `grant_type` fields to `AuthConfig`
    with corresponding `--client-id` / `--client-secret` CLI options.
  - Added automatic token refresh: when a `refresh_token` is available,
    `cuiman` refreshes expired access tokens on 401 responses and retries the
    request, for both sync and async clients. Refresh tokens are persisted to
    the config file alongside access tokens.
  - Environment variables (prefixed `EOZILLA_`) are now surfaced as pre-filled
    defaults during `cuiman configure`. This allows admins to pre-configure
    fields like `EOZILLA_API_URL`, `EOZILLA_AUTH_URL`, `EOZILLA_CLIENT_ID`,
    and `EOZILLA_USE_BEARER` (e.g. via Kubernetes secrets in JupyterHub
    deployments), so users only need to confirm or override the values and
    provide their password.
  - Made `client_secret` optional for OAuth2 public clients that do not
    require a client secret.

- The **Gavicore** package has been enhanced by a new _UI generator_ which 
  converts OGC API - Process descriptions (or OpenAPI Schema) into user 
  interfaces for editing input parameters:
  - Added a new extendable UI generation framework in `gavicore.ui`.
  - The framework itself does not enforce a dedicated widget library, 
    but it can be configured to output UIs for any Python widget library. 
  - Support for UI generated with the [Panel](https://panel.holoviz.org/) 
    library is inbuilt as it is used in the Cuiman GUI.
  - Dropped subpackage `cuiman.gui.component`.
  - Added a pixi tool to demonstrate and debug generated UIs from 
    OpenAPI Schema: `pixi run schema2ui`.

- Enhanced the **Appligator** package with Dockerfile generation and 
  improved Airflow DAG generation:
    - Added `appligator.airflow.gen_dockerfile.generate` for Jinja2-template-based
      Dockerfile generation. Produces a two-stage pixi build with support for
      non-editable local package installs. The runtime base image is configurable
      via `base_image` (default: `debian:bookworm-slim`).
    - Added `--skip-build` flag to the `appligator` CLI to skip Docker image
      building and only generate DAG files, using the provided `--image-name` directly.
      Skipping the build is now the default; use `--no-skip-build` to opt in to building.
    - Updated `appligator.airflow.run_step` with `coerce_inputs` (casts Airflow
      Jinja string params to their declared types) and `_XComEncoder` (serialises
      Pydantic models and other non-JSON-native objects for XCom output).
    - Added `--secret-name` option to inject Kubernetes secrets as environment
      variables into every generated pod (repeatable). 
    - Added resource requests and limits support via four new CLI options
      (`--cpu-request`, `--memory-request`, `--cpu-limit`, `--memory-limit`).
    - Added volume support via two new model types (`PvcMount`, `ConfigMapMount`) and
      two new repeatable CLI options:
        - `--pvc-mount name:claim_name:mount_path` mounts a PersistentVolumeClaim.
        - `--config-map-mount name:config_map_name:mount_path[:sub_path]` mounts a
          ConfigMap, with optional `sub_path` for single-file mounts.
    - Added `--config-file PATH` option to load all Kubernetes options from an
      `appligator-config.yaml` file (`image_name`, `dag_name`, `secret_names`,
      resource fields, `pvc_mounts`, `config_map_mounts`). CLI flags take
      precedence over file values.
  
- The **Cuiman** client package has been enhanced by _job result openers_,
  which ease working with the results of a process job (#65):
    - Client classes now have a method 
      `open_job_result(job_id, **options)` that is used to open the results 
      of a job. Both sync and async versions of the method are available in 
      `cuiman.Client` and `cuiman.AsyncClient`. 
    - Applications can customize how job results are opened by  
      adding their application-specific openers using the new 
      `register_job_result_opener(opener)` in class `cuiman.ClientConfig`.
    - Added a new `notebooks/cuiman-openers.ipynb` that demonstrates a
      custom opener. 
    - Added a new section in Cuiman usage documentation.
    - Added some default openers for `xarray.Dataset`, 
      `pandas.DataFrame`, and `geopandas.GeoDataFrame` 
      given that a respective job result is a link.

- The model classes that correspond to the OGC API - Processes in 
  `gavicore.models` are no longer generated and have been adjusted to
  be more user-friendly (#71):
    - `InlineValue` is now a simple type alias instead of a `pydantic.RootModel`.
    - Same for `InlineValueOrRef` which has also been renamed to `JobResult`.
    - Replaced type of optional fields `Optional[T]` by `T | None`.
    - The following models are now extendable, e.g., using `"x-"` prefixed fields:
        - `gavicore.models.Schema` 
        - `gavicore.models.InputDescription`
        - `gavicore.models.OutputDescription`
        - `gavicore.models.JobStatus` (extra "x-traceback")
        - `gavicore.models.ApiError` (extra "x-traceback")
    - Replaced one-element enums `JobType`, `MaxOccurs` by string literals. 
    - Replaced `Union[]` by `|` operator.

### Fixes

- Fixed Wraptile's local service implementation 
  (`wraptile.services.local.local_service.LocalService`) to reliably work 
  on Linux OSes when run in `processes` mode. (#97)

### Other changes

- Dropped utility function `additional_parameters()` in `procodile` 
  as usage of `additionalParameters` in input descriptions
  is and was discouraged.
- Lifted some `mypy` restrictions and enabled mypy pydantic plugin.
- Pinned `zarr >=3.1,<3.2` in dev environment due to regression in `zarr 3.2`,
  where `xarray.open_zarr()` (and `xarray.open_dataset()`) can no longer open 
  Windows file URIs, like `file:///C:/<path>.zarr`.
- Added GitHub workflow for publication to PyPI. (#91)


## Changes in version 0.0.9

### Enhancements

The following enhancements have been applied to the main panel in `cuiman.gui.panels`:
  - Added functional "Get Results" button
  - Moved not-yet-functional process request file actions into a custom drop-down-menu.
  - Added preliminary output GUI to the main panel.
    Only shown, if multiple output values are used. The UI is still 
    experimental and subject to change. (#36)
  - Added switch "Show advanced inputs". 
  - Fixed updating job details display.
- Added tooltips to GUI widgets that support it in the `cuiman` GUI client.
  Tooltip texts are taken from the process input `description` metadata.
- Added `cuiman` dependency `pydantic-settings` introduced in version 0.0.8. (#53)
- By using `inputs` and `outputs` keyword arguments of 
  `procodile.ProcessRegistry.process()` it is now possible to also provide 
  `gavicore.models.InputDescription` and `gavicore.models.OutputDescription` 
  that are merged into the input and output descriptions of the process.
  Also added helper function `procodile.additional_parameters()`. (#46)
- Provided additional options to customize `cuiman`:
  - Use `cuiman.ClientConfig` class as base class and then configure it with a custom 
    `pydantic_settings.SettingsConfigDict` instance.
  - Override class members in `cuiman.ClientConfig` to initialize custom default values,
    override model classes, and implement application-specific behaviour.
  - Create a dedicated CLI instance with customized settings.
  - The `show()` method of the `cuiman.gui.Client` now supports passing application-
    specific parameters, e.g., to filter processes and process inputs. 
- Added a couple of common authentication methods to `cuiman` client API and CLI 
  configuration (via command `configure`): basic, login, token, api-key methods are 
  now supported.
- Updated documentation.
- `Workflow Orchestration Support`: You can now define Python functions as 
  individual processes and link them using explicit dependencies defined using 
  `steps`. This allows for the creation of complex, executable workflows 
  directly within `procodile`. (#50)
- Updated `appligator` to generate Airflow DAGs directly from a
  `WorkflowRegistry`, supporting workflows with multiple, explicitly defined
  steps.
- Added a new `--image-name` option to the `appligator` CLI to control the
  Docker image used for generated Airflow tasks.
- Introduced an **Intermediate Representation (IR)** layer that normalizes
  workflows from `WorkflowRegistry` before DAG generation, enabling easier 
  debugging, clearer dependency inspection, and more robust and extensible 
  DAG rendering.
- Enhanced and updated documentation.

### Fixes

- Fixed problem where the GUI client's `show_jobs()` showed an empty panel
  although jobs are shown by `get_jobs()`. (#35) 
- No longer showing "No job selected" in the GUI client's main panel.
  If no job given, the job info panel is now hidden.
- Removed persistent error message in GUI client's job info panel.
- Fixed `gavicore.util.schema.inline_schema_refs` crashing on schemas with 
  `additionalProperties: false` (e.g., Pydantic models using `extra="forbid"`).

### Other changes

- Refactored panels in `cuiman.gui.panels` package to follow MVVM 
  (Model–View–ViewModel) style.
- Renamed `gavicore.util.schema.create_json_schema` into `create_schema_dict`.
- Removed `gavicore.util.schema.create_schema_instance` with no replacement.
- Added "S" option (= security rules enabled by Bandit) to `ruff check`
  configuration.
- The dev tool sync-versions (`pixi run sync-versions`) now also updates 
  project inter-dependencies to the new root version.


### Breaking Changes

- Renamed `input_fields` and `output_fields` keyword arguments into 
  `inputs` and `outputs` of `procodile.ProcessRegistry.process()` decorator.
- Removed `wraptile.services.local_service.LocalService.process()` decorator.
  Instead, use the `process_registry` of `LocalService` directly.
- The legacy `@process` decorator is no longer exposed. It has been 
  superseded by `@process_registry.main()` and `@your_func.step()` where 
  `your_func` is the function decorated by `@process_registry.main()`. All API 
  refinements including renamed arguments and registry access via 
  `LocalService` are now implemented within this new workflow orchestration 
  system.

## Changes in version 0.0.8

- Added `get_default()` and `set_default()` class methods to 
  `cuiman.ClientConfig` to allow for customizing the default values  
  for the client configuration.
- Added `new_cli()` to both `cuiman.cli` and `wraptile.cli` packages 
  which allows for creating customized CLIs. 
  The customization options are `name`, `help`, `summary`, `version`. 
- Renamed `procodile.cli.get_cli()` into `new_cli()` to make it consistent 
  with the `cuiman.cli` and `wraptile.cli` packages. 
- Updated architecture diagrams in `docs/architecture.md`.
- Added `click` as dependency to `gavicore` as it is explicitly imported.
- `gavicore.util.request.ExecutionRequest` no longer raises 
  `click.ClickException` but `ValueError`. (#19)
- Moved all `src/tests` folders one level up.

## Changes in version 0.0.7

- Fixed: `cuiman` cannot be imported if `ìpython` is not installed. (#13)
- Increased code coverage by a new test.

## Changes in version 0.0.6

First release on PyPI.

## Changes in version 0.0.5

- `cuiman` clients persist configuration  
  in `~/.eozilla` rather than `./s2gos`.
- `cuiman` clients read configuration from 
  environment variables names 
  starting with `EOZILLA_` rather than `S2GOS_`.
- Python package name changes:
    - renamed `s2gos_common` into `gavicore` 
    - renamed `s2gos_client` into `cuiman` 
    - renamed `s2gos_server` into `wraptile` 
    - renamed `s2gos_app_ex` into `procodile_example` 
- Created empty package `appligator` as starting point
- Extracted new package `procodile` from `gavicore`
- Initial folder name changes:
    - renamed `s2gos-dev` GH org references into `eo-tools`
    - renamed `s2gos-controller` GH org references `eozilla`
    - renamed `s2gos-common` directory into `gavicore`
    - renamed `s2gos-client` directory into `cuiman`
    - renamed `s2gos-server` directory into `wraptile`
    - renamed `s2gos-airflow` directory into `eozilla-airflow`
    - renamed `s2gos-app-ex` directory into `procodile-example`
  
- Started from `https://github.com/s2gos-dev/s2gos-controller`, which will 
  from now on use the Eozilla tools and frameworks.

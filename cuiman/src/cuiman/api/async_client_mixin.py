#  Copyright (c) 2026 by the Eozilla team and contributors
#  Permissions are hereby granted under the terms of the Apache 2.0 License:
#  https://opensource.org/license/apache-2-0.

import asyncio
import threading
import warnings
from abc import abstractmethod
from typing import (
    TYPE_CHECKING,
    Any,
    Iterable,
    Sequence,
    TypeVar,
    overload,
    Literal,
    Optional,
)

import httpx2
from authlib.integrations.httpx_client import AsyncOAuth2Client

from gavicore.models.dru import OgcApplicationPackage
from gavicore.models.core import (
    ApiError,
    JobInfo,
    JobResults,
    JobStatus,
    ProcessDescription,
    QualifiedValue,
    ProcessSummary,
)
from gavicore.util.request import ExecutionRequest

from .auth.config import OidcAuthConfig
from .auth.interactive import authorize
from .auth.oidc import LoopbackCallbackServer
from .client_mixin_base import ClientMixinBase
from .defaults import (
    DEFAULT_READ_JOB_POLL_INTERVAL,
    DEFAULT_READ_JOB_RESULT_TIMEOUT,
)
from .exceptions import ClientError, ClientWarning
from .reader import JobResultStatusError
from .reader.impl._stac.asset import OMITTED, _asset_context, _Omitted
from .transport import AsyncTransport, TransportArgs

_T = TypeVar("_T")

if TYPE_CHECKING:
    from pystac import Asset, Item, ItemCollection

# -----------------------------------------------------
# IMPORTANT: Sync changes here with ClientMixin!
# -----------------------------------------------------


# noinspection PyShadowingBuiltins
class AsyncClientMixin(ClientMixinBase[httpx2.AsyncClient]):
    """
    Extra methods for the API client (asynchronous mode).
    """

    _async_mode = True
    _transport: AsyncTransport | None

    def _init_client_runtime(self) -> None:
        super()._init_client_runtime()
        self._runtime_lock = asyncio.Lock()
        self._owner_loop: asyncio.AbstractEventLoop | None = None

    def _bind_loop(self) -> asyncio.AbstractEventLoop:
        loop = asyncio.get_running_loop()
        if self._owner_loop is not None and self._owner_loop is not loop:
            raise RuntimeError("AsyncClient must be used on its owning event loop.")
        self._owner_loop = loop
        return loop

    async def close(self) -> None:
        """Close owned connections. A closed client cannot be used again."""
        self._bind_loop()
        async with self._runtime_lock:
            await self._close()

    async def _close(self) -> None:
        """Close connections while the caller holds the owner lock."""
        self._closed = True
        transport, self._transport = self._transport, None
        try:
            if transport is not None:
                await transport.async_close()
        finally:
            if self._http_client is not None:
                await self._http_client.aclose()
            self._http_client = None

    async def login(
        self,
        *,
        interactive: bool = True,
        no_browser: bool = False,
        force: bool = False,
        save: bool = False,
    ) -> None:
        """Prepare authentication using the client's persistent HTTP session.

        Use force to acquire a fresh token. Requests never prompt or open a
        browser. With save=True, failure to save credentials raises an error.
        """
        self._bind_loop()
        async with self._runtime_lock:
            await self._login(
                interactive=interactive, no_browser=no_browser, force=force, save=save
            )

    async def _login(
        self,
        *,
        interactive: bool = False,
        no_browser: bool = False,
        force: bool = False,
        save: bool = False,
    ) -> None:
        self._require_open()
        auth = (
            await asyncio.to_thread(self._credentials, interactive=True, force=force)
            if interactive
            else self._credentials(interactive=False, force=force)
        )
        self._configure_http_client(auth, self._updated_token)
        await self._discover()
        client = self._http_client
        response = None
        if isinstance(client, AsyncOAuth2Client) and client.token and not force:
            await client.ensure_active_token(client.token)
        elif isinstance(auth, OidcAuthConfig):
            assert isinstance(client, AsyncOAuth2Client)
            with LoopbackCallbackServer() as server:
                url, state, verifier = self._authorization(client, server)
                cancelled = threading.Event()
                try:
                    code = await asyncio.to_thread(
                        authorize,
                        server,
                        url,
                        state,
                        no_browser=no_browser,
                        cancelled=cancelled,
                    )
                except asyncio.CancelledError:
                    cancelled.set()
                    raise
                response = await client.fetch_token(code=code, code_verifier=verifier)
                await self._validate_oidc_token(required=True)
        elif request := self._login_request(force=force):
            response = await request()
        self._accept_login(response, force=force, save=save)

    async def _discover(self) -> None:
        if url := self._discovery_url:
            assert self._http_client is not None
            self._accept_discovery(
                await self._http_client.request("GET", url, auth=None)
            )

    async def _validate_oidc_token(self, *, required: bool = False) -> None:
        with self._oidc_validation(required=required) as url:
            if url:
                assert self._http_client is not None
                response = await self._http_client.request("GET", url, auth=None)
                self._validate_id_token(response, required=required)

    async def _updated_token(self, _token: dict[str, Any], **_previous: Any) -> None:
        await self._validate_oidc_token()
        self._save_credentials()

    async def logout(self) -> None:
        """Revoke an OIDC token when supported, remove local secrets, and close."""
        self._bind_loop()
        async with self._runtime_lock:
            self._require_open()
            try:
                if self._can_revoke:
                    self._configure_http_client(self.config.auth, self._updated_token)
                    await self._discover()
                    if options := self._revocation():
                        assert isinstance(self._http_client, AsyncOAuth2Client)
                        response = await self._http_client.revoke_token(**options)
                        response.raise_for_status()
            finally:
                self._closed = True
                try:
                    self._forget_credentials()
                finally:
                    await self._close()

    async def _request(self, method: str, url: str, **kwargs: Any) -> httpx2.Response:
        self._bind_loop()
        async with self._runtime_lock:
            await self._login()
            assert self._http_client is not None
            return await self._http_client.request(
                method, url, **self._request_options(kwargs)
            )

    def _app_callbacks(self) -> dict[str, Any]:
        self._require_open()
        loop = self._bind_loop()

        def require_running_owner() -> None:
            self._require_open()
            if not loop.is_running():
                raise RuntimeError("The AsyncClient owning event loop is not running.")

        async def prepare() -> None:
            require_running_owner()
            await asyncio.wrap_future(
                asyncio.run_coroutine_threadsafe(self.login(interactive=False), loop)
            )

        async def request(method: str, url: str, **kwargs: Any) -> httpx2.Response:
            require_running_owner()
            return await asyncio.wrap_future(
                asyncio.run_coroutine_threadsafe(
                    self._request(method, url, **kwargs), loop
                )
            )

        return dict(prepare=prepare, request=request)

    @abstractmethod
    async def get_process(self, process_id: str, **kwargs: Any) -> ProcessDescription:
        """Will be overridden by the actual client class."""

    @abstractmethod
    async def get_job(self, job_id: str, **kwargs: Any) -> JobInfo:
        """Will be overridden by the actual client class."""

    @abstractmethod
    async def get_job_results(self, job_id: str, **kwargs: Any) -> JobResults:
        """Will be overridden by the actual client class."""

    async def create_execution_request(
        self,
        process_id: str,
        dotpath: bool = False,
    ) -> ExecutionRequest:
        """
        Create a template for an execution request
        generated from the process description of the
        given process identifier.

        Args:
            process_id: The process identifier
            dotpath: Whether to create dot-separated input
                names for nested object values

        Returns:
            The execution request template.

        Raises:
            ClientError: if an error occurs
        """
        process_description = await self.get_process(process_id)
        return ExecutionRequest.from_process_description(
            process_description, dotpath=dotpath
        )

    async def show_assets(
        self,
        items: "JobResults | QualifiedValue | dict[str, Any] | Item | Sequence[Item] | ItemCollection",
        *,
        roles: str | Iterable[str] | None = None,
        previews: bool = True,
    ) -> None:
        """Display job results or STAC asset tables, maps, and previews.

        Args:
            items: JobResults, STAC objects, or inline STAC JSON dictionaries
                (optionally wrapped in QualifiedValue).
            roles: Show table assets matching any requested role. None shows
                all assets; an empty iterable matches none. Job result rows
                are not filtered by roles.
            previews: Read thumbnail, overview, and visual assets using this
                client's readers. False prevents preview reads while retaining
                geometry maps. Unreadable or unsupported previews are skipped.
                Preview selection is independent of the table's role filter.
                Job result tables display links without reading their targets.
        """
        from .assets.common import _get_items_expression

        self._bind_loop()
        await self._show_assets(
            items,
            expression=_get_items_expression(),
            read_asset=self.read_job_result,
            roles=roles,
            previews=previews,
        )

    async def open_job_result(self, *args: Any, **kwargs: Any) -> Any:
        """Deprecated compatibility helper for reading a job result.

        Use `AsyncClient.read_job_result()` instead. Arguments and the awaited
        result are forwarded unchanged. Emits `DeprecationWarning`; this helper
        will be removed in a future release.
        """
        warnings.warn(
            "AsyncClient.open_job_result() is deprecated since version 0.5.0; "
            "use AsyncClient.read_job_result() instead.",
            DeprecationWarning,
            stacklevel=2,
        )
        return await self.read_job_result(*args, **kwargs)

    @overload
    async def read_job_result(
        self,
        job_id_or_asset: str | JobResults,
        output_name: str | None,
        data_type: type[_T],
        media_type: str | None = None,
        poll_interval: float = DEFAULT_READ_JOB_POLL_INTERVAL,
        timeout: float = DEFAULT_READ_JOB_RESULT_TIMEOUT,
        *,
        reader_id: str | None = None,
        **options: Any,
    ) -> _T: ...

    @overload
    async def read_job_result(
        self,
        job_id_or_asset: str | JobResults,
        output_name: str | None = None,
        *,
        data_type: type[_T],
        media_type: str | None = None,
        poll_interval: float = DEFAULT_READ_JOB_POLL_INTERVAL,
        timeout: float = DEFAULT_READ_JOB_RESULT_TIMEOUT,
        reader_id: str | None = None,
        **options: Any,
    ) -> _T: ...

    @overload
    async def read_job_result(
        self,
        job_id_or_asset: "Asset",
        *,
        data_type: type[_T],
        media_type: str | None = None,
        reader_id: str | None = None,
        **options: Any,
    ) -> _T: ...

    @overload
    async def read_job_result(
        self,
        job_id_or_asset: str | JobResults,
        output_name: str | None = None,
        data_type: type | None = None,
        media_type: str | None = None,
        poll_interval: float = DEFAULT_READ_JOB_POLL_INTERVAL,
        timeout: float = DEFAULT_READ_JOB_RESULT_TIMEOUT,
        *,
        reader_id: str | None = None,
        **options: Any,
    ) -> Any: ...

    @overload
    async def read_job_result(
        self,
        job_id_or_asset: "Asset",
        *,
        data_type: type | None = None,
        media_type: str | None = None,
        reader_id: str | None = None,
        **options: Any,
    ) -> Any: ...

    async def read_job_result(
        self,
        job_id_or_asset: "str | JobResults | Asset",
        output_name: str | None | _Omitted = OMITTED,
        data_type: type | None = None,
        media_type: str | None = None,
        poll_interval: float | _Omitted = OMITTED,
        timeout: float | _Omitted = OMITTED,
        *,
        reader_id: str | None = None,
        **options: Any,
    ) -> Any:
        """Read a job output, supplied results, or an exact native Asset.

        Strings always identify jobs. Supplied JobResults select and copy an
        output without polling, process lookup, or refetching the results. Only
        a selected linked payload may be fetched. Retained response URLs provide
        the base for relative STAC references, including across clients; a base
        is never guessed from api_url. Polling arguments apply only to job IDs.

        An Asset uses this client's readers and
        its own href, media type, and owner base, with no processing API calls,
        metadata rediscovery, sibling selection, or transformation. Job-only
        arguments must be omitted for Assets, even when their values are None
        or equal to the job defaults.

        Args:
            job_id_or_asset: a job ID string, already retrieved `JobResults`,
                or the exact `pystac.Asset` to read.
            output_name: the name of the output to be read. Required when the
                job has multiple outputs; a sole output is selected automatically.
            data_type: the expected/desired data type to be returned.
                If provided, return a compatible value or raise JobResultReadError.
                If not provided, the return value will be the type
                decided by the reader.
            media_type: the media type of the output produced.
                Only needed, if the output does not provide its
                media type or if its media type should be overridden.
            poll_interval: interval in seconds between job status polls.
                Applies while job status is still "accepted" or "running".
            timeout: maximum time in seconds to wait for job completion.
                Applies only when a job ID is supplied.
            reader_id: explicit registered reader ID; omitted for automatic selection.
            options: additional reader-specific options.

        Returns:
            The job result value.

        Raises:
            TypeError: if the target type is unsupported or an Asset receives
                explicit output_name, poll_interval, or timeout.
            ClientError: if an API error occurs
            JobResultReadError: if output selection is missing or ambiguous,
                or a reader error occurs
            JobResultStatusError: if the job failed or was canceled
            TimeoutError: if the job does not finish within the timeout
        """
        if not isinstance(job_id_or_asset, str):
            if isinstance(job_id_or_asset, JobResults):
                ctx = self._new_job_result_context(
                    job_id=None,
                    job_results=job_id_or_asset,
                    output_name=None
                    if isinstance(output_name, _Omitted)
                    else output_name,
                    data_type=data_type,
                    media_type=media_type,
                    options=options,
                    reader_id=reader_id,
                )
            else:
                ctx = _asset_context(
                    self.config,
                    job_id_or_asset,
                    output_name=output_name,
                    poll_interval=poll_interval,
                    timeout=timeout,
                    data_type=data_type,
                    media_type=media_type,
                    options=options,
                    reader_id=reader_id,
                )
            self._require_open()
            self._bind_loop()
            return await self._read_result_context(ctx)
        job_id = job_id_or_asset
        output_name = None if isinstance(output_name, _Omitted) else output_name
        poll_interval = (
            DEFAULT_READ_JOB_POLL_INTERVAL
            if isinstance(poll_interval, _Omitted)
            else poll_interval
        )
        timeout = (
            DEFAULT_READ_JOB_RESULT_TIMEOUT
            if isinstance(timeout, _Omitted)
            else timeout
        )
        deadline = asyncio.get_running_loop().time() + timeout
        while True:
            job_info = await self.get_job(job_id)
            if job_info.status not in (JobStatus.accepted, JobStatus.running):
                break
            if asyncio.get_running_loop().time() >= deadline:
                raise TimeoutError(
                    f"Cannot read result of job #{job_id}; "
                    f"it did not finish within {timeout} seconds"
                )
            await asyncio.sleep(poll_interval)
        if job_info.status != JobStatus.successful:
            raise JobResultStatusError(job_info)
        job_results = await self.get_job_results(job_id)
        ctx = self._new_job_result_context(
            job_id=job_id,
            job_results=job_results,
            output_name=output_name,
            data_type=data_type,
            media_type=media_type,
            options=options,
            reader_id=reader_id,
        )
        process_id = job_info.processID
        process_description: ProcessDescription | None = None
        if process_id:
            try:
                process_description = await self.get_process(process_id)
            except ClientError:
                warnings.warn(
                    "An error occurred while getting process "
                    f"description for process ID {process_id!r}",
                    category=ClientWarning,
                    stacklevel=2,
                )
        ctx.process_description = process_description
        return await self._read_result_context(ctx)

    async def deploy_process(
        self,
        content: bytes,
        encoding: Literal[
            "application/cwl", "application/cwl+json", "application/cwl+yaml"
        ],
        w: str | None = None,
        **kwargs: Any,
    ) -> Optional[ProcessSummary]:
        """Deploy a new process to a server supporting
        OGC API - Processes — Part 2 (DRU) by providing a process
        description in a supported format.

        Depending on the service implementation,
        the server may not return a response body.

        For more information, see
        [OGC API - Processes — Part 2 (DRU)](https://docs.ogc.org/DRAFTS/20-044.html#deploy).

        Args:
        content: EOAP to deploy as a raw bytes object.
        encoding: Format of the EOAP to deploy.
        w: Optionally point to the workflow identifier for deploying a
            CWL containing multiple workflow definitions.

        Returns:
        ProcessSummary: Process summary of newly added process, when the server
            returns such an object.

        Raises:
        ClientError: If the call to the web service fails
            with a status code != `2xx`.

            - `403`: Process exists and isn't mutable.
            - `405`: The server does not allow this method,
            i.e. DRU is not implemented
            - `409`: Process exists and is mutable.
            - `415`: Unsupported media type for supplied process.
            - `500`: A server error occurred.
        """
        transport = self._get_transport()
        kwargs["content"] = content

        try:
            transport.headers = {"Content-Type": encoding}
            return await transport.async_call(
                TransportArgs(
                    path="/processes",
                    method="post",
                    path_params={"w": w},
                    return_types={"201": ProcessSummary, "202": None},
                    error_types={
                        "403": ApiError,
                        "405": ApiError,
                        "409": ApiError,
                        "415": ApiError,
                        "501": ApiError,
                    },
                    extra_kwargs=kwargs,
                )
            )
        finally:
            del transport.headers["Content-Type"]

    async def replace_process(
        self,
        process_id: str,
        content: bytes,
        encoding: Literal[
            "application/cwl", "application/cwl+json", "application/cwl+yaml"
        ],
        w: str | None = None,
        **kwargs: Any,
    ) -> Optional[ProcessSummary]:
        """Replace an exisitng and mutable process by providing a new
        process description in a supported format.

        Depending on the service implementation,
        the server may not return a response body.

        For more information, see
        [OGC API - Processes — Part 2 (DRU)](https://docs.ogc.org/DRAFTS/20-044.html#replace).

        Args:
          process_id: Unique identifier of registered process
            that is to be replaced.
          content: EOAP to deploy as a raw bytes object.
          encoding: Format of the EOAP to deploy.
          w: Optionally point to the workflow identifier for deploying a
             CWL containing multiple workflow definitions.

        Returns:
          ProcessSummary: Process summary of newly added process, when the server
            returns such an object.

        Raises:
          ClientError: If the call to the web service fails
            with a status code != `2xx`.

            - `403`: Process exists and isn't mutable.
            - `405`: The server does not allow this method,
              i.e. DRU is not implemented
            - `409`: Process exists and is mutable.
            - `415`: Unsupported media type for supplied process.
            - `500`: A server error occurred.
        """
        transport = self._get_transport()
        kwargs["content"] = content

        try:
            transport.headers = {"Content-Type": encoding}
            return await transport.async_call(
                TransportArgs(
                    path="/processes/{processId}",
                    method="put",
                    path_params={"processId": process_id, "w": w},
                    return_types={
                        "200": ProcessSummary,
                        "201": ProcessSummary,
                        "202": ProcessSummary,
                        "204": None,
                    },
                    error_types={
                        "403": ApiError,
                        "405": ApiError,
                        "409": ApiError,
                        "415": ApiError,
                        "501": ApiError,
                    },
                    extra_kwargs=kwargs,
                )
            )
        finally:
            del transport.headers["Content-Type"]

    async def undeploy_process(self, process_id: str, **kwargs: Any) -> None:
        """Remove an exisitng and mutable process by providing
        its process id.

        For more information, see
        [OGC API - Processes — Part 2 (DRU)](https://docs.ogc.org/DRAFTS/20-044.html#undeploy).

        Args:
            process_id: Unique identifier of registered process
                that is to be replaced.

        Raises:
          ClientError: If the call to the web service fails
            with a status code != `2xx`.

            - `403`: The requested process is not mutable
            - `404`: The requested URI was not found.
            - `405`: The server does not allow this method,
              i.e. DRU is not implemented
            - `500`: A server error occurred.
        """
        transport = self._get_transport()
        return await transport.async_call(
            TransportArgs(
                path="/processes/{processId}",
                method="delete",
                path_params={"processId": process_id},
                return_types={"204": None},
                error_types={
                    "403": ApiError,
                    "404": ApiError,
                    "405": ApiError,
                    "501": ApiError,
                },
                extra_kwargs=kwargs,
            )
        )

    async def get_formal_description(
        self, process_id: str, **kwargs: Any
    ) -> OgcApplicationPackage:
        """Retrieve a formal description of a previously deployed process
        via the deploy operation.
        The returned description relates to the most recent deployment.

        For more information, see
        [OGC API - Processes — Part 2 (DRU)](https://docs.ogc.org/DRAFTS/20-044.html#application-package-retrieval-operation).

        Args:
            process_id: Unique identifier of registered process.

        Raises:
          ClientError: If the call to the web service fails
            with a status code != `2xx`.

            - `403`: The requested process is not mutable
            - `404`: The requested process was not found.
            - `405`: The server does not allow this method,
              i.e. DRU is not implemented
            - `500`: A server error occurred.
        """
        transport = self._get_transport()
        try:
            transport.headers = {"Accept": "application/ogcapppkg+json"}
            return await transport.async_call(
                TransportArgs(
                    path="/processes/{processId}/package",
                    method="get",
                    path_params={"processId": process_id},
                    return_types={"200": OgcApplicationPackage},
                    error_types={
                        "403": ApiError,
                        "404": ApiError,
                        "405": ApiError,
                        "501": ApiError,
                    },
                    extra_kwargs=kwargs,
                )
            )
        finally:
            del transport.headers["Accept"]

#  Copyright (c) 2025-2026 by the Eozilla team and contributors
#  Permissions are hereby granted under the terms of the Apache 2.0 License:
#  https://opensource.org/license/apache-2-0.

import logging
from typing import Any, Awaitable, Callable

import httpx2

from cuiman.api.exceptions import ClientError
from gavicore.models.core import ApiError, JobResults

from ._result_sources import register_response_href
from .args import CLIENT_ERROR_URI, TransportArgs
from .transport import AsyncTransport, Transport, TransportError


class Httpx2Transport(Transport, AsyncTransport):
    """A concrete web API transport based on the httpx2 package.

    Deserialized JobResults contain the response body but not its source URL.
    Retain the effective response URL separately so readers can resolve relative
    links, including linked STAC metadata and links or Asset hrefs inside inline
    STAC documents. Using the response URL also accounts for HTTP redirects.

    A process-wide registry associates URLs with exact result-object identities
    without modifying the models. Weak references remove entries when results
    are collected. Other transport instances can retrieve the association;
    copied or manually constructed results have no retained source association.
    """

    def __init__(
        self,
        api_url: str,
        headers: dict[str, str] | None = None,
        return_type_map: dict[type, type] | None = None,
        debug: bool = False,
        *,
        sync_httpx2: httpx2.Client | None = None,
        async_httpx2: httpx2.AsyncClient | None = None,
        sync_request: Callable[..., httpx2.Response] | None = None,
        async_request: Callable[..., Awaitable[httpx2.Response]] | None = None,
    ):
        self.api_url = api_url
        self.headers = headers
        self.return_type_map = return_type_map or {}
        self.debug = debug
        self.sync_httpx2 = sync_httpx2
        self.async_httpx2 = async_httpx2
        self.sync_request = sync_request
        self.async_request = async_request
        self._owns_http_client = sync_httpx2 is None and async_httpx2 is None
        # Note, by default, we silence the httpx2 logger, however it may be
        #   useful to make that configurable
        logging.getLogger("httpx2").setLevel(
            logging.DEBUG if debug else logging.CRITICAL
        )

    def call(self, args: TransportArgs) -> Any:
        if self.sync_httpx2 is None and self.sync_request is None:
            self.sync_httpx2 = httpx2.Client()
        response = self._sync_request(args)
        return self._process_response(args, response)

    async def async_call(self, args: TransportArgs) -> Any:
        if self.async_httpx2 is None and self.async_request is None:
            self.async_httpx2 = httpx2.AsyncClient()
        response = await self._async_request(args)
        return self._process_response(args, response)

    def _sync_request(self, args: TransportArgs) -> httpx2.Response:
        args_, kwargs_ = self._get_request_args(args)
        try:
            if self.sync_request is not None:
                return self.sync_request(*args_, **kwargs_)
            assert self.sync_httpx2 is not None
            return self.sync_httpx2.request(*args_, **kwargs_)
        except httpx2.HTTPError as e:
            raise TransportError(f"{e}") from e

    async def _async_request(self, args: TransportArgs) -> httpx2.Response:
        args_, kwargs_ = self._get_request_args(args)
        try:
            if self.async_request is not None:
                return await self.async_request(*args_, **kwargs_)
            assert self.async_httpx2 is not None
            return await self.async_httpx2.request(*args_, **kwargs_)
        except httpx2.HTTPError as e:
            raise TransportError(f"{e}") from e

    def _get_request_args(
        self, args: TransportArgs
    ) -> tuple[tuple[str, str], dict[str, Any]]:
        url = args.get_url(self.api_url)
        request_json = args.get_json_for_request()
        extra_kwargs = args.extra_kwargs
        if self.headers:
            extra_kwargs = dict(extra_kwargs)
            headers = dict(self.headers)
            headers.update(extra_kwargs.pop("headers", {}))
            extra_kwargs["headers"] = headers
        return (args.method.upper(), url), {
            "params": args.query_params,
            "json": request_json,
            **extra_kwargs,
        }

    # noinspection PyMethodMayBeStatic
    def _process_response(self, args: TransportArgs, response: httpx2.Response) -> Any:
        try:
            # Use args.return_types/.error_types to decide if JSON is expected
            # but assume undocumented return types have a JSON body for
            # backwards compatible behavior
            if self._response_body_contains_json(args, response.status_code):
                response_json = response.json()
            else:
                response_json = None
        except (ValueError, TypeError) as e:
            message = "Expected JSON response from API"
            raise ClientError(
                message,
                api_error=ApiError(
                    type=CLIENT_ERROR_URI,
                    instance=args.path,
                    status=response.status_code,
                    title=message,
                    detail=str(e),
                ),
            ) from e
        try:
            response.raise_for_status()
            result = args.get_response_for_status(
                response.status_code, response_json, self.return_type_map
            )
            if isinstance(result, JobResults) and isinstance(response.url, httpx2.URL):
                register_response_href(result, str(response.url))
            return result
        except httpx2.HTTPError as e:
            raise args.get_exception_for_status(
                response.status_code,
                response_json,
                f"{e}",
            ) from e

    @staticmethod
    def _response_body_contains_json(args: TransportArgs, status_code: int) -> bool:
        status_key: str = str(status_code)

        # `undocumented_status_code` is kept for compatibility with previous behavior
        undocumented_status_code: bool = not (
            status_key in args.return_types.keys()
            or status_key in args.error_types.keys()
        )

        documented_success_with_body: bool = (
            args.return_types.get(status_key) is not None
        )

        documented_error_with_body: bool = args.error_types.get(status_key) is not None

        return (
            undocumented_status_code
            or documented_success_with_body
            or documented_error_with_body
        )

    def close(self):
        if self.sync_httpx2 is not None:
            assert self.async_httpx2 is None
            if self._owns_http_client:
                self.sync_httpx2.close()
            self.sync_httpx2 = None

    async def async_close(self):
        if self.async_httpx2 is not None:
            assert self.sync_httpx2 is None
            if self._owns_http_client:
                await self.async_httpx2.aclose()
            self.async_httpx2 = None

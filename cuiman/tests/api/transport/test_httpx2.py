#  Copyright (c) 2025-2026 by the Eozilla team and contributors
#  Permissions are hereby granted under the terms of the Apache 2.0 License:
#  https://opensource.org/license/apache-2-0.

from typing import Any, Callable
from types import NoneType
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, MagicMock

import httpx2
import pytest

from cuiman.api.exceptions import ClientError
from cuiman.api.transport import TransportArgs, TransportError
from cuiman.api.transport.args import CLIENT_ERROR_URI
from cuiman.api.transport.httpx2 import Httpx2Transport
from gavicore.models.core import ApiError, ConformanceDeclaration


def make_mocked_transport(
    status_code: int,
    json_return_value: Any = None,
    json_side_effect: Callable | None = None,
    raise_for_status_side_effect: Callable | None = None,
    reason: str | None = None,
):
    response = MagicMock()
    response.status_code = status_code
    response.reason = reason
    response.json.return_value = json_return_value
    response.json.side_effect = json_side_effect
    response.raise_for_status.side_effect = raise_for_status_side_effect

    sync_httpx2 = MagicMock()
    sync_httpx2.request.return_value = response

    async_httpx2 = MagicMock()
    async_httpx2.request = AsyncMock(return_value=response)

    transport = Httpx2Transport(
        api_url="https://api.example.com",
        headers={"Authorization": "Bearer: wt8799aafe"},
    )
    transport.sync_httpx2 = sync_httpx2
    transport.async_httpx2 = async_httpx2
    return transport


class Httpx2SyncTransportTest(TestCase):
    def test_sync_call_initializes_correctly(self):
        transport = Httpx2Transport(api_url="https://api.example.com")
        self.assertIsNone(transport.sync_httpx2)
        with pytest.raises(TransportError):
            transport.call(TransportArgs("/"))
        self.assertIsInstance(transport.sync_httpx2, httpx2.Client)

    def test_call_success_200(self):
        transport = make_mocked_transport(
            200,
            {"conformsTo": ["Hello", "World"]},
        )
        result = transport.call(
            TransportArgs(
                path="/conformance",
                method="get",
                return_types={"200": ConformanceDeclaration},
                error_types={"401": ApiError},
            )
        )
        # noinspection PyUnresolvedReferences
        transport.sync_httpx2.request.assert_called_once_with(
            "GET",
            "https://api.example.com/conformance",
            params={},
            json=None,
            headers={"Authorization": "Bearer: wt8799aafe"},
        )
        self.assertIsInstance(result, ConformanceDeclaration)

    def test_call_success_201(self):
        transport = make_mocked_transport(
            201,
            {"conformsTo": ["Hello", "World"]},
        )
        result = transport.call(
            TransportArgs(
                path="/conformance",
                method="get",
                return_types={"201": ConformanceDeclaration},
                error_types={"401": ApiError},
            )
        )
        # noinspection PyUnresolvedReferences
        transport.sync_httpx2.request.assert_called_once_with(
            "GET",
            "https://api.example.com/conformance",
            params={},
            json=None,
            headers={"Authorization": "Bearer: wt8799aafe"},
        )
        self.assertIsInstance(result, ConformanceDeclaration)

    def test_call_success_no_return_type(self):
        transport = make_mocked_transport(
            200,
            {"conformsTo": ["Hello", "World"]},
        )
        result = transport.call(
            TransportArgs(
                path="/conformance", method="get", error_types={"401": ApiError}
            )
        )
        # noinspection PyUnresolvedReferences
        transport.sync_httpx2.request.assert_called_once_with(
            "GET",
            "https://api.example.com/conformance",
            params={},
            json=None,
            headers={"Authorization": "Bearer: wt8799aafe"},
        )
        self.assertEqual({"conformsTo": ["Hello", "World"]}, result)

    # noinspection PyMethodMayBeStatic
    def test_call_raise_for_status_fail(self):
        def panic():
            raise httpx2.HTTPError("Panic!")

        transport = make_mocked_transport(
            401,
            {"type": "error", "detail": "So sorry"},
            raise_for_status_side_effect=panic,
            reason="Conformance not found",
        )
        args = TransportArgs(
            path="/conformance",
            method="get",
            return_types={"200": ConformanceDeclaration},
            error_types={"401": ApiError},
        )
        with pytest.raises(ClientError, match="Panic!") as e:
            transport.call(args)
        ce: ClientError = e.value
        self.assertEqual("Panic! (status 401)", str(ce))
        self.assertEqual(ApiError(type="error", detail="So sorry"), ce.api_error)

    def test_call_json_fail(self):
        def panic():
            raise ValueError("This is no JSON")

        transport = make_mocked_transport(
            500,
            json_side_effect=panic,
        )
        args = TransportArgs(
            path="/conformance",
            method="get",
            return_types={"200": ConformanceDeclaration},
            error_types={"401": ApiError},
        )
        with pytest.raises(ClientError, match="Expected JSON response from API") as e:
            transport.call(args)
        ce: ClientError = e.value
        self.assertEqual("Expected JSON response from API", str(ce))
        self.assertEqual(
            ApiError(
                type=CLIENT_ERROR_URI,
                status=500,
                title="Expected JSON response from API",
                detail="This is no JSON",
                instance="/conformance",
            ),
            ce.api_error,
        )

    def test_close_is_noop(self):
        sync_httpx2 = MagicMock()

        transport = Httpx2Transport(api_url="https://api.example.com")
        transport.sync_httpx2 = sync_httpx2

        transport.close()
        self.assertIsNone(transport.sync_httpx2)

    def test_documented_return_type_with_body(self):
        # NOTE: essentially test_call_success_201
        transport = make_mocked_transport(
            201,
            {"conformsTo": ["Hello", "World"]},
        )
        args = TransportArgs(
            path="/conformance",
            method="get",
            return_types={"201": ConformanceDeclaration},
        )
        result = transport.call(args)
        transport.sync_httpx2.request.assert_called_once_with(
            "GET",
            "https://api.example.com/conformance",
            params={},
            json=None,
            headers={"Authorization": "Bearer: wt8799aafe"},
        )
        self.assertIsInstance(result, ConformanceDeclaration)

    def test_documented_return_type_without_body(self):
        transport = make_mocked_transport(
            202,
            None,
        )
        args = TransportArgs(
            path="/conformance",
            method="get",
            return_types={"201": None},
        )
        result = transport.call(args)
        transport.sync_httpx2.request.assert_called_once_with(
            "GET",
            "https://api.example.com/conformance",
            params={},
            json=None,
            headers={"Authorization": "Bearer: wt8799aafe"},
        )
        self.assertIsInstance(result, NoneType)

    def test_documented_error_type_with_body(self):
        def panic():
            raise httpx2.HTTPError("I'm a teapot.")

        transport = make_mocked_transport(
            418,
            {"type": "error", "detail": "Can't brew coffee."},
            raise_for_status_side_effect=panic,
        )
        args = TransportArgs(
            path="/conformance",
            method="get",
            error_types={"418": ApiError},
        )
        with pytest.raises(ClientError, match="I'm a teapot.") as e:
            transport.call(args)
        ce: ClientError = e.value
        self.assertEqual("I'm a teapot. (status 418)", str(ce))
        self.assertEqual(
            ApiError(type="error", detail="Can't brew coffee."), ce.api_error
        )

    def test_documented_error_type_without_body(self):
        def panic():
            raise httpx2.HTTPError("Not Implemented.")

        transport = make_mocked_transport(501, raise_for_status_side_effect=panic)
        args = TransportArgs(
            path="/conformance", method="get", error_types={"501": None}
        )
        with pytest.raises(ClientError) as e:
            transport.call(args)
        ce: ClientError = e.value
        self.assertEqual("Not Implemented. (status 501)", str(ce))

    def test_undocumented_return_type_assumes_body(self):
        # NOTE: essentially test_call_success_no_return_type
        transport = make_mocked_transport(
            201,
            {"conformsTo": ["Hello", "World"]},
        )
        args = TransportArgs(path="/conformance", method="get")
        result = transport.call(args)
        transport.sync_httpx2.request.assert_called_once_with(
            "GET",
            "https://api.example.com/conformance",
            params={},
            json=None,
            headers={"Authorization": "Bearer: wt8799aafe"},
        )
        self.assertEqual({"conformsTo": ["Hello", "World"]}, result)

    def test_undocumented_error_type_assumes_body(self):
        def panic():
            raise httpx2.HTTPError("I'm a teapot.")

        transport = make_mocked_transport(
            418,
            {"type": "error", "detail": "Can't brew coffee."},
            raise_for_status_side_effect=panic,
        )
        args = TransportArgs(
            path="/conformance",
            method="get",
        )
        with pytest.raises(ClientError, match="I'm a teapot.") as e:
            transport.call(args)
        ce: ClientError = e.value
        self.assertEqual("I'm a teapot. (status 418)", str(ce))
        self.assertEqual(
            ApiError(type="error", detail="Can't brew coffee."), ce.api_error
        )


class Httpx2AsyncTransportTest(IsolatedAsyncioTestCase):
    async def test_async_call_initializes_correctly(self):
        transport = Httpx2Transport(api_url="https://api.example.com")
        self.assertIsNone(transport.async_httpx2)
        with pytest.raises(TransportError):
            await transport.async_call(TransportArgs("/"))
        self.assertIsInstance(transport.async_httpx2, httpx2.AsyncClient)

    async def test_async_call_success(self):
        transport = make_mocked_transport(
            200,
            {"conformsTo": ["Hello", "World"]},
        )
        result = await transport.async_call(
            TransportArgs(
                path="/conformance",
                method="get",
                return_types={"200": ConformanceDeclaration},
                error_types={"401": ApiError},
            )
        )
        # noinspection PyUnresolvedReferences
        transport.async_httpx2.request.assert_called_once_with(
            "GET",
            "https://api.example.com/conformance",
            params={},
            json=None,
            headers={"Authorization": "Bearer: wt8799aafe"},
        )
        self.assertIsInstance(result, ConformanceDeclaration)

    async def test_async_close(self):
        async_httpx2 = MagicMock()

        transport = Httpx2Transport(api_url="https://api.example.com")
        transport.async_httpx2 = async_httpx2
        transport.async_httpx2.aclose = AsyncMock(return_value=None)

        await transport.async_close()
        self.assertIsNone(transport.async_httpx2)


class Httpx2SyncTokenRefreshTest(TestCase):
    def test_401_without_refresher_raises_error(self):
        """Without a refresher, 401 is raised as a ClientError."""

        def panic():
            raise httpx2.HTTPError("Unauthorized")

        transport = make_mocked_transport(
            401,
            {"type": "error", "detail": "Unauthorized"},
            raise_for_status_side_effect=panic,
        )

        with pytest.raises(ClientError, match="Unauthorized"):
            transport.call(
                TransportArgs(
                    path="/conformance",
                    method="get",
                    return_types={"200": ConformanceDeclaration},
                )
            )

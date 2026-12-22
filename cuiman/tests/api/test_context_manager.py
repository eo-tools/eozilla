#  Copyright (c) 2026 by the Eozilla team and contributors
#  Permissions are hereby granted under the terms of the Apache 2.0 License:
#  https://opensource.org/license/apache-2-0.

# ruff: noqa: S106

import pytest

from cuiman.api.context_manager import add_content_type

from ..helpers import MockTransport


@pytest.mark.parametrize(
    "encoding",
    ["application/cwl", "application/cwl+json", "application/cwl+yaml"],
)
def test_context_manager_adds_header_on_enter(encoding):
    transport = MockTransport()
    transport.headers = {}

    with add_content_type(transport, encoding) as tt:
        assert tt is transport
        assert tt.headers["Content-Type"] == encoding


@pytest.mark.parametrize(
    "encoding",
    ["application/cwl", "application/cwl+json", "application/cwl+yaml"],
)
def test_context_manager_removes_header_on_exit(encoding):
    transport = MockTransport()
    transport.headers = {}

    with add_content_type(transport, encoding) as tt:
        assert tt is transport
        assert tt.headers["Content-Type"] == encoding

    assert "Content-Type" not in transport.headers

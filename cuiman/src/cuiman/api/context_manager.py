#  Copyright (c) 2026 by the Eozilla team and contributors
#  Permissions are hereby granted under the terms of the Apache 2.0 License:
#  https://opensource.org/license/apache-2-0.

from contextlib import contextmanager
from .transport.httpx2 import Httpx2Transport
from typing import Literal, Iterator


@contextmanager
def add_content_type(
    transport: Httpx2Transport,
    encoding: Literal[
        "application/cwl", "application/cwl+json", "application/cwl+yaml"
    ],
) -> Iterator[Httpx2Transport]:
    transport.headers = {"Content-Type": encoding}
    try:
        yield transport
    finally:
        del transport.headers["Content-Type"]

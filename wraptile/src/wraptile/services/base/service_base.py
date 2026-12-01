#  Copyright (c) 2025-2026 by the Eozilla team and contributors
#  Permissions are hereby granted under the terms of the Apache 2.0 License:
#  https://opensource.org/license/apache-2-0.

import logging
import os
import shlex
from abc import ABC
from importlib.metadata import entry_points
from typing import Optional, Self

import fastapi
import yaml
from starlette.routing import Route

from gavicore.models.core import (
    Capabilities,
    ConformanceDeclaration,
    Link,
)
from gavicore.service.core import Service
from gavicore.service.dru import DruService
from gavicore.util.dynimp import import_value
from wraptile.constants import ENV_VAR_SERVICE
from wraptile.exceptions import ServiceConfigException

_ENTRY_POINT_GROUP = "eozilla.wraptile.services"

DEFAULT_CONFORMS_TO = [
    "http://www.opengis.net/spec/ogcapi-processes-1/1.0/conf/core",
    "http://www.opengis.net/spec/ogcapi-processes-1/1.0/conf/ogc-process-description",
    "http://www.opengis.net/spec/ogcapi-processes-1/1.0/conf/json",
    # "http://www.opengis.net/spec/ogcapi-processes-1/1.0/conf/html",
    "http://www.opengis.net/spec/ogcapi-processes-1/1.0/conf/oas30",
    "http://www.opengis.net/spec/ogcapi-processes-1/1.0/conf/job-list",
    # "http://www.opengis.net/spec/ogcapi-processes-1/1.0/conf/callback",
    "http://www.opengis.net/spec/ogcapi-processes-1/1.0/conf/dismiss",
]


class ServiceBase(Service, ABC):
    @classmethod
    def resolve_reference(cls, service_ref: str) -> Self:
        """Resolve a registered service name or a direct `module:service` reference.

        Raise `ValueError` if the reference cannot be resolved and `TypeError`
        if the resolved object is incompatible with the expected service class.
        """
        if ":" in service_ref:
            return import_value(
                service_ref,
                type=cls,
                name="service",
                example="path.to.module:service",
            )

        matches = tuple(entry_points(group=_ENTRY_POINT_GROUP, name=service_ref))
        if not matches:
            raise ValueError(
                f"Unknown service {service_ref!r} in entry-point group "
                f"{_ENTRY_POINT_GROUP!r}."
            )
        if len(matches) > 1:
            targets = ", ".join(repr(entry_point.value) for entry_point in matches)
            raise ValueError(
                f"Duplicate service {service_ref!r} in entry-point group "
                f"{_ENTRY_POINT_GROUP!r}: {targets}."
            )

        (entry_point,) = matches
        try:
            service: object = entry_point.load()
        except Exception as e:
            raise ValueError(
                f"Cannot load service {service_ref!r} from {entry_point.value!r}."
            ) from e
        if not isinstance(service, cls):
            raise TypeError(
                f"Service {service_ref!r} from {entry_point.value!r} must be an "
                f"instance of {cls.__name__}, but got type {type(service).__name__}."
            )
        return service

    @classmethod
    def load(cls) -> "ServiceBase":
        """
        Load the service instance from environment variable.

        Returns:
            A configured service instance of type `ServiceBase`.

        Raises:
            ServiceConfigException: if a server configuration error occurs.
        """
        service_spec: str | None = os.environ.get(ENV_VAR_SERVICE)
        service_args = shlex.split(service_spec) if service_spec else []
        args = []
        kwargs = {}
        for a in service_args:
            if a.startswith("-"):
                if not a.startswith("--"):
                    kv_example = "--key[=value]"
                    raise ServiceConfigException(
                        f"Service options must have the form {kv_example!r}, "
                        f"but got {a!r}."
                    )
                kv = [p.strip() for p in a[2:].split("=", maxsplit=1)]
                k = kv[0]
                k = k.replace("-", "_")
                maybe_invert = k.startswith("no_") and len(k) > 3
                if not k.isidentifier():
                    kv_example = "--key[=value]"
                    raise ServiceConfigException(
                        f"Service options must have the form {kv_example!r}, "
                        f"but got {kv[0]!r} as key, which is not an identifier."
                    )
                v = yaml.safe_load(kv[1]) if len(kv) == 2 else True
                if maybe_invert and isinstance(v, bool):
                    kwargs[k[3:]] = not v
                else:
                    kwargs[k] = v
            else:
                args.append(a)

        if not args:
            service_help = (
                f"The service must be passed in the form {'path.to.module:service'!r} "
                "or as a registered name, either as the first service argument "
                f"or using the environment variable {ENV_VAR_SERVICE!r}."
            )
            raise ServiceConfigException(f"Service not specified. {service_help}")

        service_ref, args = args[0], args[1:]
        try:
            service = ServiceBase.resolve_reference(service_ref)

            if issubclass(service.__class__, DruService):
                from wraptile.app import app as app_module
                from wraptile.routes.dru import dru_router

                app_module.include_router(dru_router)

                logging.getLogger("uvicorn").info(
                    "Loaded additional routes to support Deploy, Redeploy, Undeploy"
                )
        except (ValueError, TypeError) as e:
            raise ServiceConfigException(f"{e}") from e
        logger = logging.getLogger("uvicorn")
        logger.info(f"Created service instance of type {type(service).__name__}")
        service.service_ref = service_ref
        service.configure(*args, **kwargs)
        return service

    def __init__(
        self,
        title: str,
        description: Optional[str] = None,
        conforms_to: Optional[list[str]] = None,
    ):
        self.title = title
        self.description = description
        self.conforms_to = conforms_to or DEFAULT_CONFORMS_TO
        self.service_ref: str | None = None
        self.logger = logging.getLogger("uvicorn")

    # noinspection PyMethodMayBeStatic
    def configure(self, *args, **kwargs):
        """Configure this service by the given positional and keyword arguments.

        The default implementation does nothing.

        Args:
            args: positional arguments.
            kwargs: keyword arguments.

        Raises:
            ConfigException: if a server configuration error occurs.
        """

    async def get_capabilities(
        self, request: fastapi.Request, **kwargs
    ) -> Capabilities:
        app: fastapi.FastAPI = request.app
        links = [self.get_self_link(request, "get_capabilities")] + [
            Link(
                href=self.get_url(request, r.path),
                title=r.name,
                rel="service",
                type=self.get_link_type(r.name),
                hreflang="en",
            )
            for r in app.routes
            if isinstance(r, Route)
        ]
        return Capabilities(
            title=self.title,
            description=self.description,
            links=links,
        )

    async def get_conformance(self, **_kwargs) -> ConformanceDeclaration:
        return ConformanceDeclaration(conformsTo=self.conforms_to)

    @classmethod
    def get_self_link(cls, request: fastapi.Request, name: str, **path_params) -> Link:
        return Link(
            href=str(request.url_for(name, **path_params)),
            rel="self",
            title=name,
            type=cls.get_link_type(name),
            hreflang="en",
        )

    @classmethod
    def get_link_type(cls, name: str) -> str:
        html_names = ("swagger_ui_html", "swagger_ui_redirect", "redoc_html")
        return "text/html" if name in html_names else "application/json"

    @classmethod
    def get_url(cls, request: fastapi.Request, path: str):
        return str(request.base_url.replace(path=path))

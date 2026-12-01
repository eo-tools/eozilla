#  Copyright (c) 2025-2026 by the Eozilla team and contributors
#  Permissions are hereby granted under the terms of the Apache 2.0 License:
#  https://opensource.org/license/apache-2-0.

from importlib.metadata import EntryPoint
from typing import Optional
from unittest import TestCase
from unittest.mock import patch

import pytest
from fastapi import FastAPI

from gavicore.models.core import (
    JobInfo,
    JobList,
    JobResults,
    ProcessDescription,
    ProcessList,
    ProcessRequest,
    ProcessSummary,
)
from gavicore.models.dru import OgcApplicationPackage
from gavicore.service.dru import DruService
from gavicore.util.testing import set_env_cm
from wraptile.constants import ENV_VAR_SERVICE
from wraptile.exceptions import ServiceConfigException
from wraptile.services.base import ServiceBase


class MyService(ServiceBase):
    def __init__(self):
        super().__init__("Test Service")
        self.threads: Optional[bool] = None
        self.workers: Optional[int] = None

    def configure(self, threads: Optional[bool] = None, workers: Optional[int] = None):
        self.threads = threads
        self.workers = workers

    async def get_processes(self, *args, **kwargs) -> ProcessList:
        raise NotImplementedError

    async def get_process(self, process_id: str, *args, **kwargs) -> ProcessDescription:
        raise NotImplementedError

    async def execute_process(
        self, process_id: str, process_request: ProcessRequest, *args, **kwargs
    ) -> JobInfo:
        raise NotImplementedError

    async def get_jobs(self, *args, **kwargs) -> JobList:
        raise NotImplementedError

    async def get_job(self, job_id: str, *args, **kwargs) -> JobInfo:
        raise NotImplementedError

    async def dismiss_job(self, job_id: str, *args, **kwargs) -> JobInfo:
        raise NotImplementedError

    async def get_job_results(self, job_id: str, *args, **kwargs) -> JobResults:
        raise NotImplementedError


service = MyService()


class MyDruService(ServiceBase, DruService):
    def __init__(self):
        super().__init__("Test Service")
        self.threads: Optional[bool] = None
        self.workers: Optional[int] = None

    def configure(self, threads: Optional[bool] = None, workers: Optional[int] = None):
        self.threads = threads
        self.workers = workers

    async def get_processes(self, *args, **kwargs) -> ProcessList:
        raise NotImplementedError

    async def get_process(self, process_id: str, *args, **kwargs) -> ProcessDescription:
        raise NotImplementedError

    async def execute_process(
        self, process_id: str, process_request: ProcessRequest, *args, **kwargs
    ) -> JobInfo:
        raise NotImplementedError

    async def get_jobs(self, *args, **kwargs) -> JobList:
        raise NotImplementedError

    async def get_job(self, job_id: str, *args, **kwargs) -> JobInfo:
        raise NotImplementedError

    async def dismiss_job(self, job_id: str, *args, **kwargs) -> JobInfo:
        raise NotImplementedError

    async def get_job_results(self, job_id: str, *args, **kwargs) -> JobResults:
        raise NotImplementedError

    async def deploy_process(
        self, w: str | None = None, *args, **kwargs
    ) -> Optional[ProcessSummary]:
        raise NotImplementedError

    async def replace_process(
        self,
        process_id: str,
        w: str | None = None,
        *args,
        **kwargs,
    ) -> Optional[ProcessSummary]:
        raise NotImplementedError

    async def undeploy_process(self, process_id: str, *args, **kwargs) -> None:
        raise NotImplementedError

    async def get_formal_description(
        self, process_id: str, *args, **kwargs
    ) -> OgcApplicationPackage:
        raise NotImplementedError


dru_service = MyDruService()


class ServiceBaseTest(TestCase):
    def test_load_without_options(self):
        service_spec = "tests.services.base.test_service_base:service"
        route_app = FastAPI()
        original_routes = list(route_app.routes)
        with (
            set_env_cm(**{ENV_VAR_SERVICE: service_spec}),
            patch("wraptile.app.app", route_app),
        ):
            s = ServiceBase.load()
        self.assertIsInstance(s, MyService)
        self.assertEqual(None, s.threads)
        self.assertEqual(None, s.workers)
        self.assertEqual(original_routes, route_app.routes)

    def test_load_with_options(self):
        service_spec = (
            "tests.services.base.test_service_base:service --threads --workers=4"
        )
        with set_env_cm(**{ENV_VAR_SERVICE: service_spec}):
            s = ServiceBase.load()
        self.assertIsInstance(s, MyService)
        self.assertEqual(True, s.threads)
        self.assertEqual(4, s.workers)

    def test_load_with_no_option(self):
        service_spec = (
            "tests.services.base.test_service_base:service --no-threads --workers=2"
        )
        with set_env_cm(**{ENV_VAR_SERVICE: service_spec}):
            s = ServiceBase.load()
        self.assertIsInstance(s, MyService)
        self.assertEqual(False, s.threads)
        self.assertEqual(2, s.workers)

    def test_load_env_var_not_set(self):
        self.assert_fails_with_config_exception(
            None, r"Service not specified\. The service must be passed in the form"
        )

    def test_load_env_var_empty(self):
        self.assert_fails_with_config_exception(
            "", r"Service not specified\. The service must be passed in the form"
        )

    def test_load_env_var_with_unknown_service_name(self):
        self.assert_fails_with_config_exception(
            "hello.service",
            r"Unknown service 'hello\.service' in entry-point group "
            r"'eozilla\.wraptile\.services'\.",
        )

    def test_load_env_var_with_invalid_service_module(self):
        self.assert_fails_with_config_exception(
            "hel.lo:service",
            r"Cannot import module 'hel.lo'\.",
        )

    def test_load_env_var_with_invalid_service_attrib(self):
        self.assert_fails_with_config_exception(
            "tests.services.base.test_service_base:servize",
            r"Module 'tests\.services\.base\.test_service_base' "
            r"has no attribute 'servize'\.",
        )

    def test_load_env_var_with_invalid_service_type(self):
        self.assert_fails_with_config_exception(
            "tests.services.base.test_service_base:MyService",
            r"The reference 'tests\.services\.base\.test_service_base:MyService' "
            r"should refer to a service of type ServiceBase, but got type ABCMeta\.",
        )

    def test_load_env_var_with_invalid_opt(self):
        self.assert_fails_with_config_exception(
            "module:attr -pippo",
            r"Service options must have the form '\-\-key\[=value\]', "
            r"but got '-pippo'\.",
        )

    def test_load_env_var_with_invalid_opt_ident(self):
        self.assert_fails_with_config_exception(
            "module:attr --12=13",
            r"Service options must have the form '--key\[=value\]', "
            r"but got '12' as key, which is not an identifier\.",
        )

    def test_load_named_service_injects_dru_routes(self):
        group = "eozilla.wraptile.services"
        entry_point = EntryPoint(
            name="dru", value=f"{__name__}:dru_service", group=group
        )
        route_app = FastAPI()
        with (
            set_env_cm(**{ENV_VAR_SERVICE: "dru --threads --workers=4"}),
            patch(
                "wraptile.services.base.service_base.entry_points",
                return_value=[entry_point],
            ) as discover,
            patch("wraptile.app.app", route_app),
        ):
            s = ServiceBase.load()
        discover.assert_called_once_with(group=group, name="dru")
        self.assertIsInstance(s, MyDruService)
        self.assertTrue(issubclass(s.__class__, ServiceBase))
        self.assertTrue(issubclass(s.__class__, DruService))
        self.assertEqual("dru", s.service_ref)
        self.assertEqual(True, s.threads)
        self.assertEqual(4, s.workers)
        self.assertSetEqual(
            {
                ("/processes", "post"),
                ("/processes/{processId}", "put"),
                ("/processes/{processId}", "delete"),
                ("/processes/{processId}/package", "get"),
            },
            {
                (path, method)
                for path, methods in route_app.openapi()["paths"].items()
                for method in methods
            },
        )

    # noinspection PyMethodMayBeStatic
    def assert_fails_with_config_exception(self, value: str | None, match: str):
        with set_env_cm(**{ENV_VAR_SERVICE: value}):
            with pytest.raises(ServiceConfigException, match=match):
                ServiceBase.load()


@pytest.mark.parametrize(
    "targets,message",
    [
        (("missing_one:service", "missing_two:service"), r"Duplicate service 'plugin'"),
        (("missing_module:service",), r"Cannot load service 'plugin'"),
        (("builtins:int",), r"Service 'plugin'.*must be an instance of ServiceBase"),
    ],
)
def test_load_rejects_invalid_service_entry_points(targets, message):
    entries = [
        EntryPoint(name="plugin", value=target, group="eozilla.wraptile.services")
        for target in targets
    ]
    with (
        set_env_cm(**{ENV_VAR_SERVICE: "plugin"}),
        patch("wraptile.services.base.service_base.entry_points", return_value=entries),
        pytest.raises(ServiceConfigException, match=message),
    ):
        ServiceBase.load()

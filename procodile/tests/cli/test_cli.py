#  Copyright (c) 2025-2026 by the Eozilla team and contributors
#  Permissions are hereby granted under the terms of the Apache 2.0 License:
#  https://opensource.org/license/apache-2-0.

import json
from pathlib import Path
from unittest import TestCase

import pytest
import typer.testing

from procodile import ProcessRegistry
from procodile import __version__ as procodile_version
from procodile.cli import new_cli

registry = ProcessRegistry()


@registry.process(id="f1")
def f1(a: int, b: str, c: float) -> str:
    return f"{a}, {b}, {c}"


@registry.process(id="f2")
def f2(x: bool, y: str, z: float) -> tuple:
    if y == "bibo":
        raise ValueError("y must not be bibo")
    return x, y, z


def test_cli_loads_registry_by_entry_point(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify that the CLI lists processes from a registry selected by name.

    Put temporary distribution metadata on sys.path so Python discovers the
    `test_processes` entry point, which refers to this module's registry.
    """
    dist_info = tmp_path / "procodile_test_registry-1.0.dist-info"
    dist_info.mkdir()
    (dist_info / "METADATA").write_text(
        "Name: procodile-test-registry\nVersion: 1.0\n", encoding="utf-8"
    )
    (dist_info / "entry_points.txt").write_text(
        "[eozilla.procodile.process_registries]\n"
        f"test_processes = {__name__}:registry\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))

    cli = new_cli(registry="test_processes", name="foobar", version="1.0.0")
    result = typer.testing.CliRunner().invoke(cli, ["list-processes"])

    assert result.exit_code == 0, result.exception
    assert set(json.loads(result.output)) == {"f1", "f2"}


# noinspection PyUnresolvedReferences
class CliTestMixin:
    @classmethod
    def new_cli(cls) -> typer.Typer:
        raise NotImplementedError

    @classmethod
    def invoke_cli(cls, *args: str) -> typer.testing.Result:
        runner = typer.testing.CliRunner()
        return runner.invoke(cls.new_cli(), args)

    def test_execute_process_f1_success(self):
        result = self.invoke_cli(
            "execute-process", "f1", "-i", "a=0", "-i", "b=bibo", "-i", "c=0.2"
        )
        self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        self.assertEqual(
            '{\n  "return_value": "0, bibo, 0.2"\n}\n',
            result.output,
        )

    def test_execute_process_f2_success(self):
        result = self.invoke_cli(
            "execute-process",
            "f2",
            "-i",
            "x=true",
            "-i",
            "y=pippo",
            "-i",
            "z=0.3",
        )
        self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        self.assertEqual(
            '{\n  "return_value": [\n    true,\n    "pippo",\n    0.3\n  ]\n}\n',
            result.output,
        )

    def test_execute_process_f2_fail(self):
        result = self.invoke_cli(
            "execute-process",
            "f2",
            "-i",
            "x=true",
            "-i",
            "y=bibo",
            "-i",
            "z=1.8",
        )
        self.assertEqual(1, result.exit_code, msg=self.get_result_msg(result))
        job_info = json.loads(result.stdout)
        self.assertEqual("f2", job_info["processID"])
        self.assertEqual("failed", job_info["status"])
        self.assertEqual("y must not be bibo", job_info["message"])

    def test_execute_process_fail(self):
        result = self.invoke_cli("execute-process", "f5")
        self.assertEqual(1, result.exit_code, msg=self.get_result_msg(result))
        self.assertTrue(
            "Workflow 'f5' not found." in result.output
            or "Workflow 'f5' not found." in result.stderr
        )

    def test_list_processes(self):
        result = self.invoke_cli("list-processes")
        self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        self.assertEqual(
            (
                "{\n"
                '  "f1": {\n'
                '    "id": "f1",\n'
                '    "version": "0.0.0"\n'
                "  },\n"
                '  "f2": {\n'
                '    "id": "f2",\n'
                '    "version": "0.0.0"\n'
                "  }\n"
                "}\n"
            ),
            result.output,
        )

    def test_get_process_ok(self):
        result = self.invoke_cli("get-process", "f2")
        self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        self.assertEqual(
            (
                "{\n"
                '  "id": "f2",\n'
                '  "version": "0.0.0",\n'
                '  "inputs": {\n'
                '    "x": {\n'
                '      "title": "X",\n'
                '      "schema": {\n'
                '        "type": "boolean"\n'
                "      }\n"
                "    },\n"
                '    "y": {\n'
                '      "title": "Y",\n'
                '      "schema": {\n'
                '        "type": "string"\n'
                "      }\n"
                "    },\n"
                '    "z": {\n'
                '      "title": "Z",\n'
                '      "schema": {\n'
                '        "type": "number"\n'
                "      }\n"
                "    }\n"
                "  },\n"
                '  "outputs": {\n'
                '    "return_value": {\n'
                '      "title": "Return Value",\n'
                '      "schema": {\n'
                '        "type": "array",\n'
                '        "items": {}\n'
                "      }\n"
                "    }\n"
                "  }\n"
                "}\n"
            ),
            result.output,
        )

    def test_get_process_fail(self):
        result = self.invoke_cli("get-process", "f9")
        self.assertEqual(1, result.exit_code, msg=self.get_result_msg(result))
        self.assertTrue(
            "Process 'f9' not found." in result.output
            or "Process 'f9' not found." in result.stderr
        )

    def test_help(self):
        result = self.invoke_cli("--help")
        self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        self.assertIn(
            " `foobar` is a command-line tool to describe and execute",
            result.output,
        )

    def test_version(self):
        result = self.invoke_cli("--version")
        self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        self.assertEqual(f"1.0.0 (procodile {procodile_version})\n", result.output)

    @classmethod
    def get_result_msg(cls, result: typer.testing.Result):
        if result.exit_code != 0:
            return f"output was: [{result.output}]\nstderr was: [{result.stderr}]"
        else:
            return None


class AppWithRealClientTest(TestCase):
    def test_get_processes(self):
        """Test code in app so that the non-mocked Client is used."""
        cli = CliRegistryTest.new_cli()
        runner = typer.testing.CliRunner()
        result = runner.invoke(cli, ["list-processes"])
        # May succeed if dev-server is running
        self.assertTrue(
            result.exit_code in (0, 1), msg=f"exit code was {result.exit_code}"
        )
        if result.exit_code != 0:
            print(result.output)


class CliRegistryTest(CliTestMixin, TestCase):
    @classmethod
    def new_cli(cls):
        return new_cli(registry=registry, name="foobar", version="1.0.0")


class CliRegistryRefTest(CliTestMixin, TestCase):
    @classmethod
    def new_cli(cls):
        return new_cli(
            registry="tests.cli.test_cli:registry", name="foobar", version="1.0.0"
        )


class CliRegistryGetterTest(CliTestMixin, TestCase):
    @classmethod
    def new_cli(cls):
        def get_registry():
            return registry

        return new_cli(registry=get_registry, name="foobar", version="1.0.0")

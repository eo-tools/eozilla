#  Copyright (c) 2025-2026 by the Eozilla team and contributors
#  Permissions are hereby granted under the terms of the Apache 2.0 License:
#  https://opensource.org/license/apache-2-0.

import unittest
from collections import Counter
from pathlib import Path

import pytest

from gavicore.util.dynimp import get_extensions, import_value, load_extension

my_nice_number = 137
my_nice_string = "137"


@pytest.fixture
def extension_distribution(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dist_info = tmp_path / "dynimp_test_extensions-1.0.dist-info"
    dist_info.mkdir()
    (dist_info / "METADATA").write_text(
        "Name: dynimp-test-extensions\nVersion: 1.0\n", encoding="utf-8"
    )
    (dist_info / "entry_points.txt").write_text(
        "[dynimp_test.mappings]\n"
        "counter = collections:Counter\n"
        "plain = builtins:dict\n"
        "[dynimp_test.unrelated_class]\n"
        "wrong = builtins:list\n"
        "[dynimp_test.non_class]\n"
        "wrong = builtins:len\n"
        "[dynimp_test.unloadable]\n"
        "missing = builtins:missing_extension\n"
        "[dynimp_test.instances]\n"
        f"number = {__name__}:my_nice_number\n"
        f"text = {__name__}:my_nice_string\n"
        "unloadable = builtins:missing_extension\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))


@pytest.mark.usefixtures("extension_distribution")
def test_get_extensions() -> None:
    assert get_extensions("dynimp_test.mappings", dict) == [
        ("counter", Counter),
        ("plain", dict),
    ]
    assert get_extensions("dynimp_test.empty", dict) == []


@pytest.mark.usefixtures("extension_distribution")
@pytest.mark.parametrize(
    "group", ["dynimp_test.unrelated_class", "dynimp_test.non_class"]
)
def test_get_extensions_rejects_an_invalid_target(group: str) -> None:
    with pytest.raises(TypeError, match="'wrong'.*must refer to a subclass of dict"):
        get_extensions(group, dict)


@pytest.mark.usefixtures("extension_distribution")
def test_get_extensions_propagates_load_errors() -> None:
    with pytest.raises(AttributeError, match="missing_extension"):
        get_extensions("dynimp_test.unloadable", dict)


@pytest.mark.usefixtures("extension_distribution")
def test_load_extension_loads_only_the_named_instance() -> None:
    assert load_extension("dynimp_test.instances", "number", type=int) == my_nice_number


@pytest.mark.usefixtures("extension_distribution")
@pytest.mark.parametrize(
    "name,error,message",
    [
        ("unknown", ValueError, "Unknown extension 'unknown'.*dynimp_test.instances"),
        ("unloadable", ValueError, "Cannot load extension 'unloadable'"),
        ("text", TypeError, "Extension 'text'.*must be an instance of int"),
    ],
)
def test_load_extension_reports_invalid_registrations(name, error, message) -> None:
    with pytest.raises(error, match=message):
        load_extension("dynimp_test.instances", name, type=int)


@pytest.mark.usefixtures("extension_distribution")
def test_load_extension_rejects_duplicate_names_before_loading(tmp_path: Path) -> None:
    dist_info = tmp_path / "dynimp_other_extensions-1.0.dist-info"
    dist_info.mkdir()
    (dist_info / "METADATA").write_text(
        "Name: dynimp-other-extensions\nVersion: 1.0\n", encoding="utf-8"
    )
    (dist_info / "entry_points.txt").write_text(
        "[dynimp_test.instances]\nnumber = builtins:missing_extension\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Duplicate extension 'number'"):
        load_extension("dynimp_test.instances", "number", type=int)


class ImportAttributeTest(unittest.TestCase):
    def test_ok(self):
        self.assertEqual(
            137,
            import_value(
                "tests.util.test_dynimp:my_nice_number", type=int, name="nice number"
            ),
        )

    def test_invalid_ref(self):
        self.assert_fails(
            "hello.num",
            r"The nice number reference must be passed in the form "
            r"'path\.to\.module\:attr', but got 'hello\.num'\.",
        )

    def test_invalid_module(self):
        self.assert_fails(
            "hel.lo:num",
            r"Cannot import module 'hel.lo'\.",
        )

    def test_invalid_attrib(self):
        self.assert_fails(
            "tests.util.test_dynimp:num",
            r"Module 'tests\.util\.test_dynimp' "
            r"has no attribute 'num'\.",
        )

    def test_invalid_type(self):
        self.assert_fails(
            "tests.util.test_dynimp:my_nice_string",
            r"The reference 'tests\.util\.test_dynimp:my_nice_string' "
            r"should refer to a nice number of type int, but got type str\.",
            exc=TypeError,
        )

    # noinspection PyMethodMayBeStatic
    def assert_fails(
        self,
        value: str | None,
        match: str,
        exc: type[Exception] = ValueError,
    ):
        with pytest.raises(exc, match=match):
            import_value(value, type=int, name="nice number")

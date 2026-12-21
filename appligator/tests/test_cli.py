#  Copyright (c) 2025-2026 by the Eozilla team and contributors
#  Permissions are hereby granted under the terms of the Apache 2.0 License:
#  https://opensource.org/license/apache-2-0.

import json
import tempfile
from pathlib import Path
from typing import Annotated
from unittest import TestCase
from unittest.mock import patch

import pytest
import typer
from pydantic import Field
from rich.text import Text
from typer import Context
from typer.core import TyperGroup
from typer.main import get_command
from typer.testing import CliRunner

from appligator import Generator, GeneratorConfig, __version__
from appligator.airflow.config import AirflowConfig
from appligator.airflow.generator import AirflowGenerator
from appligator.cli import cli
from appligator.config import CliInput
from procodile import ProcessRegistry
from procodile.cli import new_cli

runner = CliRunner()


@pytest.fixture
def installed_generator(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "test_appligator_generator.py").write_text(
        """\
from __future__ import annotations

from typing import Annotated

import typer

from pydantic import Field

from appligator import Generator, GeneratorConfig
from appligator.config import CliInput
from procodile import ProcessRegistry

registry = ProcessRegistry()


class ExampleConfig(GeneratorConfig):
    label: Annotated[str, typer.Argument()]
    count: int = Field(default=1, ge=1, description="Number of files.")
    settings: Annotated[dict[str, int], CliInput(None)] = Field(default_factory=dict)


class ExampleGenerator(Generator[ExampleConfig]):
    '''
    Generate example output from a registry.
    Print one line containing the count and label.
    '''

    config_type = ExampleConfig

    def generate(self, processes: ProcessRegistry, /, config: ExampleConfig) -> None:
        '''Print the requested count and label.'''
        assert processes is registry
        assert isinstance(config, ExampleConfig)
        typer.echo(f'Generated {config.count} {config.label}')


class CustomGenerator(Generator[GeneratorConfig]):
    config_type = GeneratorConfig

    def resolve_registry(self, reference: str) -> ProcessRegistry:
        if reference == "custom-reference":
            return registry
        raise ValueError(f"Unknown custom registry: {reference}")

    def generate(self, processes: ProcessRegistry, /, config: GeneratorConfig) -> None:
        assert processes is registry
        typer.echo("Used the custom registry")


example = ExampleGenerator()
custom = CustomGenerator()
""",
        encoding="utf-8",
    )
    for package, registrations in (
        (
            "test_appligator_generator",
            "example = test_appligator_generator:example\n"
            "custom = test_appligator_generator:custom\n"
            "broken = missing_generator:generate\n"
            "invalid = builtins:__name__\n"
            "duplicate = missing_generator:generate\n",
        ),
        ("test_appligator_duplicate", "duplicate = other_missing_generator:generate\n"),
    ):
        dist_info = tmp_path / f"{package}-1.0.dist-info"
        dist_info.mkdir()
        (dist_info / "METADATA").write_text(
            f"Name: {package}\nVersion: 1.0\n", encoding="utf-8"
        )
        (dist_info / "entry_points.txt").write_text(
            f"[eozilla.appligator.generators]\n{registrations}", encoding="utf-8"
        )
    monkeypatch.syspath_prepend(str(tmp_path))


@pytest.mark.usefixtures("installed_generator")
def test_generator_typed_options():
    with patch("appligator.cli.load_extension", side_effect=AssertionError):
        assert runner.invoke(cli, ["--help"]).exit_code == 0
        assert runner.invoke(cli, ["--version"]).exit_code == 0

    help_result = runner.invoke(cli, ["generate", "example", "--help"])
    assert help_result.exit_code == 0, help_result.exception
    help_text = Text.from_ansi(help_result.output).plain
    assert "Generate example output from a registry." in help_text
    assert "Print one line containing the count and label." in " ".join(
        help_text.split()
    )
    assert "Print the requested count and label." not in help_text
    assert "--count" in help_text
    assert "Number of files." in help_text
    assert "--settings" not in help_text
    assert "--dags-folder" not in help_text

    args = ["generate", "example", "test_appligator_generator:registry", "files"]
    result = runner.invoke(cli, [*args, "--count", "2"])
    assert result.exit_code == 0, result.exception
    assert result.output == "Generated 2 files\n"
    assert runner.invoke(cli, [*args, "--count", "0"]).exit_code == 2


@pytest.mark.usefixtures("installed_generator")
def test_generator_config_file_and_cli_overrides(tmp_path: Path):
    path = tmp_path / "example.yaml"
    path.write_text(
        "label: reports\ncount: 3\nsettings: {layout: 1}\n", encoding="utf-8"
    )
    args = [
        "generate",
        "example",
        "test_appligator_generator:registry",
        "--config-file",
        str(path),
    ]

    result = runner.invoke(cli, args)
    assert result.exit_code == 0, result.exception
    assert result.output == "Generated 3 reports\n"

    result = runner.invoke(cli, [*args, "--count", "2", "files"])
    assert result.exit_code == 0, result.exception
    assert result.output == "Generated 2 files\n"

    path.write_text("label: reports\nunknown: value\n", encoding="utf-8")
    result = runner.invoke(cli, args)
    assert result.exit_code == 2
    output = Text.from_ansi(result.output).plain
    assert "--config-file" in output
    assert "Extra inputs are not permitted" in output


def _run_generator(
    config_model: type[GeneratorConfig],
    *args: str,
    env: dict[str, str] | None = None,
    input: str | None = None,
):
    class ConfigGenerator(Generator[GeneratorConfig]):
        config_type = config_model

        def resolve_registry(self, reference: str) -> ProcessRegistry:
            assert reference == "test-registry"
            return ProcessRegistry()

        def generate(self, registry: ProcessRegistry, /, config: GeneratorConfig):
            typer.echo(config.model_dump_json())

    with patch("appligator.cli.load_extension", return_value=ConfigGenerator()):
        return runner.invoke(
            cli, ["generate", "example", "test-registry", *args], env=env, input=input
        )


@pytest.mark.parametrize(
    "use_file, env_value, cli_args, expected",
    [
        (False, None, (), 1),
        (True, None, (), 2),
        (False, "3", (), 3),
        (True, "3", (), 3),
        (True, "3", ("--count", "4"), 4),
    ],
)
def test_generator_config_precedence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    use_file: bool,
    env_value: str | None,
    cli_args: tuple[str, ...],
    expected: int,
):
    class Config(GeneratorConfig):
        count: Annotated[int, typer.Option(envvar="APPLIGATOR_TEST_COUNT")] = 1

    monkeypatch.delenv("APPLIGATOR_TEST_COUNT", raising=False)
    if env_value is not None:
        monkeypatch.setenv("APPLIGATOR_TEST_COUNT", env_value)
    args = ()
    if use_file:
        path = tmp_path / "settings.yaml"
        path.write_text("count: 2\n", encoding="utf-8")
        args = ("--config-file", str(path))

    result = _run_generator(Config, *args, *cli_args)
    assert result.exit_code == 0, result.exception
    assert json.loads(result.output) == {"count": expected}


def test_generator_prompt_overrides_yaml(tmp_path: Path):
    class Config(GeneratorConfig):
        label: Annotated[str, typer.Option(prompt=True)] = "default"

    path = tmp_path / "settings.yaml"
    path.write_text("label: from YAML\n", encoding="utf-8")
    result = _run_generator(Config, "--config-file", str(path), input="from prompt\n")
    assert result.exit_code == 0, result.exception
    assert json.loads(result.output.splitlines()[-1]) == {"label": "from prompt"}


@pytest.mark.parametrize(
    "label_args, expected_label",
    [
        ((), "from YAML"),
        (("--label", ""), "from YAML"),
        (("--label", "from CLI"), "FROM CLI"),
    ],
    ids=["omitted", "empty", "supplied"],
)
def test_generator_option_callback_respects_yaml(
    tmp_path: Path, label_args: tuple[str, ...], expected_label: str
):
    def format_label(value: str | None) -> str | None:
        if value is None:
            return "CALLBACK DEFAULT"
        return value.upper() or None

    class Config(GeneratorConfig):
        label: Annotated[str, typer.Option(callback=format_label)] = "default"

    path = tmp_path / "settings.yaml"
    path.write_text("label: from YAML\n", encoding="utf-8")
    result = _run_generator(Config, "--config-file", str(path), *label_args)
    assert result.exit_code == 0, result.exception
    assert json.loads(result.output) == {"label": expected_label}


@pytest.mark.parametrize("use_file", [False, True])
def test_generator_cli_overrides_aliased_field(tmp_path: Path, use_file: bool):
    class Config(GeneratorConfig):
        output_folder: str = Field(alias="outputFolder")

    args: tuple[str, ...] = ()
    if use_file:
        path = tmp_path / "settings.yaml"
        path.write_text("outputFolder: from YAML\n", encoding="utf-8")
        args = ("--config-file", str(path))

    result = _run_generator(Config, *args, "--output-folder", "from CLI")
    assert result.exit_code == 0, result.exception
    assert json.loads(result.output) == {"output_folder": "from CLI"}


def test_generator_fields_can_share_appligator_parameter_names(tmp_path: Path):
    class Config(GeneratorConfig):
        process_registry_spec: str
        version: str
        config_file: bool = True

    result = _run_generator(Config, "--help")
    assert result.exit_code == 0, result.exception
    output = Text.from_ansi(result.output).plain
    for option in ("--version", "--generator-version", "--config-file"):
        assert option in output

    path = tmp_path / "settings.yaml"
    path.write_text("version: from YAML\n", encoding="utf-8")
    result = _run_generator(
        Config,
        "--config-file",
        str(path),
        "--process-registry-spec",
        "field value",
        "--generator-version",
        "from CLI",
        "--no-generator-config-file",
    )
    assert result.exit_code == 0, result.exception
    assert json.loads(result.output) == {
        "process_registry_spec": "field value",
        "version": "from CLI",
        "config_file": False,
    }
    result = _run_generator(Config, "--version")
    assert result.exit_code == 0, result.exception
    assert result.output == __version__ + "\n"


def test_generator_custom_option_cannot_shadow_appligator_flag():
    class Config(GeneratorConfig):
        app_version: Annotated[str, typer.Option("--version")] = "default"

    result = _run_generator(Config, "--help")
    assert result.exit_code == 2
    assert "--version is reserved by Appligator" in Text.from_ansi(result.output).plain

    completion = _run_generator(
        Config,
        env={
            "_APPLIGATOR_COMPLETE": "complete_bash",
            "COMP_WORDS": "appligator generate example --",
            "COMP_CWORD": "3",
        },
    )
    assert completion.exit_code == 0, completion.exception
    assert completion.output.splitlines() == ["--help"]


def test_generator_cli_converter_reports_invalid_value():
    class Config(GeneratorConfig):
        number: Annotated[int, CliInput(str, int), typer.Option("--item-count")]

    result = _run_generator(Config, "--item-count", "bogus")
    assert result.exit_code == 2
    output = Text.from_ansi(result.output).plain
    assert "Invalid value for '--item-count'" in output
    assert "bogus" in output


@pytest.mark.usefixtures("installed_generator")
@pytest.mark.parametrize("command", ["generate", "generator"])
def test_generator_listing(command: str):
    listing = runner.invoke(cli, [command, "--help"])
    assert listing.exit_code == 0, listing.exception
    listing_text = Text.from_ansi(listing.output).plain
    assert f" {command} [OPTIONS] GENERATOR [ARGS]..." in listing_text
    assert any(
        "example" in line and "Generate example output from a registry." in line
        for line in listing_text.splitlines()
    )
    assert "Print one line" not in listing_text
    for name in ("broken", "custom", "duplicate", "invalid"):
        assert name in listing_text
    assert "Generate Airflow 3+ DAGs from the given process registry." in listing_text
    assert "--dags-folder" not in listing_text


def test_airflow_help_uses_generator_description():
    result = runner.invoke(cli, ["generate", "airflow", "--help"])
    assert result.exit_code == 0, result.exception
    help_text = Text.from_ansi(result.output).plain
    assert "Generate Airflow 3+ DAGs from the given process registry." in help_text
    assert "Generate various application formats from your processes." not in help_text
    assert "--dags-folder" in help_text


@pytest.fixture
def airflow_registry() -> ProcessRegistry:
    registry = ProcessRegistry()

    @registry.main(id="example")
    def example(value: int) -> int:
        return value

    return registry


def test_airflow_generate_with_typed_config(
    tmp_path: Path, airflow_registry: ProcessRegistry
):
    generator = AirflowGenerator()
    config = generator.config_type(
        dags_folder=tmp_path / "dags",
        image_name="example:typed",
        dag_name="typed_dag",
        secret_names=["typed-secret"],
        cpu_request="500m",
    )
    assert isinstance(config, AirflowConfig)
    generator.generate(airflow_registry, config=config)
    source = (config.dags_folder / "typed_dag.py").read_text(encoding="utf-8")
    assert 'image="example:typed"' in source
    assert "typed-secret" in source
    assert "500m" in source


@pytest.mark.parametrize(
    "file_skip_build, build_flags, expect_build",
    [
        ("false", (), True),
        ("false", ("--skip-build",), False),
        ("true", ("--no-skip-build",), True),
    ],
)
def test_airflow_config_file_controls_output_and_build(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    airflow_registry: ProcessRegistry,
    file_skip_build: str,
    build_flags: tuple[str, ...],
    expect_build: bool,
):
    monkeypatch.chdir(tmp_path)
    config_file = tmp_path / "airflow.yaml"
    config_file.write_text(
        f"dags_folder: dags\nskip_build: {file_skip_build}\n", encoding="utf-8"
    )
    with (
        patch.object(
            ProcessRegistry, "resolve_reference", return_value=airflow_registry
        ),
        patch(
            "appligator.airflow.gen_image.gen_image", return_value="example:built"
        ) as build,
    ):
        result = runner.invoke(
            cli,
            [
                "generate",
                "airflow",
                "example",
                "--config-file",
                str(config_file),
                *build_flags,
            ],
        )
    assert result.exit_code == 0, result.exception
    assert build.called is expect_build
    assert (tmp_path / "dags" / "example.py").is_file()


@pytest.mark.usefixtures("installed_generator")
def test_generator_overrides_registry_resolution():
    with patch.object(ProcessRegistry, "resolve_reference", side_effect=AssertionError):
        result = runner.invoke(cli, ["generate", "custom", "custom-reference"])
        assert result.exit_code == 0, result.exception
        assert result.output == "Used the custom registry\n"

        invalid = runner.invoke(cli, ["generate", "custom", "unknown"])
    assert invalid.exit_code == 2
    assert "Unknown custom registry: unknown" in invalid.output
    assert "Used the custom registry" not in invalid.output


@pytest.mark.usefixtures("installed_generator")
@pytest.mark.parametrize(
    "name,message",
    [
        ("missing", "Unknown generator 'missing'"),
        ("duplicate", "Duplicate generator 'duplicate'"),
        ("broken", "Cannot load generator 'broken'"),
        ("invalid", "Generator 'invalid'"),
    ],
)
def test_generator_errors(name: str, message: str):
    result = runner.invoke(cli, ["generate", name])
    assert result.exit_code == 2
    assert message in result.output


@pytest.mark.usefixtures("installed_generator")
def test_generator_command_lookup_returns_none_for_unknown_name():
    """Look up generator names through Typer's metadata-only command interface."""
    root = get_command(cli)
    assert isinstance(root, TyperGroup)
    with Context(root) as root_context:
        generate = root.get_command(root_context, "generate")
        assert isinstance(generate, TyperGroup)
        with Context(generate, parent=root_context) as generate_context:
            assert generate.get_command(generate_context, "not-registered") is None


@pytest.mark.usefixtures("installed_generator")
def test_generator_name_completion_uses_metadata():
    with patch("appligator.cli.load_extension", side_effect=AssertionError):
        result = runner.invoke(
            cli,
            prog_name="appligator",
            env={
                "_APPLIGATOR_COMPLETE": "complete_bash",
                "COMP_WORDS": "appligator generate ex",
                "COMP_CWORD": "2",
            },
        )
    assert result.exit_code == 0, result.exception
    assert result.output.splitlines() == ["example"]


@pytest.mark.usefixtures("installed_generator")
def test_shell_completion_recovers_from_generator_load_error():
    """Complete an option after a broken generator using Bash's completion request."""
    result = runner.invoke(
        cli,
        prog_name="appligator",
        env={
            "_APPLIGATOR_COMPLETE": "complete_bash",
            "COMP_WORDS": "appligator generate broken --",
            "COMP_CWORD": "3",
        },
    )
    assert result.exit_code == 0, result.exception
    assert result.output.splitlines() == ["--help"]


@pytest.mark.parametrize("name", ["generate", "generator"])
def test_legacy_registry_named_like_a_command(tmp_path: Path, name: str):
    with patch.object(
        ProcessRegistry, "resolve_reference", return_value=ProcessRegistry()
    ) as resolve:
        result = runner.invoke(cli, ["--dags-folder", str(tmp_path), "--", name])
    assert result.exit_code == 0, result.exception
    resolve.assert_called_once_with(name)


@pytest.mark.parametrize("reference", [[], ["unknown-registry"]])
def test_airflow_version_without_resolving_registry(reference):
    with patch.object(ProcessRegistry, "resolve_reference", side_effect=AssertionError):
        result = runner.invoke(cli, ["generate", "airflow", *reference, "--version"])
    assert result.exit_code == 0, result.exception
    assert result.output == __version__ + "\n"


def test_installed_registry_is_available_in_both_clis(tmp_path: Path, monkeypatch):
    module = "test_procodile_registry_plugin"
    name = "test_plugin_processes"
    (tmp_path / f"{module}.py").write_text(
        "from procodile import ProcessRegistry\n"
        "\n"
        "registry = ProcessRegistry()\n"
        "\n"
        "@registry.process(id='plugin_process')\n"
        "def plugin_process(value: int) -> int:\n"
        "    return value * 2\n",
        encoding="utf-8",
    )
    dist_info = tmp_path / f"{module}-1.0.dist-info"
    dist_info.mkdir()
    (dist_info / "METADATA").write_text(
        "Name: test-procodile-registry-plugin\nVersion: 1.0\n", encoding="utf-8"
    )
    (dist_info / "entry_points.txt").write_text(
        "[eozilla.procodile.process_registries]\n"
        f"{name} = {module}:registry\n"
        "unloadable = builtins:missing_registry\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))

    registry = ProcessRegistry.resolve_reference(name)
    assert registry is ProcessRegistry.resolve_reference(f"{module}:registry")

    process_cli = new_cli(registry=name, name="plugin-cli", version="1.0")
    result = runner.invoke(process_cli, ["list-processes"])
    assert result.exit_code == 0, result.exception
    assert set(json.loads(result.output)) == {"plugin_process"}

    dags_folder = tmp_path / "dags"
    result = runner.invoke(
        cli, [name, "--dags-folder", str(dags_folder), "--skip-build"]
    )
    assert result.exit_code == 0, result.exception
    assert (dags_folder / "plugin_process.py").is_file()

    selected_folder = tmp_path / "selected-dags"
    result = runner.invoke(
        cli, ["generate", "airflow", name, "--dags-folder", str(selected_folder)]
    )
    assert result.exit_code == 0, result.exception
    assert (selected_folder / "plugin_process.py").is_file()


class CliTest(TestCase):
    def test_help(self):
        result = runner.invoke(cli, ["--help"])
        print(result.output)
        self.assertEqual(0, result.exit_code)
        self.assertIn(
            "Generate various application formats from your processes.",
            result.output,
        )

    def test_version(self):
        result = runner.invoke(cli, ["--version"])
        self.assertEqual(0, result.exit_code)
        self.assertEqual(__version__ + "\n", result.output)

    def test_version_with_legacy_options(self):
        result = runner.invoke(cli, ["--version", "--dags-folder", "."])
        self.assertEqual(0, result.exit_code)
        self.assertEqual(__version__ + "\n", result.output)

    def test_missing_process_registry_spec(self):
        result = runner.invoke(cli, [])
        self.assertEqual(1, result.exit_code)

    def test_run(self):
        with patch(
            "appligator.airflow.gen_image.gen_image",
            return_value="fake-image:latest",
        ):
            with tempfile.TemporaryDirectory() as tmpdir:
                result = runner.invoke(
                    cli,
                    [
                        "wraptile.services.local.testing:service.process_registry",
                        "--dags-folder",
                        tmpdir,
                    ],
                )
                self.assertEqual(0, result.exit_code, msg=result.output)
                files = Path(tmpdir).glob("*.py")
                self.assertTrue(len(list(files)) >= 5)

    def test_pvc_mount_appears_in_generated_dag(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            result = runner.invoke(
                cli,
                [
                    "wraptile.services.local.testing:service.process_registry",
                    "--dags-folder",
                    tmpdir,
                    "--pvc-mount",
                    "my-vol:my-pvc:/mnt/data",
                ],
            )
            self.assertEqual(0, result.exit_code, msg=result.output)
            dag_files = list(Path(tmpdir).glob("*.py"))
            self.assertTrue(len(dag_files) >= 1)
            content = dag_files[0].read_text(encoding="utf-8")
            self.assertIn(
                "persistent_volume_claim=k8s.V1PersistentVolumeClaimVolumeSource(",
                content,
            )
            self.assertIn(
                'k8s.V1VolumeMount(name="my-vol", mount_path="/mnt/data")', content
            )

    def test_config_map_mount_appears_in_generated_dag(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            result = runner.invoke(
                cli,
                [
                    "wraptile.services.local.testing:service.process_registry",
                    "--dags-folder",
                    tmpdir,
                    "--config-map-mount",
                    "my-cm:app-config:/etc/config",
                ],
            )
            self.assertEqual(0, result.exit_code, msg=result.output)
            dag_files = list(Path(tmpdir).glob("*.py"))
            content = dag_files[0].read_text(encoding="utf-8")
            self.assertIn(
                'config_map=k8s.V1ConfigMapVolumeSource(name="app-config")', content
            )
            self.assertIn(
                'k8s.V1VolumeMount(name="my-cm", mount_path="/etc/config")', content
            )
            self.assertNotIn("sub_path", content)

    def test_config_map_mount_with_sub_path_appears_in_generated_dag(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            result = runner.invoke(
                cli,
                [
                    "wraptile.services.local.testing:service.process_registry",
                    "--dags-folder",
                    tmpdir,
                    "--config-map-mount",
                    "settings:app-config:/app/settings.yaml:settings.yaml",
                ],
            )
            self.assertEqual(0, result.exit_code, msg=result.output)
            dag_files = list(Path(tmpdir).glob("*.py"))
            content = dag_files[0].read_text(encoding="utf-8")
            self.assertIn('sub_path="settings.yaml"', content)

    def test_invalid_pvc_mount_format_exits_with_error(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            result = runner.invoke(
                cli,
                [
                    "wraptile.services.local.testing:service.process_registry",
                    "--dags-folder",
                    tmpdir,
                    "--pvc-mount",
                    "only-two-parts:missing-mount-path",
                ],
            )
            self.assertEqual(1, result.exit_code)
            self.assertIn(
                "--pvc-mount must be name:claim_name:mount_path", result.output
            )

    def test_invalid_config_map_mount_format_exits_with_error(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            result = runner.invoke(
                cli,
                [
                    "wraptile.services.local.testing:service.process_registry",
                    "--dags-folder",
                    tmpdir,
                    "--config-map-mount",
                    "only-one-part",
                ],
            )
            self.assertEqual(1, result.exit_code)
            self.assertIn("--config-map-mount must be", result.output)

    def test_dag_name_with_multiple_processes_uses_suffix(self):
        """Exercises the multi + dag_name branch: file_stem = f"{dag_name}_{process_id}"."""
        with tempfile.TemporaryDirectory() as tmpdir:
            result = runner.invoke(
                cli,
                [
                    # registry has multiple processes so multi=True
                    "wraptile.services.local.testing:service.process_registry",
                    "--dags-folder",
                    tmpdir,
                    "--dag-name",
                    "mydag",
                ],
            )
            self.assertEqual(0, result.exit_code, msg=result.output)
            stems = [f.stem for f in Path(tmpdir).glob("*.py")]
            # every file should be prefixed with the dag_name
            self.assertTrue(all(s.startswith("mydag_") for s in stems), stems)

    def test_no_skip_build_calls_gen_image(self):
        """Exercises the --no-skip-build path (gen_image call)."""
        for prefix in ([], ["generate", "airflow"]):
            with (
                self.subTest(prefix=prefix),
                patch(
                    "appligator.airflow.gen_image.gen_image",
                    return_value="built-image:latest",
                ) as mock_gen_image,
                tempfile.TemporaryDirectory() as tmpdir,
            ):
                result = runner.invoke(
                    cli,
                    [
                        *prefix,
                        "wraptile.services.local.testing:service.process_registry",
                        "--dags-folder",
                        tmpdir,
                        "--no-skip-build",
                    ],
                )
                self.assertEqual(0, result.exit_code, msg=result.output)
                mock_gen_image.assert_called()

    def test_config_file_values_used(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg = Path(tmpdir) / "appligator-config.yaml"
            cfg.write_text(
                "secret_names:\n  - from-file-secret\n"
                "pvc_mounts:\n"
                "  - name: file-vol\n"
                "    claim_name: file-pvc\n"
                "    mount_path: /mnt/file\n",
                encoding="utf-8",
            )
            result = runner.invoke(
                cli,
                [
                    "wraptile.services.local.testing:service.process_registry",
                    "--dags-folder",
                    tmpdir,
                    "--config-file",
                    str(cfg),
                ],
            )
            self.assertEqual(0, result.exit_code, msg=result.output)
            dag_files = list(Path(tmpdir).glob("*.py"))
            content = dag_files[0].read_text(encoding="utf-8")
            self.assertIn("from-file-secret", content)
            self.assertIn('claim_name="file-pvc"', content)

    def test_config_map_mount_from_config_file(self):
        """Exercises the cfg.config_map_mounts fallback in effective_config_map_mounts."""
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg = Path(tmpdir) / "appligator-config.yaml"
            cfg.write_text(
                "config_map_mounts:\n"
                "  - name: file-cm\n"
                "    config_map_name: file-config\n"
                "    mount_path: /etc/file-config\n",
                encoding="utf-8",
            )
            result = runner.invoke(
                cli,
                [
                    "wraptile.services.local.testing:service.process_registry",
                    "--dags-folder",
                    tmpdir,
                    "--config-file",
                    str(cfg),
                ],
            )
            self.assertEqual(0, result.exit_code, msg=result.output)
            content = list(Path(tmpdir).glob("*.py"))[0].read_text(encoding="utf-8")
            self.assertIn(
                'config_map=k8s.V1ConfigMapVolumeSource(name="file-config")', content
            )

    def test_cli_flag_overrides_config_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg = Path(tmpdir) / "appligator-config.yaml"
            cfg.write_text("secret_names:\n  - file-secret\n", encoding="utf-8")
            result = runner.invoke(
                cli,
                [
                    "wraptile.services.local.testing:service.process_registry",
                    "--dags-folder",
                    tmpdir,
                    "--config-file",
                    str(cfg),
                    "--secret-name",
                    "cli-secret",
                ],
            )
            self.assertEqual(0, result.exit_code, msg=result.output)
            dag_files = list(Path(tmpdir).glob("*.py"))
            content = dag_files[0].read_text(encoding="utf-8")
            self.assertIn("cli-secret", content)
            self.assertNotIn("file-secret", content)

    def test_node_selector_appears_in_generated_dag(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            result = runner.invoke(
                cli,
                [
                    "wraptile.services.local.testing:service.process_registry",
                    "--dags-folder",
                    tmpdir,
                    "--node-selector",
                    "pool=airflow-workers-big",
                ],
            )
            self.assertEqual(0, result.exit_code, msg=result.output)
            content = list(Path(tmpdir).glob("*.py"))[0].read_text(encoding="utf-8")
            self.assertIn('_node_selector = {"pool": "airflow-workers-big"}', content)
            self.assertIn("node_selector=_node_selector", content)

    def test_invalid_node_selector_format_exits_with_error(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            result = runner.invoke(
                cli,
                [
                    "wraptile.services.local.testing:service.process_registry",
                    "--dags-folder",
                    tmpdir,
                    "--node-selector",
                    "no-equals-sign",
                ],
            )
            self.assertEqual(1, result.exit_code)
            self.assertIn("--node-selector must be key=value", result.output)

    def test_toleration_appears_in_generated_dag(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            result = runner.invoke(
                cli,
                [
                    "wraptile.services.local.testing:service.process_registry",
                    "--dags-folder",
                    tmpdir,
                    "--toleration",
                    "airflow/component:Equal:worker:NoSchedule",
                ],
            )
            self.assertEqual(0, result.exit_code, msg=result.output)
            content = list(Path(tmpdir).glob("*.py"))[0].read_text(encoding="utf-8")
            self.assertIn("_tolerations = [", content)
            self.assertIn('key="airflow/component"', content)
            self.assertIn("tolerations=_tolerations", content)

    def test_invalid_toleration_format_exits_with_error(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            result = runner.invoke(
                cli,
                [
                    "wraptile.services.local.testing:service.process_registry",
                    "--dags-folder",
                    tmpdir,
                    "--toleration",
                    "justkey",
                ],
            )
            self.assertEqual(1, result.exit_code)
            self.assertIn("--toleration must be key:operator", result.output)

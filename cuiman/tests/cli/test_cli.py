#  Copyright (c) 2025-2026 by the Eozilla team and contributors
#  Permissions are hereby granted under the terms of the Apache 2.0 License:
#  https://opensource.org/license/apache-2-0.

import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from unittest import TestCase
from unittest.mock import MagicMock, patch

import remotestate as rs
import typer.testing
import yaml

from cuiman import Client, ClientConfig, __version__

# noinspection PyProtectedMember
from cuiman.cli.cli import (
    _offer_login_after_config,
    _wait_until_interrupted,
    cli,
    new_cli,
)
from gavicore.util.testing import use_temp_dir

from ..helpers import MockTransport

ANSI_ESCAPE_PATTERN = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


def invoke_cli(*args: str) -> typer.testing.Result:
    def get_mock_client(_config_path: str | None):
        return Client(api_url="https://abc.de", _transport=MockTransport())

    runner = typer.testing.CliRunner()
    return runner.invoke(cli, args, obj={"get_client": get_mock_client})


class CliTest(TestCase):
    @patch("cuiman.cli.config.typer.prompt")
    def test_configure_without_terminal_fails_before_prompting(self, prompt):
        with use_temp_dir():
            path = Path("config.yaml")
            result = invoke_cli("configure", "--config", str(path))
            self.assertEqual(1, result.exit_code)
            self.assertIn("requires a terminal", result.output)
            self.assertFalse(path.exists())
        prompt.assert_not_called()

    @patch("cuiman.cli.config.typer.prompt")
    def test_configure_without_terminal_accepts_complete_options(self, prompt):
        with use_temp_dir():
            path = Path("config.yaml")
            result = invoke_cli(
                "configure",
                "--config",
                str(path),
                "--api-url",
                "https://processing.test",
                "--auth-type",
                "none",
            )
            self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
            self.assertEqual(
                "https://processing.test/", yaml.safe_load(path.read_text())["api_url"]
            )
        prompt.assert_not_called()

    @patch("cuiman.cli.cli.sys")
    @patch(
        "cuiman.cli.config.typer.prompt",
        side_effect=["https://processing.test", "none"],
    )
    def test_configure_with_terminal_prompts(self, prompt, cli_sys):
        cli_sys.stdin.isatty.return_value = True
        with use_temp_dir():
            path = Path("config.yaml")
            result = invoke_cli("configure", "--config", str(path))
            self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
            self.assertEqual(
                "https://processing.test/", yaml.safe_load(path.read_text())["api_url"]
            )
        self.assertEqual(2, prompt.call_count)

    def test_help(self):
        result = invoke_cli("--help")
        self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        self.assertIn("tool.", result.output)

    def test_version(self):
        result = invoke_cli("--version")
        self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        self.assertEqual(__version__ + "\n", result.output)

    def test_configure(self):
        config_path = Path("config.cfg")
        result = invoke_cli(
            "configure",
            "-c",
            str(config_path),
            "--api-url",
            "http://localhorst:2357",
            "--auth-type",
            "login",
            "--login-url",
            "http://localhorst:2357/auth/login",
            "--access-token-header",
            "",
        )
        self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        self.assertTrue(config_path.exists())
        with open(config_path) as f:
            config = yaml.safe_load(f.read())
            self.assertEqual(
                {
                    "api_url": "http://localhorst:2357/",
                    "auth": {
                        "auth_type": "login",
                        "login_url": "http://localhorst:2357/auth/login",
                    },
                },
                config,
            )
        config_path.unlink()

    def test_configure_with_invalid_auth_method(self):
        config_path = Path("config.cfg")
        result = invoke_cli(
            "configure",
            "-c",
            str(config_path),
            "--api-url",
            "http://localhost:2357",
            "--auth-type",
            "torken",  # INVALID
        )
        self.assertEqual(1, result.exit_code, msg=self.get_result_msg(result))
        self.assertTrue("Invalid authentication type: torken" in result.stderr)
        if config_path.exists():
            config_path.unlink()

    def test_configure_oidc_with_public_options(self):
        with use_temp_dir():
            config_path = Path("oidc-config.yaml")
            result = invoke_cli(
                "configure",
                "--config",
                str(config_path),
                "--api-url",
                "https://processes.example.test",
                "--auth-type",
                "oidc",
                "--issuer-url",
                "https://identity.example.test/tenant",
                "--client-id",
                "client",
                "--scope",
                "profile",
                "--scope",
                "email",
            )

            self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
            self.assertEqual(
                {
                    "api_url": "https://processes.example.test/",
                    "auth": {
                        "auth_type": "oidc",
                        "issuer_url": "https://identity.example.test/tenant",
                        "client_id": "client",
                        "scopes": ["openid", "profile", "email"],
                    },
                },
                yaml.safe_load(config_path.read_text()),
            )

    def test_configure_rejects_secret_options(self):
        result = invoke_cli(
            "configure",
            "--api-url",
            "http://localhost:2357",
            "--auth-type",
            "token",
            "--access-token",
            "token",
        )

        self.assertEqual(2, result.exit_code, msg=self.get_result_msg(result))
        error_message = ANSI_ESCAPE_PATTERN.sub("", result.stderr)
        self.assertIn("No such option: --access-token", error_message)

    @patch("cuiman.cli.cli.typer.confirm")
    @patch("cuiman.cli.cli.sys.stdin.isatty", return_value=True)
    def test_configure_with_none_auth_does_not_offer_login(
        self, _isatty: MagicMock, confirm: MagicMock
    ):
        with use_temp_dir():
            result = invoke_cli(
                "configure",
                "--api-url",
                "http://localhost:2357",
                "--auth-type",
                "none",
            )

        self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        confirm.assert_not_called()

    @patch("cuiman.cli.config.login_client_with_prompt")
    @patch("cuiman.cli.cli.typer.confirm", return_value=True)
    @patch("cuiman.cli.cli.sys.stdin.isatty", return_value=True)
    def test_configure_offers_login_for_authenticated_service(
        self,
        _isatty: MagicMock,
        _confirm: MagicMock,
        login_client_with_prompt: MagicMock,
    ):
        with use_temp_dir():
            config_path = Path("config")
            ClientConfig(
                api_url="http://localhost:2357", auth={"auth_type": "token"}
            ).write(config_path)

            _offer_login_after_config(config_path)

        login_client_with_prompt.assert_called_once_with(
            config_path, config_type=ClientConfig
        )

    @patch(
        "cuiman.cli.config.login_client_with_prompt",
        side_effect=ValueError("bad login"),
    )
    @patch("cuiman.cli.cli.typer.confirm", return_value=True)
    @patch("cuiman.cli.cli.sys.stdin.isatty", return_value=True)
    def test_configure_stops_when_offered_login_fails(
        self,
        _isatty: MagicMock,
        _confirm: MagicMock,
        _login_client_with_prompt: MagicMock,
    ):
        with use_temp_dir():
            config_path = Path("config")
            ClientConfig(
                api_url="http://localhost:2357", auth={"auth_type": "token"}
            ).write(config_path)

            with self.assertRaises(typer.Exit) as exit_error:
                _offer_login_after_config(config_path)

        self.assertEqual(1, exit_error.exception.exit_code)

    @patch("cuiman.cli.config.login_client_with_prompt")
    def test_login(self, login_client_with_prompt: MagicMock):
        result = invoke_cli("login", "--config", "client-config.yaml")

        self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        login_client_with_prompt.assert_called_once_with(
            "client-config.yaml",
            config_type=ClientConfig,
            no_browser=False,
            force=False,
            interactive=True,
        )

    @patch("cuiman.cli.config.login_client_with_prompt")
    def test_login_without_opening_a_browser(self, login_client_with_prompt: MagicMock):
        result = invoke_cli("login", "--config", "client-config.yaml", "--no-browser")

        self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        login_client_with_prompt.assert_called_once_with(
            "client-config.yaml",
            config_type=ClientConfig,
            no_browser=True,
            force=False,
            interactive=True,
        )

    @patch(
        "cuiman.cli.config.login_client_with_prompt",
        side_effect=ValueError("bad login"),
    )
    def test_login_with_configuration_error(self, _login_client_with_prompt: MagicMock):
        result = invoke_cli("login")

        self.assertEqual(1, result.exit_code, msg=self.get_result_msg(result))
        self.assertEqual("bad login\n", result.stderr)

    @patch(
        "cuiman.cli.config.login_client_with_prompt",
        side_effect=TimeoutError("OIDC login timed out"),
    )
    def test_login_with_oidc_timeout(self, _login_client_with_prompt: MagicMock):
        result = invoke_cli("login")

        self.assertEqual(1, result.exit_code, msg=self.get_result_msg(result))
        self.assertEqual("OIDC login timed out\n", result.stderr)

    @patch("cuiman.cli.config.logout_client")
    def test_logout(self, logout_client: MagicMock):
        result = invoke_cli("logout", "--config", "client-config.yaml")

        self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        logout_client.assert_called_once_with(
            "client-config.yaml", config_type=ClientConfig
        )

    @patch("cuiman.cli.config.logout_client", side_effect=ValueError("bad logout"))
    def test_logout_with_configuration_error(self, _logout_client: MagicMock):
        result = invoke_cli("logout")

        self.assertEqual(1, result.exit_code, msg=self.get_result_msg(result))
        self.assertEqual("bad logout\n", result.stderr)

    @patch("cuiman.cli.config.configure_client_with_prompt")
    def test_configure_with_configuration_error(self, mock_configure):
        mock_configure.side_effect = ValueError("bad config")

        result = invoke_cli("configure")

        self.assertEqual(1, result.exit_code, msg=self.get_result_msg(result))
        self.assertEqual("bad config\n", result.stderr)

    def test_get_processes(self):
        result = invoke_cli("list-processes")
        self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        self.assertEqual("links: []\nprocesses: []\n\n", result.output)

    def test_generate_client(self):
        runner = typer.testing.CliRunner()

        def get_mock_client(_config_path: str | None):
            return Client(api_url="https://abc.de", _transport=MockTransport())

        with use_temp_dir():
            result = runner.invoke(
                cli,
                ["generate-client", "acme"],
                obj={"get_client": get_mock_client},
            )
            self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
            self.assertTrue(Path("acme_sync.py").exists())
            self.assertTrue(Path("acme_async.py").exists())
            self.assertIn("Generated sync client:", result.output)
            self.assertIn("Generated async client:", result.output)

    def test_get_process(self):
        result = invoke_cli("get-process", "sleep_a_while")
        self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        self.assertEqual("id: ID-1\nversion: ''\n\n", result.output)

    def test_create_request(self):
        result = invoke_cli("create-request", "sleep_a_while")
        self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        self.assertEqual(
            "inputs: {}\nprocess_id: ID-1\n\n",
            result.output,
        )

    def test_validate_request(self):
        result = invoke_cli(
            "validate-request", "sleep_a_while", "-i", "duration=120", "-i", "fail=true"
        )
        self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        self.assertEqual(
            "inputs:\n  duration: 120\n  fail: true\nprocess_id: sleep_a_while\n\n",
            result.output,
        )

    def test_execute_process(self):
        result = invoke_cli(
            "execute-process", "sleep_a_while", "-i", "duration=120", "-i", "fail=true"
        )
        self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        self.assertEqual("jobID: ''\nstatus: accepted\n\n", result.output)

    def test_list_jobs(self):
        result = invoke_cli("list-jobs")
        self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        self.assertEqual("jobs: []\nlinks: []\n\n", result.output)

    def test_get_job(self):
        result = invoke_cli("get-job", "job_4")
        self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        self.assertEqual("jobID: ''\nstatus: accepted\n\n", result.output)

    def test_dismiss_job(self):
        result = invoke_cli("dismiss-job", "job_4")
        self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        self.assertEqual("jobID: ''\nstatus: accepted\n\n", result.output)

    def test_get_job_results(self):
        result = invoke_cli("get-job-results", "job_4")
        self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        self.assertEqual("null\n...\n\n", result.output)

    def test_deploy_process(self):
        with NamedTemporaryFile("rt", suffix=".cwl") as f:
            result = invoke_cli(
                "deploy-process", "-p", f.name, "--encoding", "application/cwl+yaml"
            )
            self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        self.assertEqual("id: ID-1\nversion: ''\n\n", result.output)

    def test_replace_process(self):
        with NamedTemporaryFile("rt", suffix=".cwl") as f:
            result = invoke_cli(
                "replace-process",
                "-p",
                f.name,
                "--encoding",
                "application/cwl+yaml",
                "ID-1",
            )
            self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        self.assertEqual("id: ID-1\nversion: ''\n\n", result.output)

    def test_undeploy_process(self):
        result = invoke_cli("undeploy-process", "ID-1")
        self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        self.assertEqual("", result.output)

    def test_get_formal_description(self):
        result = invoke_cli("get-formal-description", "ID-1")
        self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        self.assertEqual("executionUnit:\n  href: ''\n\n", result.output)

    @patch("cuiman.cli.cli._wait_until_interrupted")
    @patch("cuiman.app.serve")
    def test_show_app(self, mock_serve, mock_wait_until_interrupted):
        mock_serve.return_value = MagicMock(spec=rs.ServeResult)

        result = invoke_cli("show-app")

        self.assertEqual(0, result.exit_code, msg=self.get_result_msg(result))
        mock_serve.assert_called_once()
        mock_wait_until_interrupted.assert_called_once()
        self.assertEqual("browser", mock_serve.call_args.kwargs["display"])

    @patch("typer.echo")
    @patch("time.sleep", side_effect=KeyboardInterrupt)
    def test_wait_until_interrupted(self, mock_sleep, mock_echo):
        _wait_until_interrupted()

        mock_sleep.assert_called_once_with(1)
        mock_echo.assert_any_call("App is running. Press Ctrl+C to stop.")
        mock_echo.assert_any_call("Stopping app.")

    @classmethod
    def get_result_msg(cls, result: typer.testing.Result):
        if result.exit_code != 0:
            return (
                f"stdout was: [{result.stdout}]\n"
                f"stderr was: [{result.stderr}]\n"
                f"exception was: {result.exception}"
            )
        else:
            return None


class CliWithRealClientTest(TestCase):
    @patch("cuiman.cli.config.get_config")
    def test_get_processes_configuration_error(self, mock_get_config):
        mock_get_config.side_effect = ValueError("missing config")

        runner = typer.testing.CliRunner()
        result = runner.invoke(cli, ["list-processes"])

        self.assertEqual(1, result.exit_code)
        self.assertEqual("missing config\n", result.stderr)

    def test_get_processes(self):
        """Test code in app so that the non-mocked Client is used."""
        runner = typer.testing.CliRunner()
        result = runner.invoke(cli, ["list-processes"])
        # May succeed if dev server is running
        self.assertTrue(
            result.exit_code in (0, 1, 3), msg=f"exit code was {result.exit_code}"
        )
        if result.exit_code != 0:
            print(result.output)


class CustomizedCliTest(TestCase):
    def test_version(self):
        runner = typer.testing.CliRunner()
        customized_cli = new_cli("foobar", version="1.0.3")
        result = runner.invoke(customized_cli, ["--version"])
        self.assertEqual(0, result.exit_code)
        self.assertEqual(f"foobar 1.0.3 (cuiman {__version__})\n", result.output)

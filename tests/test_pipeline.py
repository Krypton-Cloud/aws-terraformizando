"""Pipeline completo com um Terraform falso: estrutura de saída, README, validação e CLI."""

import json
import stat
import sys
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from terraformizando.cli import app as cli
from terraformizando.generate.pipeline import run_generation
from terraformizando.generate.selection import build_selection
from terraformizando.inventory import store
from tests.tier1 import FIXTURES, discovery


@pytest.fixture
def fake_terraform(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    script = bindir / "terraform"
    script.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{FIXTURES / "fake_terraform.py"}" "$@"\n')
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    log = tmp_path / "tf.log"
    monkeypatch.setenv("PATH", f"{bindir}:/usr/bin:/bin")
    monkeypatch.setenv("FAKE_TF_LOG", str(log))
    return log


def _calls(log):
    return [json.loads(line) for line in log.read_text().splitlines()]


def test_run_generation_end_to_end(tmp_path, fake_terraform):
    result = discovery()
    selection = build_selection(result)
    run_dir = tmp_path / "run"
    report = run_generation(run_dir, selection, result, profile="exemplo")

    ctx = run_dir / "regions" / "us-east-1"
    for name in (
        "versions.tf",
        "providers.tf",
        "backend.tf",
        "imports.tf",
        "vpc.tf",
        "variables.tf",
        "us-east-1.tfvars",
    ):
        assert (ctx / name).exists(), name
    assert not (ctx / "generated.tf").exists()

    outcome = report.contexts[0]
    assert outcome.error is None
    assert "aws_default_security_group.prod" in outcome.missing  # o gerador falso não produziu este recurso
    assert "aws_default_security_group.prod" not in (ctx / "imports.tf").read_text()
    assert report.ok, report.validations[0].steps

    readme = (run_dir / "README.md").read_text()
    assert "```mermaid" in readme and "prod_public_a" in readme and "Cliente Exemplo" in readme
    assert (run_dir / "inventory" / "validation-report.md").exists()
    assert ".terraform/" in (run_dir / ".gitignore").read_text()

    calls = _calls(fake_terraform)
    assert {c["args"][0] for c in calls} <= {"version", "init", "plan", "validate", "show", "fmt"}
    assert all(c["profile"] == "exemplo" for c in calls if c["args"][0] in ("init", "plan"))


def test_cli_generate_non_interactive(tmp_path, fake_terraform, monkeypatch):
    run_dir = tmp_path / "run"
    (run_dir / "inventory").mkdir(parents=True)
    store.save_discovery(discovery(), run_dir)
    seen = {}

    def fake_connect(profile, expected):
        seen["args"] = (profile, expected)
        return SimpleNamespace(
            account_label="123456789012 (exemplo)",
            caller_arn="arn:aws:iam::123456789012:user/teste",
            profile=SimpleNamespace(name=profile, kind_label="SSO"),
        )

    monkeypatch.setattr(cli, "connect", fake_connect)
    res = CliRunner().invoke(
        cli.app, ["generate", str(run_dir), "--non-interactive", "--selection", "aws_vpc,aws_subnet", "--yes"]
    )
    assert res.exit_code == 0, res.output
    assert seen["args"] == ("exemplo", "123456789012")  # sempre a conta da descoberta
    assert (run_dir / "inventory" / "selection.json").exists()
    vpc_tf = (run_dir / "regions" / "us-east-1" / "vpc.tf").read_text()
    assert 'resource "aws_subnet" "prod_public_a"' in vpc_tf
    assert 'resource "aws_security_group"' not in vpc_tf


def test_cli_generate_requires_select_in_non_interactive(tmp_path):
    res = CliRunner().invoke(cli.app, ["generate", str(tmp_path), "--non-interactive"])
    assert res.exit_code == 2
    assert "--selection" in res.output and "--yes" in res.output


def test_cli_run_chains_discover_and_generate(tmp_path, fake_terraform, monkeypatch):
    run_dir = tmp_path / "run"
    (run_dir / "inventory").mkdir(parents=True)
    calls = []

    def fake_discover(*args):
        calls.append(("discover", args[0], args[1]))
        result = discovery()
        store.save_discovery(result, run_dir)
        return result, run_dir

    monkeypatch.setattr(cli, "_run_discover", fake_discover)
    monkeypatch.setattr(
        cli,
        "connect",
        lambda profile, expected: SimpleNamespace(
            account_label="123456789012",
            caller_arn="arn:aws:iam::123456789012:user/teste",
            profile=SimpleNamespace(name=profile, kind_label="SSO"),
        ),
    )
    args = ["run", "--non-interactive", "--profile", "exemplo", "--regions", "us-east-1"]
    args += ["--client-name", "C", "--operator-name", "O", "--output-dir", str(tmp_path)]
    args += ["--selection", "all", "--yes"]
    res = CliRunner().invoke(cli.app, args)
    assert res.exit_code == 0, res.output
    assert calls == [("discover", "exemplo", "us-east-1")]
    assert (run_dir / "README.md").exists()
    assert (run_dir / "regions" / "us-east-1" / "imports.tf").exists()


def test_cli_run_validates_all_params_before_aws(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "_run_discover", lambda *a: pytest.fail("não devia chamar a AWS"))
    res = CliRunner().invoke(cli.app, ["run", "--non-interactive", "--profile", "x", "--regions", "us-east-1"])
    assert res.exit_code == 2
    assert "--selection" in res.output and "--client-name" in res.output

from typer.testing import CliRunner

from infrascribe.cli import app as cli

runner = CliRunner()


def test_non_interactive_missing_params_exit_2_without_aws(monkeypatch):
    called = []
    monkeypatch.setattr(cli, "connect", lambda *a, **k: called.append(1))
    result = runner.invoke(cli.app, ["discover", "--non-interactive", "--profile", "x"])
    assert result.exit_code == 2
    for flag in ("--regions", "--client-name", "--operator-name", "--output-dir"):
        assert flag in result.output
    assert "Nenhuma chamada à AWS foi feita" in result.output
    assert not called


def test_env_vars_satisfy_required_params(monkeypatch):
    from infrascribe.clouds.aws.auth import AuthError

    def fake_connect(*_a, **_k):
        raise AuthError("perfil inválido")

    monkeypatch.setattr(cli, "connect", fake_connect)
    env = {
        "TFZ_PROFILE": "x",
        "TFZ_REGIONS": "us-east-1",
        "TFZ_CLIENT_NAME": "Cliente",
        "TFZ_OPERATOR_NAME": "Operador",
        "TFZ_OUTPUT_DIR": "/tmp/tfz-test",
    }
    result = runner.invoke(cli.app, ["discover", "--non-interactive"], env=env)
    assert result.exit_code == 3  # passou da validação e falhou na autenticação


def test_resolve_regions():
    import pytest
    import typer

    from infrascribe.cli.params import resolve_regions

    enabled = ["sa-east-1", "us-east-1", "us-west-2"]
    assert resolve_regions("all", enabled) == enabled
    assert resolve_regions("us-east-1, sa-east-1,us-east-1", enabled) == ["us-east-1", "sa-east-1"]
    with pytest.raises(typer.Exit):
        resolve_regions("eu-west-9", enabled)


def test_unsupported_cloud_fails_before_any_call(monkeypatch):
    called = []
    monkeypatch.setattr(cli, "connect", lambda *a, **k: called.append(1))
    for command in (["discover", "--non-interactive"], ["run", "--non-interactive"], ["connect"], ["catalog"]):
        result = runner.invoke(cli.app, [*command, "--cloud", "azure"])
        assert result.exit_code == 2, command
        assert "ainda não suportada" in result.output
    result = runner.invoke(cli.app, ["discover", "--non-interactive"], env={"TFZ_CLOUD": "gcp"})
    assert result.exit_code == 2 and "'gcp'" in result.output
    assert not called


def test_aws_is_the_default_cloud():
    explicit = runner.invoke(cli.app, ["catalog", "--markdown", "--cloud", "aws"])
    default = runner.invoke(cli.app, ["catalog", "--markdown"])
    assert explicit.exit_code == default.exit_code == 0
    assert explicit.output == default.output


def test_iscribe_env_vars_win_over_legacy_tfz(monkeypatch):
    from infrascribe import env

    monkeypatch.setenv("TFZ_REGIONS", "sa-east-1")
    assert env.get("REGIONS") == "sa-east-1"  # o nome antigo continua valendo
    monkeypatch.setenv("ISCRIBE_REGIONS", "us-east-1")
    assert env.get("REGIONS") == "us-east-1"


def test_missing_params_message_names_the_new_variables(monkeypatch):
    monkeypatch.setattr(cli, "connect", lambda *a, **k: None)
    result = runner.invoke(cli.app, ["discover", "--non-interactive"])
    assert result.exit_code == 2
    assert "ISCRIBE_PROFILE" in result.output and "TFZ_" not in result.output


def test_legacy_tfz_command_warns(monkeypatch, capsys):
    import pytest

    monkeypatch.setattr("sys.argv", ["tfz", "--version"])
    with pytest.raises(SystemExit):
        cli.main_legacy()
    captured = capsys.readouterr()
    assert "iscribe" in captured.err and "Infrascribe" in captured.out

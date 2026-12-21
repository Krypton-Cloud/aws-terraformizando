"""A fonte única de versões (versions.toml) e o que depende dela não podem divergir."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from infrascribe.cloud import get_rules
from infrascribe.generate import scaffold, versions

ROOT = Path(__file__).resolve().parents[1]


def _dockerfile_args() -> dict[str, str]:
    text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    return dict(re.findall(r"^ARG (\w+)=(\S+)$", text, flags=re.MULTILINE))


@pytest.mark.parametrize(
    ("arg", "expected"),
    [
        ("TERRAFORM_VERSION", versions.TERRAFORM_VERSION),
        ("AWS_PROVIDER_VERSION", versions.AWS_PROVIDER_VERSION),
        ("TFLINT_VERSION", versions.TFLINT_VERSION),
        ("TFLINT_RULESET_AWS_VERSION", versions.TFLINT_RULESET_AWS_VERSION),
        ("AWS_CLI_VERSION", versions.AWS_CLI_VERSION),
        ("AZURE_CLI_VERSION", versions.AZURE_CLI_VERSION),
        ("PYTHON_IMAGE", versions._DATA["image"]["python"]),
        ("UV_VERSION", versions._DATA["image"]["uv"]),
    ],
)
def test_dockerfile_matches_versions_toml(arg: str, expected: str) -> None:
    assert _dockerfile_args().get(arg) == expected, f"Dockerfile ARG {arg} diverge de versions.toml"


def test_generated_code_pins_exact_provider() -> None:
    assert f'version = "{versions.AWS_PROVIDER_VERSION}"' in scaffold.versions_tf(get_rules("aws"))
    assert f'required_version = ">= {versions.TERRAFORM_MIN_VERSION}"' in scaffold.versions_tf(get_rules("aws"))
    assert f'version = "{versions.TFLINT_RULESET_AWS_VERSION}"' in get_rules("aws").terraform.tflint_hcl


def test_minimum_not_above_reference() -> None:
    assert versions.as_tuple(versions.TERRAFORM_MIN_VERSION) <= versions.as_tuple(versions.TERRAFORM_VERSION)


def test_terraform_mismatch_message() -> None:
    assert versions.terraform_mismatch(versions.TERRAFORM_VERSION) is None
    assert versions.terraform_mismatch(None) is None
    assert "1.0.0" in versions.terraform_mismatch("1.0.0")


def test_runtime_describes_image(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(versions.ENV_IMAGE_VERSION, raising=False)
    assert not versions.runtime().in_image
    monkeypatch.setenv(versions.ENV_IMAGE_VERSION, "0.3.0")
    monkeypatch.setenv(versions.ENV_IMAGE_REVISION, "abcdef1234567890")
    assert versions.runtime().describe() == f"imagem `{versions.IMAGE_NAME}:0.3.0`, revisão `abcdef123456`"


def test_lock_file_copied_when_configured(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lock = tmp_path / "ref.lock.hcl"
    lock.write_text("# lock\n", encoding="utf-8")
    target = tmp_path / "ctx"
    target.mkdir()
    monkeypatch.setenv(versions.ENV_LOCK_FILE, str(lock))
    assert scaffold.install_lock_file(target)
    assert (target / scaffold.LOCK_FILE).read_text(encoding="utf-8") == "# lock\n"

    monkeypatch.setenv(versions.ENV_LOCK_FILE, str(tmp_path / "nao-existe"))
    assert not scaffold.install_lock_file(tmp_path)
    monkeypatch.delenv(versions.ENV_LOCK_FILE)
    assert not scaffold.install_lock_file(tmp_path)


def test_strict_mode_blocks_other_terraform(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from infrascribe.generate import pipeline

    monkeypatch.setattr(pipeline.Terraform, "version", lambda self: "1.0.0")
    monkeypatch.setenv(versions.ENV_STRICT, "1")
    with pytest.raises(pipeline.TerraformVersionMismatch):
        pipeline.run_generation(tmp_path, selection=None, result=None, profile=None)  # type: ignore[arg-type]


def test_dockerfile_has_one_runtime_per_cloud() -> None:
    """A-34: uma imagem por nuvem; ``runtime`` continua sendo o alvo padrão (hoje, a AWS)."""
    text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    stages = {name: base for base, name in re.findall(r"^FROM (\S+) AS (\S+)$", text, flags=re.MULTILINE)}
    for cloud in (*versions.PROVIDERS, "azure"):
        assert f"runtime-{cloud}" in stages, f"Dockerfile sem o alvo runtime-{cloud}"
    assert stages["runtime"] == "runtime-aws"

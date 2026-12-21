import os

import boto3
import pytest

from terraformizando.clouds.aws import BOTO_CONFIG
from terraformizando.clouds.aws.guard import install_read_only_guard


@pytest.fixture(autouse=True)
def isolated_aws(tmp_path, monkeypatch):
    """Nenhum teste lê o ~/.aws real nem usa credenciais reais."""
    config = tmp_path / "config"
    creds = tmp_path / "credentials"
    config.write_text("")
    creds.write_text("")
    monkeypatch.setenv("AWS_CONFIG_FILE", str(config))
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(creds))
    for var in (
        "AWS_PROFILE",
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_SESSION_TOKEN",
        "AWS_DEFAULT_PROFILE",
    ):
        monkeypatch.delenv(var, raising=False)
    # Nem variáveis do tfz vindas do ambiente (a imagem oficial define TFZ_OUTPUT_DIR, TFZ_STRICT_VERSIONS...).
    for var in [v for v in os.environ if v.startswith("TFZ_")]:
        monkeypatch.delenv(var)
    return config, creds


@pytest.fixture
def fake_session():
    session = boto3.Session(aws_access_key_id="AKIATEST", aws_secret_access_key="test", region_name="us-east-1")
    return install_read_only_guard(session)


@pytest.fixture
def client_factory(fake_session):
    def factory(service, region):
        return fake_session.client(service, region_name=region, config=BOTO_CONFIG)

    return factory

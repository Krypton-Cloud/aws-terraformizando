import pytest

from terraformizando.clouds.aws.auth import ProfileKind, UnsupportedProfileError, get_profile, list_profiles
from terraformizando.clouds.aws.auth.errors import ProfileNotFoundError

CONFIG = """
[profile cliente-sso]
sso_session = empresa
sso_account_id = 123456789012
sso_role_name = ReadOnly
region = sa-east-1

[sso-session empresa]
sso_start_url = https://empresa.awsapps.com/start
sso_region = us-east-1

[profile legado]
sso_start_url = https://empresa.awsapps.com/start
sso_region = us-east-1
sso_account_id = 123456789012
sso_role_name = ReadOnly

[profile cross]
role_arn = arn:aws:iam::999999999999:role/Admin
source_profile = cliente-sso

[profile processo]
credential_process = /usr/local/bin/get-creds
"""

CREDS = """
[estatico]
aws_access_key_id = AKIAEXAMPLE
aws_secret_access_key = secret
"""


@pytest.fixture
def profiles(isolated_aws):
    config, creds = isolated_aws
    config.write_text(CONFIG)
    creds.write_text(CREDS)


def test_classification(profiles):
    kinds = {p.name: p.kind for p in list_profiles()}
    assert kinds == {
        "cliente-sso": ProfileKind.SSO,
        "legado": ProfileKind.SSO,
        "cross": ProfileKind.ASSUME_ROLE,
        "processo": ProfileKind.PROCESS,
        "estatico": ProfileKind.STATIC,
    }


def test_profile_info_never_contains_secrets(profiles):
    dumped = " ".join(p.model_dump_json() for p in list_profiles())
    assert "AKIAEXAMPLE" not in dumped
    assert "secret" not in dumped


def test_assume_role_rejected(profiles):
    with pytest.raises(UnsupportedProfileError):
        get_profile("cross")


def test_missing_profile(profiles):
    with pytest.raises(ProfileNotFoundError):
        get_profile("nao-existe")


def test_region_read(profiles):
    assert get_profile("cliente-sso").region == "sa-east-1"


def test_doctor_flags_sections_without_profile_prefix(tmp_path):
    from terraformizando.doctor import ignored_config_sections

    cfg = tmp_path / "config"
    cfg.write_text("[default]\n[profile ok]\n[sso-session s]\n[cliente]\nregion=us-east-1\n[ outro ]\n")
    assert ignored_config_sections(cfg) == ["[cliente]", "[outro]"]


def test_invalid_static_key_hint():
    from botocore.exceptions import ClientError

    from terraformizando.clouds.aws.auth.connection import _auth_hint

    exc = ClientError({"Error": {"Code": "InvalidClientTokenId", "Message": "x"}}, "GetCallerIdentity")
    assert "aws configure --profile p" in _auth_hint(exc, "p")
    assert _auth_hint(ValueError("x"), "p") == ""

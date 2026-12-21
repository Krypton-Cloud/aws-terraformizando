"""Conexão validada com a conta do cliente."""

from __future__ import annotations

import logging

import boto3
from botocore.exceptions import (
    ClientError,
    NoCredentialsError,
    SSOError,
    SSOTokenLoadError,
    TokenRetrievalError,
    UnauthorizedSSOTokenError,
)
from pydantic import BaseModel, ConfigDict

from terraformizando.clouds.aws import BOTO_CONFIG
from terraformizando.clouds.aws.auth.errors import AccountMismatchError, AuthError, SsoLoginRequiredError
from terraformizando.clouds.aws.auth.profiles import ProfileInfo, ProfileKind, get_profile
from terraformizando.clouds.aws.guard import install_read_only_guard

log = logging.getLogger(__name__)

DEFAULT_REGION = "us-east-1"

_SSO_ERRORS = (SSOTokenLoadError, UnauthorizedSSOTokenError, TokenRetrievalError, SSOError)


class Connection(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    profile: ProfileInfo
    scope_id: str
    scope_alias: str | None
    identity: str
    partition: str
    session: boto3.Session

    @property
    def account_label(self) -> str:
        return f"{self.scope_id} ({self.scope_alias})" if self.scope_alias else self.scope_id

    def client(self, service: str, region: str):
        return self.session.client(service, region_name=region, config=BOTO_CONFIG)


def _is_sso_expired(exc: Exception) -> bool:
    if isinstance(exc, _SSO_ERRORS):
        return True
    if isinstance(exc, ClientError):
        code = exc.response.get("Error", {}).get("Code", "")
        return code in {"ExpiredToken", "ExpiredTokenException", "UnauthorizedException"}
    return False


_INVALID_KEY_CODES = {"InvalidClientTokenId", "SignatureDoesNotMatch", "ExpiredToken", "AuthFailure"}


def _auth_hint(exc: Exception, profile_name: str) -> str:
    if isinstance(exc, ClientError) and exc.response.get("Error", {}).get("Code", "") in _INVALID_KEY_CODES:
        return (
            f"\nDica: a chave de acesso do perfil '{profile_name}' é inválida, foi revogada ou expirou. "
            f"Atualize-a com `aws configure --profile {profile_name}` ou use um perfil SSO."
        )
    return ""


def connect(profile_name: str, expected_account_id: str | None = None) -> Connection:
    """Valida o perfil, a sessão SSO e a identidade. Só faz chamadas de leitura."""
    profile = get_profile(profile_name)
    session = install_read_only_guard(boto3.Session(profile_name=profile.name))
    region = profile.region or DEFAULT_REGION

    try:
        identity = session.client("sts", region_name=region, config=BOTO_CONFIG).get_caller_identity()
    except NoCredentialsError as exc:
        if profile.kind is ProfileKind.SSO:
            raise SsoLoginRequiredError(profile.name) from exc
        raise AuthError(f"Nenhuma credencial encontrada para o perfil '{profile.name}'.") from exc
    except Exception as exc:  # noqa: BLE001 - classificamos abaixo
        if profile.kind is ProfileKind.SSO and _is_sso_expired(exc):
            raise SsoLoginRequiredError(profile.name) from exc
        raise AuthError(f"Falha ao validar o perfil '{profile.name}': {exc}{_auth_hint(exc, profile.name)}") from exc

    scope_id = identity["Account"]
    if expected_account_id and scope_id != expected_account_id:
        raise AccountMismatchError(
            f"O perfil '{profile.name}' aponta para a conta {scope_id}, "
            f"mas --expected-account-id é {expected_account_id}."
        )

    alias = None
    try:
        aliases = session.client("iam", config=BOTO_CONFIG).list_account_aliases().get("AccountAliases", [])
        alias = aliases[0] if aliases else None
    except ClientError as exc:
        log.warning("Sem permissão para ler o alias da conta: %s", exc)

    return Connection(
        profile=profile,
        scope_id=scope_id,
        scope_alias=alias,
        identity=identity["Arn"],
        partition=identity["Arn"].split(":")[1],
        session=session,
    )


def list_enabled_regions(conn: Connection) -> list[str]:
    """Regiões habilitadas na conta (inclui opt-in já aceitas)."""
    region = conn.profile.region or DEFAULT_REGION
    try:
        resp = conn.client("ec2", region).describe_regions(AllRegions=False)
        return sorted(r["RegionName"] for r in resp["Regions"])
    except ClientError as exc:
        log.warning("Sem permissão para ec2:DescribeRegions (%s); usando a lista do botocore.", exc)
        return sorted(conn.session.get_available_regions("ec2", partition_name=conn.partition))

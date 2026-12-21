"""Leitura dos perfis de ``~/.aws/config`` (e ``~/.aws/credentials``) sem expor credenciais."""

from __future__ import annotations

from enum import StrEnum

import botocore.session
from pydantic import BaseModel

from terraformizando.clouds.aws.auth.errors import ProfileNotFoundError, UnsupportedProfileError


class ProfileKind(StrEnum):
    SSO = "sso"
    STATIC = "static"
    PROCESS = "credential_process"
    ASSUME_ROLE = "assume_role"
    OTHER = "other"


class ProfileInfo(BaseModel):
    name: str
    kind: ProfileKind
    region: str | None = None
    sso_session: str | None = None

    @property
    def supported(self) -> bool:
        return self.kind is not ProfileKind.ASSUME_ROLE

    @property
    def kind_label(self) -> str:
        return {
            ProfileKind.SSO: "SSO (IAM Identity Center)",
            ProfileKind.STATIC: "Credencial estática",
            ProfileKind.PROCESS: "credential_process",
            ProfileKind.ASSUME_ROLE: "Assume role (não suportado)",
            ProfileKind.OTHER: "Outro",
        }[self.kind]


def _classify(config: dict) -> ProfileKind:
    if "role_arn" in config:
        return ProfileKind.ASSUME_ROLE
    if "sso_session" in config or "sso_start_url" in config or "sso_account_id" in config:
        return ProfileKind.SSO
    if "aws_access_key_id" in config:
        return ProfileKind.STATIC
    if "credential_process" in config:
        return ProfileKind.PROCESS
    return ProfileKind.OTHER


def list_profiles() -> list[ProfileInfo]:
    """Lista os perfis configurados. Nunca retorna valores de credenciais."""
    profiles = botocore.session.Session().full_config.get("profiles", {})
    result = [
        ProfileInfo(
            name=name,
            kind=_classify(cfg),
            region=cfg.get("region"),
            sso_session=cfg.get("sso_session"),
        )
        for name, cfg in profiles.items()
    ]
    return sorted(result, key=lambda p: p.name)


def get_profile(name: str) -> ProfileInfo:
    for profile in list_profiles():
        if profile.name == name:
            if not profile.supported:
                raise UnsupportedProfileError(
                    f"O perfil '{name}' usa assume role (role_arn). Assume role não é suportado; "
                    "use um perfil SSO ou com credencial direta da conta."
                )
            return profile
    raise ProfileNotFoundError(f"Perfil '{name}' não encontrado em ~/.aws/config ou ~/.aws/credentials.")

"""Versões de referência do código gerado, lidas de ``infrascribe/versions.toml`` (fonte única)."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from importlib.resources import files

from infrascribe import env

_DATA = tomllib.loads(files("infrascribe").joinpath("versions.toml").read_text(encoding="utf-8"))


@dataclass(frozen=True)
class ProviderVersions:
    """Versões travadas de uma nuvem: provider Terraform, plugin do tflint e CLI da imagem."""

    cloud: str
    source: str
    version: str
    tflint_ruleset: str
    cli: str

    @property
    def constraint(self) -> str:
        """Restrição escrita no código gerado: a versão exata validada (ver versions.toml)."""
        return self.version


PROVIDERS: dict[str, ProviderVersions] = {
    cloud: ProviderVersions(
        cloud=cloud,
        source=data["source"],
        version=data["version"],
        tflint_ruleset=data["tflint_ruleset"],
        cli=data["cli"],
    )
    for cloud, data in _DATA["provider"].items()
}


def provider(cloud: str) -> ProviderVersions:
    return PROVIDERS[cloud]


TERRAFORM_VERSION: str = _DATA["terraform"]["version"]
TERRAFORM_MIN_VERSION: str = _DATA["terraform"]["minimum"]
TFLINT_VERSION: str = _DATA["tflint"]["version"]
IMAGE_NAME: str = _DATA["image"]["name"]
LOCK_PLATFORMS: list[str] = list(_DATA["lock"]["platforms"])

# Atalhos da AWS, usados pelo `iscribe doctor` e pelo teste do Dockerfile.
AWS_PROVIDER_SOURCE: str = PROVIDERS["aws"].source
AWS_PROVIDER_VERSION: str = PROVIDERS["aws"].version
AWS_PROVIDER_CONSTRAINT: str = PROVIDERS["aws"].constraint
TFLINT_RULESET_AWS_VERSION: str = PROVIDERS["aws"].tflint_ruleset
AWS_CLI_VERSION: str = PROVIDERS["aws"].cli
#: Azure CLI da imagem runtime-azure (login dentro do container; nada do host).
AZURE_CLI_VERSION: str = _DATA["azure"]["cli"]

#: Variáveis definidas pela imagem oficial (Dockerfile).
ENV_STRICT = env.name("STRICT_VERSIONS")
ENV_LOCK_FILE = env.name("TERRAFORM_LOCK_FILE")
ENV_IMAGE_VERSION = env.name("IMAGE_VERSION")
ENV_IMAGE_REVISION = env.name("IMAGE_REVISION")


def as_tuple(version: str | None) -> tuple[int, ...] | None:
    if not version:
        return None
    try:
        return tuple(int(p) for p in version.lstrip("v").split("-")[0].split("."))
    except ValueError:
        return None


def strict_versions() -> bool:
    return (env.get("STRICT_VERSIONS") or "").lower() in {"1", "true", "yes"}


@dataclass(frozen=True)
class Runtime:
    """Onde a geração rodou, registrado no README gerado para reprodutibilidade."""

    image_version: str | None
    image_revision: str | None

    @property
    def in_image(self) -> bool:
        return bool(self.image_version)

    def describe(self) -> str:
        if not self.in_image:
            return "ambiente local (fora da imagem oficial)"
        rev = f", revisão `{self.image_revision[:12]}`" if self.image_revision else ""
        return f"imagem `{IMAGE_NAME}:{self.image_version}`{rev}"


def runtime() -> Runtime:
    return Runtime(env.get("IMAGE_VERSION") or None, env.get("IMAGE_REVISION") or None)


def terraform_mismatch(actual: str | None) -> str | None:
    """Mensagem quando o Terraform em uso não é o de referência; ``None`` se for o mesmo."""
    if actual is None:
        return None
    if as_tuple(actual) != as_tuple(TERRAFORM_VERSION):
        return (
            f"Terraform {actual} em uso; a versão de referência é {TERRAFORM_VERSION}. "
            "O código gerado pode variar. Use a imagem oficial para resultados reproduzíveis."
        )
    return None

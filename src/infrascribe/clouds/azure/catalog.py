"""Catálogo do Azure (``catalog.yaml``): tipo do ARM → recurso azurerm, tier e escopo."""

from __future__ import annotations

from functools import cache
from importlib import resources

import yaml
from pydantic import BaseModel, field_validator

SCOPES = ("regional", "global")


class AzureCatalogEntry(BaseModel):
    type: str
    name: str
    terraform_type: str | None
    tier: int
    scope: str = "regional"
    managed: bool = False
    note: str | None = None

    @field_validator("type")
    @classmethod
    def _lower(cls, value: str) -> str:
        return value.lower()

    @field_validator("scope")
    @classmethod
    def _scope(cls, value: str) -> str:
        if value not in SCOPES:
            raise ValueError(f"escopo inválido: {value}")
        return value

    @property
    def service(self) -> str:
        """Namespace do provider sem o prefixo ``microsoft.`` (``microsoft.network/...`` → ``network``)."""
        return service_of(self.type)


def service_of(arm_type: str) -> str:
    return arm_type.split("/", 1)[0].lower().removeprefix("microsoft.")


@cache
def load_catalog() -> dict[str, AzureCatalogEntry]:
    text = resources.files("infrascribe.clouds.azure").joinpath("catalog.yaml").read_text(encoding="utf-8")
    entries = [AzureCatalogEntry.model_validate(row) for row in yaml.safe_load(text)["resources"]]
    catalog = {e.type: e for e in entries}
    if len(catalog) != len(entries):
        raise ValueError("tipo duplicado no catálogo do Azure")
    return catalog

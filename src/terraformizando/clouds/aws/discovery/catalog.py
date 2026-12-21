"""Catálogo de tipos de recurso (arquivos YAML em ``terraformizando/catalog``).

Cada entrada diz como listar um tipo de recurso, como extrair identificador/nome/ARN e qual
tipo Terraform corresponde. Expressões são JMESPath avaliadas sobre cada item retornado; em
listagens dependentes, o item recebe a chave ``_parent`` com o item pai, e itens que são texto
simples (ex.: URLs de filas) viram ``{"_value": "..."}``.
"""

from __future__ import annotations

from functools import cached_property
from importlib import resources
from typing import Literal

import jmespath
import yaml
from jmespath.parser import ParsedResult
from pydantic import BaseModel, ConfigDict, Field, model_validator


class ParentRef(BaseModel):
    type: str
    params: dict[str, str]


class CatalogEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service: str
    type: str
    operation: str
    items: str
    id: str
    params: dict = Field(default_factory=dict)
    name: str | None = None
    arn: str | None = None
    arn_template: str | None = None
    tags: str | None = None
    terraform_type: str | None = None
    aws_managed_when: str | None = None
    aws_managed_terraform_type: str | None = None
    region_from: str | None = None
    scope: Literal["global", "regional"] | None = None
    parent: ParentRef | None = None
    tier: int | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def _check(self) -> CatalogEntry:
        for expr in self.expressions():
            jmespath.compile(expr)
        return self

    @property
    def qualified_type(self) -> str:
        return f"{self.service}.{self.type}"

    def expressions(self) -> list[str]:
        exprs = [self.items, self.id]
        exprs += [e for e in (self.name, self.arn, self.tags, self.aws_managed_when, self.region_from) if e]
        if self.parent:
            exprs += list(self.parent.params.values())
        return exprs

    @cached_property
    def compiled(self) -> dict[str, ParsedResult]:
        fields = {
            "items": self.items,
            "id": self.id,
            "name": self.name,
            "arn": self.arn,
            "tags": self.tags,
            "aws_managed_when": self.aws_managed_when,
            "region_from": self.region_from,
        }
        return {k: jmespath.compile(v) for k, v in fields.items() if v}

    @cached_property
    def compiled_parent_params(self) -> dict[str, ParsedResult]:
        if not self.parent:
            return {}
        return {k: jmespath.compile(v) for k, v in self.parent.params.items()}


class Catalog:
    def __init__(self, entries: list[CatalogEntry]):
        self.entries = entries
        self._by_type = {e.qualified_type: e for e in entries}
        if len(self._by_type) != len(entries):
            raise ValueError("Tipos duplicados no catálogo")
        for entry in entries:
            if entry.parent and f"{entry.service}.{entry.parent.type}" not in self._by_type:
                raise ValueError(f"{entry.qualified_type}: pai '{entry.parent.type}' não existe no serviço")

    def for_service(self, service: str) -> list[CatalogEntry]:
        return [e for e in self.entries if e.service == service]

    def operations(self, service: str) -> set[str]:
        return {e.operation for e in self.entries if e.service == service}

    def get(self, qualified_type: str) -> CatalogEntry | None:
        return self._by_type.get(qualified_type)

    @property
    def services(self) -> set[str]:
        return {e.service for e in self.entries}


def load_catalog() -> Catalog:
    entries: list[CatalogEntry] = []
    package = resources.files("terraformizando.clouds.aws.catalog")
    for path in sorted(package.iterdir(), key=lambda p: p.name):
        if not path.name.endswith(".yaml"):
            continue
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        service = doc["service"]
        for raw in doc.get("resources", []):
            entries.append(CatalogEntry(service=service, **raw))
    return Catalog(entries)

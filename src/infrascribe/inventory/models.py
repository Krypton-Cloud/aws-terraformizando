"""Modelo de dados do inventário (gravado em ``inventory/discovery.json``)."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

GLOBAL_CONTEXT = "global"

#: Nuvem padrão (e a de todo arquivo gerado antes do suporte a outras nuvens).
DEFAULT_CLOUD = "aws"


class ItemStatus(StrEnum):
    CONVERTIBLE = "convertible"
    REFERENCE_ONLY = "reference_only"
    NOT_CONVERTIBLE = "not_convertible"
    UNCLASSIFIED = "unclassified"
    OUT_OF_SCOPE = "out_of_scope"


class CallOutcome(StrEnum):
    OK = "ok"
    EMPTY = "empty"
    NO_PERMISSION = "no_permission"
    NOT_AVAILABLE = "not_available"
    NEEDS_PARAMS = "needs_params"
    SKIPPED = "skipped"
    ERROR = "error"


class ItemSource(StrEnum):
    CATALOG = "catalog"
    GENERIC = "generic"
    TAGGING_API = "tagging-api"


class InventoryItem(BaseModel):
    # Rede de segurança: blobs que escaparem do sanitize são gravados em base64, nunca derrubam a gravação.
    model_config = ConfigDict(ser_json_bytes="base64")

    key: str
    service: str
    operation: str
    context: str  # "global" ou nome da região
    source: ItemSource
    resource_type: str | None = None  # tipo do catálogo, ex.: "vpc"
    terraform_type: str | None = None
    tier: int | None = None
    id: str | None = None
    name: str | None = None
    arn: str | None = None
    tags: dict[str, str] = Field(default_factory=dict)
    aws_managed: bool = False
    parent_key: str | None = None
    status: ItemStatus = ItemStatus.UNCLASSIFIED
    reason: str | None = None
    raw: Any = None


class CallRecord(BaseModel):
    service: str
    operation: str
    context: str
    region: str
    outcome: CallOutcome
    calls: int = 1
    items: int = 0
    error_code: str | None = None
    message: str | None = None
    seconds: float = 0.0


class SkippedService(BaseModel):
    service: str
    reason: str


class SkippedOperation(BaseModel):
    service: str
    operation: str
    reason: str


class DiscoveryMeta(BaseModel):
    """Metadados da execução. ``scope`` é a conta AWS, a subscription Azure ou o projeto GCP.

    Os nomes antigos (``account_id``, ``account_alias``, ``caller_arn``) continuam aceitos na leitura,
    para abrir ``discovery.json`` gerados antes do suporte a outras nuvens.
    """

    model_config = ConfigDict(populate_by_name=True)

    tool_version: str
    started_at: datetime
    finished_at: datetime | None = None
    cloud: str = DEFAULT_CLOUD
    scope_id: str = Field(validation_alias=AliasChoices("scope_id", "account_id"))
    scope_alias: str | None = Field(default=None, validation_alias=AliasChoices("scope_alias", "account_alias"))
    identity: str = Field(validation_alias=AliasChoices("identity", "caller_arn"))
    # Específicos da AWS (vazios nas outras nuvens).
    partition: str | None = None
    profile: str | None = None
    profile_kind: str | None = None
    client_name: str
    operator_name: str
    regions: list[str]
    implemented_tiers: list[int] = Field(default_factory=list)


class DiscoveryResult(BaseModel):
    meta: DiscoveryMeta
    items: list[InventoryItem] = Field(default_factory=list)
    calls: list[CallRecord] = Field(default_factory=list)
    skipped_services: list[SkippedService] = Field(default_factory=list)
    skipped_operations: list[SkippedOperation] = Field(default_factory=list)
    operations_needing_params: int = 0
    duplicates_removed: int = 0

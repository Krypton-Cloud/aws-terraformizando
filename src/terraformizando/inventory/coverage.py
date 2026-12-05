"""Classificação de cobertura (RF-04) e agregações para o relatório."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field

from terraformizando.inventory.models import (
    CallOutcome,
    DiscoveryResult,
    InventoryItem,
    ItemSource,
    ItemStatus,
)

#: Tiers cujos conversores já existem. Fase 1: nenhum (a conversão começa na Fase 2).
IMPLEMENTED_TIERS: frozenset[int] = frozenset()

STATUS_LABELS = {
    ItemStatus.CONVERTIBLE: "✅ Convertível",
    ItemStatus.REFERENCE_ONLY: "⚠️  Somente referência",
    ItemStatus.NOT_CONVERTIBLE: "❌ Não convertível",
    ItemStatus.UNCLASSIFIED: "❓ Não classificado",
    ItemStatus.OUT_OF_SCOPE: "⏭️  Fora das regiões selecionadas",
}
NO_PERMISSION_LABEL = "🔒 Sem permissão"
STATUS_ORDER = [
    ItemStatus.CONVERTIBLE,
    ItemStatus.REFERENCE_ONLY,
    ItemStatus.NOT_CONVERTIBLE,
    ItemStatus.UNCLASSIFIED,
    ItemStatus.OUT_OF_SCOPE,
]


def classify(item: InventoryItem, implemented_tiers: frozenset[int] = IMPLEMENTED_TIERS) -> InventoryItem:
    """Define ``status`` e ``reason`` do item."""
    if item.status is ItemStatus.OUT_OF_SCOPE:
        return item
    if item.source is not ItemSource.CATALOG:
        item.status = ItemStatus.UNCLASSIFIED
        item.reason = (
            "Encontrado pela Tagging API e não pela varredura"
            if item.source is ItemSource.TAGGING_API
            else f"Retorno de {item.service}:{item.operation} ainda não mapeado no catálogo"
        )
        return item
    if item.aws_managed and item.terraform_type is None:
        item.status, item.reason = ItemStatus.REFERENCE_ONLY, "Gerenciado pela AWS; sem recurso no provider"
    elif item.terraform_type is None:
        item.status, item.reason = ItemStatus.NOT_CONVERTIBLE, "Sem recurso equivalente no provider AWS"
    elif item.aws_managed and not _has_managed_variant(item):
        item.status, item.reason = ItemStatus.REFERENCE_ONLY, "Gerenciado pela AWS; será gerado como data source"
    elif item.tier is not None and item.tier in implemented_tiers:
        item.status, item.reason = ItemStatus.CONVERTIBLE, None
    else:
        item.status, item.reason = ItemStatus.NOT_CONVERTIBLE, f"Conversor previsto no Tier {item.tier}"
    return item


def _has_managed_variant(item: InventoryItem) -> bool:
    """Recursos padrão da AWS que o provider sabe gerenciar (aws_default_*, service-linked role)."""
    tf = item.terraform_type or ""
    return tf.startswith("aws_default_") or tf == "aws_iam_service_linked_role"


def classify_all(result: DiscoveryResult, implemented_tiers: frozenset[int] = IMPLEMENTED_TIERS) -> None:
    for item in result.items:
        classify(item, implemented_tiers)
    result.meta.implemented_tiers = sorted(implemented_tiers)


@dataclass
class TypeRow:
    context: str
    service: str
    resource_type: str
    terraform_type: str | None
    status: ItemStatus
    reason: str | None
    count: int = 0
    aws_managed: int = 0


@dataclass
class Coverage:
    totals: Counter = field(default_factory=Counter)
    by_type: list[TypeRow] = field(default_factory=list)
    unclassified: list[tuple[str, str, str, int]] = field(default_factory=list)  # ctx, svc, origem, qtd
    no_permission: list[tuple[str, str, str, str, int]] = field(default_factory=list)
    errors: list[tuple[str, str, str, str, int]] = field(default_factory=list)
    by_context: Counter = field(default_factory=Counter)
    no_permission_calls: int = 0


def summarize(result: DiscoveryResult) -> Coverage:
    cov = Coverage()
    rows: dict[tuple, TypeRow] = {}
    unclassified: Counter = Counter()
    for item in result.items:
        cov.totals[item.status] += 1
        cov.by_context[item.context] += 1
        if item.status is ItemStatus.UNCLASSIFIED:
            origin = "Tagging API" if item.source is ItemSource.TAGGING_API else item.operation
            unclassified[(item.context, item.service, origin)] += 1
            continue
        key = (item.context, item.service, item.resource_type, item.terraform_type, item.status, item.reason)
        row = rows.get(key)
        if row is None:
            row = rows[key] = TypeRow(
                context=item.context,
                service=item.service,
                resource_type=item.resource_type or "-",
                terraform_type=item.terraform_type,
                status=item.status,
                reason=item.reason,
            )
        row.count += 1
        row.aws_managed += int(item.aws_managed)

    order = {status: i for i, status in enumerate(STATUS_ORDER)}
    cov.by_type = sorted(
        rows.values(), key=lambda r: (_ctx_order(r.context), order[r.status], r.service, r.resource_type)
    )
    cov.unclassified = sorted(
        ((c, s, o, n) for (c, s, o), n in unclassified.items()), key=lambda r: (_ctx_order(r[0]), r[1], r[2])
    )

    grouped: dict[CallOutcome, list] = defaultdict(list)
    for call in result.calls:
        if call.outcome in (CallOutcome.NO_PERMISSION, CallOutcome.ERROR):
            grouped[call.outcome].append(
                (call.context, call.service, call.operation, call.error_code or "-", call.calls)
            )
    cov.no_permission = sorted(grouped[CallOutcome.NO_PERMISSION], key=lambda r: (_ctx_order(r[0]), r[1], r[2]))
    cov.errors = sorted(grouped[CallOutcome.ERROR], key=lambda r: (_ctx_order(r[0]), r[1], r[2]))
    cov.no_permission_calls = sum(r[4] for r in cov.no_permission)
    return cov


def _ctx_order(context: str) -> tuple[int, str]:
    return (0, "") if context == "global" else (1, context)

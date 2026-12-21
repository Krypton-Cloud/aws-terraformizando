"""Seleção do que será convertido (``inventory/selection.json``).

- Só entram itens ✅ convertíveis (tier com conversor implementado).
- Dependências entram automaticamente (D-05): qualquer ID de outro item convertível do mesmo
  contexto citado na resposta da API (subnet → VPC, NAT → subnet e EIP, regra de SG → outro SG).
- Recursos de ligação que a API não lista como itens próprios são derivados: associações de
  route table e a associação de DHCP options da VPC.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from terraformizando.cloud import get_rules
from terraformizando.generate.naming import NameRegistry, name_hint
from terraformizando.inventory.models import DEFAULT_CLOUD, DiscoveryResult, InventoryItem, ItemStatus

SELECTION_FILE = "selection.json"


class Origin(StrEnum):
    SELECTED = "selected"
    DEPENDENCY = "dependency"
    DERIVED = "derived"


class SelectionEntry(BaseModel):
    key: str
    context: str
    service: str
    terraform_type: str
    name: str
    import_id: str
    resource_type: str | None = None
    tier: int | None = None
    source_id: str | None = None  # ID na nuvem, usado para trocar literais por referências
    # Rede do item (VPC na AWS). Aceita ``vpc_id`` de seleções gravadas antes do suporte a outras nuvens.
    network_id: str | None = Field(default=None, validation_alias=AliasChoices("network_id", "vpc_id"))
    origin: Origin = Origin.SELECTED
    depends_on: list[str] = Field(default_factory=list)

    @property
    def address(self) -> str:
        return f"{self.terraform_type}.{self.name}"


class Selection(BaseModel):
    """Seleção confirmada. Aceita os nomes antigos (``account_id``, ``account_alias``) na leitura."""

    model_config = ConfigDict(populate_by_name=True)

    created_at: datetime
    cloud: str = DEFAULT_CLOUD
    scope_id: str = Field(validation_alias=AliasChoices("scope_id", "account_id"))
    scope_alias: str | None = Field(default=None, validation_alias=AliasChoices("scope_alias", "account_alias"))
    partition: str | None = "aws"
    client_name: str
    operator_name: str
    profile: str | None = None
    regions: list[str]
    entries: list[SelectionEntry] = Field(default_factory=list)

    def contexts(self) -> list[str]:
        seen: list[str] = []
        for entry in sorted(self.entries, key=lambda e: (e.context != "global", e.context)):
            if entry.context not in seen:
                seen.append(entry.context)
        return seen

    def for_context(self, context: str) -> list[SelectionEntry]:
        return [e for e in self.entries if e.context == context]


ItemFilter = Callable[[InventoryItem], bool]


def convertible(result: DiscoveryResult) -> list[InventoryItem]:
    return [i for i in result.items if i.status is ItemStatus.CONVERTIBLE and i.terraform_type and i.id]


def make_filter(
    contexts: Iterable[str] | None = None,
    terraform_types: Iterable[str] | None = None,
    vpc_ids: Iterable[str] | None = None,
    cloud: str = DEFAULT_CLOUD,
) -> ItemFilter:
    ctx = set(contexts or [])
    types = set(terraform_types or [])
    vpcs = set(vpc_ids or [])
    network_field = get_rules(cloud).network_field

    def accept(item: InventoryItem) -> bool:
        if ctx and item.context not in ctx:
            return False
        if types and item.terraform_type not in types:
            return False
        if vpcs:
            raw = item.raw if isinstance(item.raw, dict) else {}
            if item.id not in vpcs and raw.get(network_field) not in vpcs:
                return False
        return True

    return accept


def _strings(value) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def build_selection(result: DiscoveryResult, accept: ItemFilter | None = None) -> Selection:
    """Monta a seleção a partir do inventário e do filtro do operador."""
    rules = get_rules(result.meta.cloud)
    pool = convertible(result)
    by_id: dict[tuple[str, str], InventoryItem] = {(i.context, i.id): i for i in pool}

    chosen: dict[str, Origin] = {}
    queue: deque[InventoryItem] = deque()
    for item in pool:
        if accept is None or accept(item):
            chosen[item.key] = Origin.SELECTED
            queue.append(item)

    deps: dict[str, set[str]] = {}
    while queue:
        item = queue.popleft()
        found: set[str] = set()
        for text in _strings(item.raw):
            other = by_id.get((item.context, text))
            if other is None or other.key == item.key:
                continue
            found.add(other.key)
            if other.key not in chosen:
                chosen[other.key] = Origin.DEPENDENCY
                queue.append(other)
        deps[item.key] = found

    items = sorted((i for i in pool if i.key in chosen), key=_order_key(rules.order))
    registry = NameRegistry()
    network_names: dict[str, str] = {}
    entries: list[SelectionEntry] = []
    # Redes primeiro, para que os recursos padrão herdem o nome da rede.
    for item in items:
        if item.terraform_type in rules.network_types:
            name = registry.claim(item.context, item.terraform_type, name_hint(item, None, rules.name_hint))
            network_names[item.id] = name
    named: dict[str, str] = {}
    for item in items:
        if item.terraform_type in rules.network_types:
            named[item.key] = network_names[item.id]
        else:
            hint = name_hint(item, network_names, rules.name_hint)
            named[item.key] = registry.claim(item.context, item.terraform_type, hint)
        entries.append(
            SelectionEntry(
                key=item.key,
                context=item.context,
                service=item.service,
                terraform_type=item.terraform_type,
                name=named[item.key],
                import_id=rules.import_id(item),
                resource_type=item.resource_type,
                tier=item.tier,
                source_id=item.id,
                network_id=rules.network_of(item),
                origin=chosen[item.key],
                depends_on=sorted(deps.get(item.key, set())),
            )
        )

    entries += rules.derived(items, named, registry)
    meta = result.meta
    return Selection(
        created_at=datetime.now(UTC),
        scope_id=meta.scope_id,
        scope_alias=meta.scope_alias,
        cloud=meta.cloud,
        partition=meta.partition,
        client_name=meta.client_name,
        operator_name=meta.operator_name,
        profile=meta.profile,
        regions=meta.regions,
        entries=entries,
    )


def _order_key(order: tuple[str, ...]) -> Callable[[InventoryItem], tuple]:
    def key(item: InventoryItem) -> tuple:
        tf = item.terraform_type or ""
        rank = order.index(tf) if tf in order else len(order)
        return (item.context != "global", item.context, rank, tf, item.id or "")

    return key


def save_selection(selection: Selection, inventory_dir: Path) -> Path:
    path = inventory_dir / SELECTION_FILE
    path.write_text(selection.model_dump_json(indent=2), encoding="utf-8")
    return path


def load_selection(path: Path) -> Selection:
    if path.is_dir():
        candidate = path / "inventory" / SELECTION_FILE
        path = candidate if candidate.exists() else path / SELECTION_FILE
    return Selection.model_validate_json(path.read_text(encoding="utf-8"))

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

from terraformizando.generate.naming import NameRegistry, name_hint, short_id
from terraformizando.inventory.models import DEFAULT_CLOUD, DiscoveryResult, InventoryItem, ItemStatus

SELECTION_FILE = "selection.json"

#: Recursos Terraform criados a partir de outros itens (não vêm de uma listagem própria), por tier.
#: Usado na matriz de cobertura (docs/10-cobertura.md).
DERIVED_TYPES: dict[int, list[tuple[str, str]]] = {
    1: [
        ("aws_route_table_association", "Uma por associação explícita de subnet/gateway da route table."),
        ("aws_vpc_dhcp_options_association", "Uma por VPC com DHCP options do cliente."),
    ],
}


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
    source_id: str | None = None  # ID na AWS, usado para trocar literais por referências
    vpc_id: str | None = None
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
) -> ItemFilter:
    ctx = set(contexts or [])
    types = set(terraform_types or [])
    vpcs = set(vpc_ids or [])

    def accept(item: InventoryItem) -> bool:
        if ctx and item.context not in ctx:
            return False
        if types and item.terraform_type not in types:
            return False
        if vpcs:
            raw = item.raw if isinstance(item.raw, dict) else {}
            if item.id not in vpcs and raw.get("VpcId") not in vpcs:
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


def _vpc_of(item: InventoryItem) -> str | None:
    raw = item.raw if isinstance(item.raw, dict) else {}
    if item.terraform_type in ("aws_vpc", "aws_default_vpc"):
        return item.id
    vpc = raw.get("VpcId")
    if vpc:
        return vpc
    attachments = raw.get("Attachments") or []
    if attachments and isinstance(attachments[0], dict):
        return attachments[0].get("VpcId")
    resource = str(raw.get("ResourceId") or "")  # flow log de VPC
    if resource.startswith("vpc-"):
        return resource
    return None


def build_selection(result: DiscoveryResult, accept: ItemFilter | None = None) -> Selection:
    """Monta a seleção a partir do inventário e do filtro do operador."""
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

    items = sorted((i for i in pool if i.key in chosen), key=_order)
    registry = NameRegistry()
    vpc_names: dict[str, str] = {}
    entries: list[SelectionEntry] = []
    # VPCs primeiro, para que os recursos padrão herdem o nome da VPC.
    for item in items:
        if item.terraform_type in ("aws_vpc", "aws_default_vpc"):
            name = registry.claim(item.context, item.terraform_type, name_hint(item))
            vpc_names[item.id] = name
    named: dict[str, str] = {}
    for item in items:
        if item.terraform_type in ("aws_vpc", "aws_default_vpc"):
            named[item.key] = vpc_names[item.id]
        else:
            named[item.key] = registry.claim(item.context, item.terraform_type, name_hint(item, vpc_names))
        entries.append(
            SelectionEntry(
                key=item.key,
                context=item.context,
                service=item.service,
                terraform_type=item.terraform_type,
                name=named[item.key],
                import_id=import_id_for(item),
                resource_type=item.resource_type,
                tier=item.tier,
                source_id=item.id,
                vpc_id=_vpc_of(item),
                origin=chosen[item.key],
                depends_on=sorted(deps.get(item.key, set())),
            )
        )

    entries += _derived(items, named, registry)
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


_ORDER = [
    "aws_vpc",
    "aws_default_vpc",
    "aws_vpc_dhcp_options",
    "aws_subnet",
    "aws_default_subnet",
    "aws_internet_gateway",
    "aws_egress_only_internet_gateway",
    "aws_eip",
    "aws_nat_gateway",
    "aws_route_table",
    "aws_default_route_table",
    "aws_security_group",
    "aws_default_security_group",
    "aws_network_acl",
    "aws_default_network_acl",
]


#: Tipos cujo ID de importação não é o ID do próprio recurso (documentação do provider AWS).
#: ``aws_default_route_table`` é importado pelo ID da VPC; com o ``rtb-...`` o provider devolve
#: "empty result" e o ``generate-config-out`` não gera nada (conta real, 2026-12-21).
_IMPORT_ID_FIELDS = {"aws_default_route_table": "VpcId"}


def import_id_for(item: InventoryItem) -> str:
    field_name = _IMPORT_ID_FIELDS.get(item.terraform_type or "")
    raw = item.raw if isinstance(item.raw, dict) else {}
    return str(raw.get(field_name) or item.id) if field_name else str(item.id)


def _order(item: InventoryItem) -> tuple:
    tf = item.terraform_type or ""
    rank = _ORDER.index(tf) if tf in _ORDER else len(_ORDER)
    return (item.context != "global", item.context, rank, tf, item.id or "")


def _derived(items: list[InventoryItem], named: dict[str, str], registry: NameRegistry) -> list[SelectionEntry]:
    """Associações que a API devolve dentro de outro recurso."""
    out: list[SelectionEntry] = []
    ids_in_selection = {(i.context, i.id): i for i in items}
    for item in items:
        raw = item.raw if isinstance(item.raw, dict) else {}
        if item.terraform_type in ("aws_route_table", "aws_default_route_table"):
            for assoc in raw.get("Associations") or []:
                if assoc.get("Main"):
                    continue
                state = (assoc.get("AssociationState") or {}).get("State", "associated")
                if state != "associated":
                    continue
                target = assoc.get("SubnetId") or assoc.get("GatewayId")
                if not target:
                    continue
                target_item = ids_in_selection.get((item.context, target))
                target_name = named.get(target_item.key) if target_item else short_id(target)
                name = registry.claim(item.context, "aws_route_table_association", f"{named[item.key]}_{target_name}")
                out.append(
                    SelectionEntry(
                        key=f"{item.key}#association/{assoc.get('RouteTableAssociationId') or target}",
                        context=item.context,
                        service=item.service,
                        terraform_type="aws_route_table_association",
                        name=name,
                        import_id=f"{target}/{item.id}",
                        resource_type="route_table_association",
                        tier=item.tier,
                        vpc_id=raw.get("VpcId"),
                        origin=Origin.DERIVED,
                        depends_on=[item.key] + ([target_item.key] if target_item else []),
                    )
                )
        if item.terraform_type in ("aws_vpc", "aws_default_vpc"):
            dopt = ids_in_selection.get((item.context, raw.get("DhcpOptionsId")))
            if dopt is not None:
                name = registry.claim(item.context, "aws_vpc_dhcp_options_association", named[item.key])
                out.append(
                    SelectionEntry(
                        key=f"{item.key}#dhcp-options-association",
                        context=item.context,
                        service=item.service,
                        terraform_type="aws_vpc_dhcp_options_association",
                        name=name,
                        import_id=item.id,
                        resource_type="vpc_dhcp_options_association",
                        tier=item.tier,
                        vpc_id=item.id,
                        origin=Origin.DERIVED,
                        depends_on=[item.key, dopt.key],
                    )
                )
    return out


def save_selection(selection: Selection, inventory_dir: Path) -> Path:
    path = inventory_dir / SELECTION_FILE
    path.write_text(selection.model_dump_json(indent=2), encoding="utf-8")
    return path


def load_selection(path: Path) -> Selection:
    if path.is_dir():
        candidate = path / "inventory" / SELECTION_FILE
        path = candidate if candidate.exists() else path / SELECTION_FILE
    return Selection.model_validate_json(path.read_text(encoding="utf-8"))

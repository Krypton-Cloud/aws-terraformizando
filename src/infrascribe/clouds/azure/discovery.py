"""Descoberta no Azure pelo Resource Graph (A-32): a subscription inteira em poucas consultas.

* ``resources``: todos os recursos da subscription;
* ``resourcecontainers``: os resource groups, que vão para o contexto ``global`` (A-33).

Recursos sem região (``global``) também vão para o contexto ``global``. Os de regiões que o operador
não escolheu continuam no inventário, como fora do escopo, para o relatório mostrar tudo.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime

from infrascribe import __version__
from infrascribe.clouds.azure import API_RESOURCE_GRAPH
from infrascribe.clouds.azure.auth import Connection
from infrascribe.clouds.azure.catalog import AzureCatalogEntry, load_catalog, service_of
from infrascribe.clouds.azure.http import ArmError
from infrascribe.clouds.azure.sanitize import sanitize
from infrascribe.inventory.coverage import classify_all
from infrascribe.inventory.models import (
    GLOBAL_CONTEXT,
    CallOutcome,
    CallRecord,
    DiscoveryMeta,
    DiscoveryResult,
    InventoryItem,
    ItemSource,
    ItemStatus,
)

log = logging.getLogger(__name__)

CLOUD = "azure"
OPERATION = "resource-graph"
_COLUMNS = "id, name, type, location, resourceGroup, tags, kind, sku, managedBy, identity, properties"
QUERIES = {
    "resourcecontainers": (
        "resourcecontainers | where type =~ 'microsoft.resources/subscriptions/resourcegroups' "
        "| project id, name, type, location, resourceGroup, tags, managedBy, properties"
    ),
    "resources": f"resources | project {_COLUMNS}",
}
#: Resource groups criados pelo próprio Azure ou por serviços gerenciados.
_MANAGED_RG_PREFIXES = (
    "networkwatcherrg",
    "defaultresourcegroup-",
    "mc_",  # nós do AKS
    "azurebackuprg",
    "cloud-shell-storage-",
    "databricks-rg-",
    "managed-rg-",
)

#: Tipos em que ``managedBy`` indica a quem o recurso está ligado, não que o Azure o criou.
_MANAGED_BY_IS_ATTACHMENT = frozenset({"microsoft.compute/disks"})

ProgressCallback = Callable[[str, int, int, str], None]


def context_of(location: str | None, arm_type: str, entry: AzureCatalogEntry | None) -> str:
    if entry is not None and entry.scope == "global":
        return GLOBAL_CONTEXT
    loc = (location or "").replace(" ", "").lower()
    return loc if loc and loc != "global" else GLOBAL_CONTEXT


def is_managed(row: dict, entry: AzureCatalogEntry | None) -> bool:
    if entry is not None and entry.managed:
        return True
    arm_type = str(row.get("type") or "").lower()
    # Em discos, managedBy é só a VM à qual estão ligados, não quem os criou.
    if row.get("managedBy") and arm_type not in _MANAGED_BY_IS_ATTACHMENT:
        return True
    name = str(row.get("name") or "").lower()
    if arm_type == "microsoft.resources/subscriptions/resourcegroups":
        return name.startswith(_MANAGED_RG_PREFIXES)
    if arm_type == "microsoft.sql/servers/databases":
        return name == "master"
    return False


def to_item(row: dict, regions: set[str], catalog: dict[str, AzureCatalogEntry]) -> InventoryItem:
    arm_type = str(row.get("type") or "").lower()
    entry = catalog.get(arm_type)
    context = context_of(row.get("location"), arm_type, entry)
    status, reason = ItemStatus.UNCLASSIFIED, None
    if context != GLOBAL_CONTEXT and context not in regions:
        status, reason = ItemStatus.OUT_OF_SCOPE, f"Região {context} não selecionada"
    return InventoryItem(
        key=str(row["id"]),
        service=service_of(arm_type),
        operation=OPERATION,
        context=context,
        source=ItemSource.CATALOG if entry else ItemSource.GENERIC,
        resource_type=entry.name if entry else arm_type.split("/", 1)[-1],
        terraform_type=entry.terraform_type if entry else None,
        tier=entry.tier if entry else None,
        id=str(row["id"]),
        name=row.get("name"),
        tags={str(k): str(v) for k, v in (row.get("tags") or {}).items()},
        aws_managed=is_managed(row, entry),  # "criado pela nuvem"; o nome do campo é histórico
        status=status,
        reason=reason,
        raw=sanitize(row),
    )


def run_discovery(
    conn: Connection,
    *,
    regions: list[str],
    client_name: str,
    operator_name: str,
    progress: ProgressCallback | None = None,
) -> DiscoveryResult:
    started = datetime.now(UTC)
    catalog = load_catalog()
    selected = set(regions)
    items: dict[str, InventoryItem] = {}
    calls: list[CallRecord] = []
    duplicates = 0
    total = len(QUERIES)
    for done, (name, query) in enumerate(QUERIES.items()):
        if progress:
            progress(GLOBAL_CONTEXT, done, total, name)
        began, pages, count = time.monotonic(), 0, 0
        outcome, error_code, message = CallOutcome.OK, None, None
        try:
            for page in conn.client.resource_graph(conn.scope_id, query, API_RESOURCE_GRAPH):
                pages += 1
                for row in page:
                    if not row.get("id"):
                        continue
                    item = to_item(row, selected, catalog)
                    if item.key.lower() in items:
                        duplicates += 1
                        continue
                    items[item.key.lower()] = item
                    count += 1
        except ArmError as exc:
            outcome = CallOutcome.NO_PERMISSION if exc.no_permission else CallOutcome.ERROR
            error_code, message = exc.code or str(exc.status or ""), str(exc)
            log.warning("Resource Graph (%s): %s", name, exc)
        if outcome is CallOutcome.OK and count == 0:
            outcome = CallOutcome.EMPTY
        calls.append(
            CallRecord(
                service="resourcegraph",
                operation=name,
                context=GLOBAL_CONTEXT,
                region=GLOBAL_CONTEXT,
                outcome=outcome,
                calls=max(pages, 1),
                items=count,
                error_code=error_code,
                message=message,
                seconds=round(time.monotonic() - began, 3),
            )
        )
    if progress:
        progress(GLOBAL_CONTEXT, total, total, "")

    result = DiscoveryResult(
        meta=DiscoveryMeta(
            tool_version=__version__,
            started_at=started,
            finished_at=datetime.now(UTC),
            cloud=CLOUD,
            scope_id=conn.scope_id,
            scope_alias=conn.scope_alias,
            identity=conn.identity,
            profile_kind=conn.auth_method,
            client_name=client_name,
            operator_name=operator_name,
            regions=regions,
        ),
        items=sorted(items.values(), key=lambda i: (i.context != GLOBAL_CONTEXT, i.context, i.service, i.key.lower())),
        calls=calls,
        duplicates_removed=duplicates,
    )
    classify_all(result)
    return result

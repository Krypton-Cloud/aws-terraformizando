"""Monta o motor a partir de uma conexão validada e produz o ``DiscoveryResult``."""

from __future__ import annotations

from datetime import UTC, datetime

from terraformizando import __version__
from terraformizando.clouds.aws.auth.connection import Connection
from terraformizando.clouds.aws.discovery.catalog import Catalog, load_catalog
from terraformizando.clouds.aws.discovery.engine import DiscoveryEngine, ProgressCallback
from terraformizando.inventory.coverage import classify_all
from terraformizando.inventory.models import DiscoveryMeta, DiscoveryResult


def run_discovery(
    conn: Connection,
    *,
    regions: list[str],
    client_name: str,
    operator_name: str,
    include_services: set[str] | None = None,
    exclude_services: set[str] | None = None,
    max_workers: int = 8,
    progress: ProgressCallback | None = None,
    catalog: Catalog | None = None,
) -> DiscoveryResult:
    started = datetime.now(UTC)
    session = conn.session

    engine = DiscoveryEngine(
        catalog=catalog or load_catalog(),
        client_factory=conn.client,
        account_id=conn.scope_id,
        partition=conn.partition,
        regions=regions,
        available_services=session.get_available_services(),
        service_regions=lambda svc: session.get_available_regions(svc, partition_name=conn.partition),
        include_services=include_services,
        exclude_services=exclude_services,
        max_workers=max_workers,
        progress=progress,
    )
    engine.run()

    result = DiscoveryResult(
        meta=DiscoveryMeta(
            tool_version=__version__,
            started_at=started,
            finished_at=datetime.now(UTC),
            scope_id=conn.scope_id,
            scope_alias=conn.scope_alias,
            identity=conn.identity,
            partition=conn.partition,
            profile=conn.profile.name,
            profile_kind=conn.profile.kind.value,
            client_name=client_name,
            operator_name=operator_name,
            regions=regions,
        ),
        items=engine.items,
        calls=engine.calls,
        skipped_services=engine.skipped_services,
        skipped_operations=engine.skipped_operations,
        operations_needing_params=engine.operations_needing_params,
        duplicates_removed=engine.duplicates,
    )
    classify_all(result)
    return result

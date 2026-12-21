"""Relatório de cobertura no terminal (RF-04)."""

from __future__ import annotations

from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from infrascribe.inventory.coverage import (
    MANAGED_EXAMPLES,
    NO_PERMISSION_LABEL,
    STATUS_LABELS,
    STATUS_ORDER,
    auth_label,
    by_cloud,
    cloud_label,
    scope_label,
    summarize,
)
from infrascribe.inventory.models import DiscoveryResult, ItemStatus

STATUS_STYLE = {
    ItemStatus.CONVERTIBLE: "green",
    ItemStatus.REFERENCE_ONLY: "yellow",
    ItemStatus.NOT_CONVERTIBLE: "red",
    ItemStatus.UNCLASSIFIED: "magenta",
    ItemStatus.OUT_OF_SCOPE: "dim",
}


def render_coverage(console: Console, result: DiscoveryResult, files: list[Path] | None = None) -> None:
    cov = summarize(result)
    meta = result.meta
    alias = f" ({meta.scope_alias})" if meta.scope_alias else ""
    label = cloud_label(meta.cloud)
    duration = ""
    if meta.finished_at:
        duration = f"\nDuração: {int((meta.finished_at - meta.started_at).total_seconds())}s"
    console.print(
        Panel(
            f"Cliente: [bold]{meta.client_name}[/]   Operador: [bold]{meta.operator_name}[/]\n"
            f"{scope_label(meta.cloud)}: [bold]{meta.scope_id}{alias}[/]   {auth_label(meta)}\n"
            f"Regiões: {', '.join(meta.regions)}{duration}\n"
            f"Tiers com conversor implementado: {', '.join(map(str, meta.implemented_tiers)) or 'nenhum (Fase 1)'}",
            title="Relatório de cobertura",
            expand=False,
        )
    )

    totals = Table(title="Totais", show_lines=False)
    totals.add_column("Status")
    totals.add_column("Quantidade", justify="right")
    for status in STATUS_ORDER:
        totals.add_row(f"[{STATUS_STYLE[status]}]{STATUS_LABELS[status]}[/]", str(cov.totals.get(status, 0)))
    totals.add_row(f"{NO_PERMISSION_LABEL} (chamadas)", str(cov.no_permission_calls))
    totals.add_row("[bold]Total de recursos[/]", f"[bold]{len(result.items)}[/]")
    console.print(totals)

    if cov.by_type:
        table = Table(title="Recursos por tipo", show_lines=False)
        table.add_column("Contexto", no_wrap=True, max_width=14)
        table.add_column("Recurso", overflow="fold")
        table.add_column("Terraform", overflow="fold")
        table.add_column("Qtde", justify="right", no_wrap=True)
        table.add_column(label, justify="right", no_wrap=True)
        table.add_column("St", no_wrap=True)
        table.add_column("Motivo", overflow="fold", max_width=20)
        for r in cov.by_type:
            style = STATUS_STYLE[r.status]
            table.add_row(
                r.context,
                f"{r.service}/{r.resource_type}",
                r.terraform_type or "-",
                str(r.count),
                str(r.aws_managed) if r.aws_managed else "",
                f"[{style}]{STATUS_LABELS[r.status].split()[0]}[/]",
                _short_reason(r.reason),
            )
        console.print(table)
        console.print(
            "[dim]St: " + "  ".join(STATUS_LABELS[s] for s in STATUS_ORDER) + ". "
            f"Coluna {label}: quantos foram criados {by_cloud(meta.cloud, own=True)} "
            f"(ex.: {MANAGED_EXAMPLES.get(meta.cloud, '-')}).[/]"
        )

    if cov.unclassified:
        table = Table(
            title=f"❓ Não classificados (existem na {scope_label(meta.cloud).lower()}, "
            "ainda sem mapeamento no catálogo)"
        )
        table.add_column("Contexto")
        table.add_column("Serviço")
        table.add_column("Origem (operação)")
        table.add_column("Qtde", justify="right")
        for c, s, o, n in cov.unclassified:
            table.add_row(c, s, o, str(n))
        console.print(table)

    if cov.no_permission:
        table = Table(title=f"{NO_PERMISSION_LABEL} — recursos destes tipos podem existir")
        table.add_column("Contexto")
        table.add_column("Serviço")
        table.add_column("Operação")
        table.add_column("Código")
        table.add_column("Chamadas", justify="right")
        for row in cov.no_permission:
            table.add_row(*row[:4], str(row[4]))
        console.print(table)

    if cov.errors:
        table = Table(title="Erros de chamada")
        table.add_column("Contexto")
        table.add_column("Serviço")
        table.add_column("Operação")
        table.add_column("Código")
        table.add_column("Chamadas", justify="right")
        for row in cov.errors:
            table.add_row(*row[:4], str(row[4]))
        console.print(table)

    console.print(
        f"[dim]Serviços ignorados: {len(result.skipped_services)} · operações ignoradas pela política: "
        f"{len(result.skipped_operations)} · duplicatas removidas: {result.duplicates_removed} · "
        f"operações que exigem parâmetros: {result.operations_needing_params}[/]"
    )
    for path in files or []:
        console.print(f"Arquivo gravado: [bold]{path}[/]")


def _short_reason(reason: str | None) -> str:
    """'Conversor previsto no Tier 3' -> 'Tier 3' para caber em terminais estreitos."""
    if not reason:
        return ""
    return reason.replace("Conversor previsto no ", "")

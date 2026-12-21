"""Diretório de saída e gravação dos arquivos do inventário."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from infrascribe.inventory.coverage import (
    NO_PERMISSION_LABEL,
    STATUS_LABELS,
    STATUS_ORDER,
    by_cloud,
    cloud_label,
    scope_label,
    summarize,
)
from infrascribe.inventory.models import DiscoveryResult, ItemStatus

DISCOVERY_FILE = "discovery.json"
COVERAGE_FILE = "coverage-report.md"
LOG_FILE = "run.log"


def _slug(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_.-]+", "-", value).strip("-") or "conta"


def run_directory(output_dir: Path, scope_id: str, alias: str | None, when: datetime) -> Path:
    name = f"{scope_id}-{_slug(alias)}" if alias else scope_id
    path = output_dir / name / when.strftime("%Y-%m-%d_%H%M%S")
    (path / "inventory").mkdir(parents=True, exist_ok=True)
    return path


def inventory_dir(run_dir: Path) -> Path:
    return run_dir / "inventory"


def save_discovery(result: DiscoveryResult, run_dir: Path) -> Path:
    path = inventory_dir(run_dir) / DISCOVERY_FILE
    path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    return path


def load_discovery(path: Path) -> DiscoveryResult:
    if path.is_dir():
        candidate = path / "inventory" / DISCOVERY_FILE
        path = candidate if candidate.exists() else path / DISCOVERY_FILE
    return DiscoveryResult.model_validate_json(path.read_text(encoding="utf-8"))


def _md_escape(value: object) -> str:
    return str(value if value is not None else "-").replace("|", "\\|")


def save_coverage_markdown(result: DiscoveryResult, run_dir: Path) -> Path:
    cov = summarize(result)
    meta = result.meta
    lines = [
        "# Relatório de cobertura",
        "",
        f"- **Cliente:** {meta.client_name}",
        f"- **Operador:** {meta.operator_name}",
        f"- **Nuvem:** {cloud_label(meta.cloud)}",
        f"- **{scope_label(meta.cloud)}:** {meta.scope_id}" + (f" ({meta.scope_alias})" if meta.scope_alias else ""),
        f"- **Identidade:** `{meta.identity}`",
        f"- **Regiões:** {', '.join(meta.regions)}",
        f"- **Início:** {meta.started_at.isoformat()}",
        f"- **Fim:** {meta.finished_at.isoformat() if meta.finished_at else '-'}",
        f"- **Versão da ferramenta:** {meta.tool_version}",
        f"- **Tiers com conversor implementado:** {', '.join(map(str, meta.implemented_tiers)) or 'nenhum'}",
        "",
        "## Totais",
        "",
        "| Status | Quantidade |",
        "|---|---:|",
    ]
    lines += [f"| {STATUS_LABELS[s]} | {cov.totals.get(s, 0)} |" for s in STATUS_ORDER]
    lines += [
        f"| {NO_PERMISSION_LABEL} (chamadas) | {cov.no_permission_calls} |",
        "",
        f"Duplicatas removidas: {result.duplicates_removed}. "
        f"Operações que exigem parâmetros (não chamadas na varredura genérica): {result.operations_needing_params}.",
        "",
        "## Recursos por tipo",
        "",
        f"| Contexto | Serviço | Tipo | Terraform | Qtde | Gerenciado {by_cloud(meta.cloud)} | Status | Motivo |",
        "|---|---|---|---|---:|---:|---|---|",
    ]
    for r in cov.by_type:
        lines.append(
            f"| {r.context} | {r.service} | {r.resource_type} | {_md_escape(r.terraform_type)} | {r.count} | "
            f"{r.aws_managed} | {STATUS_LABELS[r.status]} | {_md_escape(r.reason)} |"
        )

    lines += ["", "## Não classificados", "", "| Contexto | Serviço | Origem | Qtde |", "|---|---|---|---:|"]
    lines += [f"| {c} | {s} | {_md_escape(o)} | {n} |" for c, s, o, n in cov.unclassified]

    lines += [
        "",
        "## Sem permissão",
        "",
        "Listagens que falharam por falta de permissão. Recursos desses tipos podem existir.",
        "",
        "| Contexto | Serviço | Operação | Código | Chamadas |",
        "|---|---|---|---|---:|",
    ]
    lines += [f"| {c} | {s} | {o} | {code} | {n} |" for c, s, o, code, n in cov.no_permission]

    if cov.errors:
        lines += ["", "## Erros", "", "| Contexto | Serviço | Operação | Código | Chamadas |", "|---|---|---|---|---:|"]
        lines += [f"| {c} | {s} | {o} | {code} | {n} |" for c, s, o, code, n in cov.errors]

    lines += ["", "## Lista completa de recursos", ""]
    for status in STATUS_ORDER:
        group = [i for i in result.items if i.status is status]
        if not group:
            continue
        lines += [f"### {STATUS_LABELS[status]} ({len(group)})", "", "| Contexto | Serviço | Tipo | ID | Nome | ARN |"]
        lines.append("|---|---|---|---|---|---|")
        for i in sorted(group, key=lambda x: (x.context, x.service, x.resource_type or x.operation, x.id or "")):
            lines.append(
                f"| {i.context} | {i.service} | {_md_escape(i.resource_type or i.operation)} | "
                f"{_md_escape(i.id)} | {_md_escape(i.name)} | {_md_escape(i.arn)} |"
            )
        lines.append("")

    lines += [
        "## Serviços ignorados",
        "",
        "| Serviço | Motivo |",
        "|---|---|",
    ]
    lines += [f"| {s.service} | {_md_escape(s.reason)} |" for s in result.skipped_services]
    lines += [
        "",
        f"Operações ignoradas pela política (dados de referência/operacionais ou sensíveis): "
        f"{len(result.skipped_operations)} — lista completa em `discovery.json` (`skipped_operations`).",
        "",
    ]

    path = inventory_dir(run_dir) / COVERAGE_FILE
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def unclassified_count(result: DiscoveryResult) -> int:
    return sum(1 for i in result.items if i.status is ItemStatus.UNCLASSIFIED)

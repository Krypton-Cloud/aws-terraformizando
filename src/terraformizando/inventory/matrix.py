"""Matriz de cobertura a partir do catálogo (``tfz catalog``, docs/10-cobertura.md).

Fonte de verdade: os YAML do catálogo + ``IMPLEMENTED_TIERS`` + tipos derivados da seleção. O
documento é gerado e um teste falha se ele divergir do código.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass

from terraformizando.clouds.aws.discovery.catalog import Catalog, CatalogEntry
from terraformizando.clouds.aws.discovery.scopes import is_global_service
from terraformizando.generate.selection import DERIVED_TYPES
from terraformizando.inventory.coverage import IMPLEMENTED_TIERS

#: Recursos Terraform que já passaram por plan sem alterações numa conta real (A-14). Atualize ao
#: validar novos tipos; os demais dos tiers convertidos têm só testes com respostas reais da API.
REAL_ACCOUNT_VALIDATED: frozenset[str] = frozenset(
    {
        "aws_default_network_acl",
        "aws_default_route_table",
        "aws_default_security_group",
        "aws_default_subnet",
        "aws_default_vpc",
        "aws_eip",
        "aws_flow_log",
        "aws_internet_gateway",
        "aws_nat_gateway",
        "aws_route_table",
        "aws_route_table_association",
        "aws_security_group",
        "aws_subnet",
        "aws_vpc",
        "aws_vpc_dhcp_options",
        "aws_vpc_dhcp_options_association",
        "aws_vpc_endpoint",
    }
)

TIER_NAMES: dict[int, str] = {
    1: "Rede",
    2: "Computação",
    3: "Identidade e segurança",
    4: "Dados e armazenamento",
    5: "Serverless e integração",
    6: "Containers",
    7: "DNS e borda",
    8: "Observabilidade e governança",
}

DOC_HEADER = """# 10 - Cobertura de serviços

> Gerado por `tfz catalog --markdown > docs/10-cobertura.md`. Não edite à mão:
> `tests/test_matrix.py` falha se este arquivo divergir do catálogo.

A cobertura tem duas camadas:

- **Descoberta** (Fase 1): todos os serviços do boto3 são varridos com as operações de leitura
  sem parâmetros obrigatórios permitidas pela lista de bloqueio (`clouds/aws/policy.py`). O que não está
  no catálogo aparece como ❓ **Não classificado**, com o ARN ou ID que a API devolveu. Os tipos do
  catálogo abaixo são **identificados**: têm ID, nome, ARN, tags e tipo Terraform conhecidos.
- **Conversão** (Fase 2+): só os tiers com conversor geram Terraform. Os demais tipos do catálogo aparecem como
  ❌ **Não convertível** no relatório até o tier ser entregue (A-11)."""


@dataclass(frozen=True)
class Row:
    tier: int
    service: str
    type: str
    terraform: str
    scope: str
    notes: str


def _scope(entry: CatalogEntry) -> str:
    if entry.scope == "global" or is_global_service(entry.service):
        return "global"
    return "regional"


def _terraform(entry: CatalogEntry) -> str:
    text = f"`{entry.terraform_type}`" if entry.terraform_type else "—"
    if entry.aws_managed_terraform_type:
        text += f" (padrão da AWS: `{entry.aws_managed_terraform_type}`)"
    return text


def rows(catalog: Catalog) -> list[Row]:
    result = [
        Row(
            tier=e.tier or 0,
            service=e.service,
            type=e.type,
            terraform=_terraform(e),
            scope=_scope(e),
            notes=(e.notes or "").strip(),
        )
        for e in catalog.entries
    ]
    for tier, derived in DERIVED_TYPES.items():
        for terraform_type, note in derived:
            result.append(Row(tier, "—", "(derivado)", f"`{terraform_type}`", "regional", note))
    return sorted(result, key=lambda r: (r.tier, r.service, r.type))


def terraform_types(row_list: list[Row]) -> set[str]:
    found: set[str] = set()
    for row in row_list:
        found.update(re.findall(r"`([a-z0-9_]+)`", row.terraform))
    return found


def _status(tier: int) -> str:
    return "✅ converte" if tier in IMPLEMENTED_TIERS else "🔎 identifica, conversor pendente"


def _validated(row: Row) -> str:
    if row.tier not in IMPLEMENTED_TIERS:
        return "—"
    types = re.findall(r"`([a-z0-9_]+)`", row.terraform)
    done = [t for t in types if t in REAL_ACCOUNT_VALIDATED]
    if not done:
        return "⏳ só testes"
    if len(done) == len(types):
        return "✅"
    return "✅ " + ", ".join(f"`{t}`" for t in done)


def render_markdown(catalog: Catalog) -> str:
    all_rows = rows(catalog)
    by_tier: dict[int, list[Row]] = defaultdict(list)
    for row in all_rows:
        by_tier[row.tier].append(row)

    lines = [DOC_HEADER, "", "## Resumo", ""]
    lines += ["| Tier | Tema | Serviços | Tipos | Recursos Terraform | Status |", "|---|---|---|---|---|---|"]
    for tier in sorted(by_tier):
        tier_rows = by_tier[tier]
        services = sorted({r.service for r in tier_rows if r.service != "—"})
        lines.append(
            f"| {tier} | {TIER_NAMES.get(tier, '—')} | {len(services)} | "
            f"{sum(1 for r in tier_rows if r.service != '—')} | {len(terraform_types(tier_rows))} | {_status(tier)} |"
        )
    total_services = len({r.service for r in all_rows if r.service != "—"})
    total_types = sum(1 for r in all_rows if r.service != "—")
    converted = sorted(terraform_types([r for r in all_rows if r.tier in IMPLEMENTED_TIERS]))
    validated = [t for t in converted if t in REAL_ACCOUNT_VALIDATED]
    lines += [
        f"| **Total** | | **{total_services}** | **{total_types}** | **{len(terraform_types(all_rows))}** | "
        f"{len(converted)} convertidos, {len(validated)} validados em conta real |",
        "",
    ]

    for tier in sorted(by_tier):
        lines += [f"## Tier {tier} — {TIER_NAMES.get(tier, '—')} ({_status(tier)})", ""]
        lines += [
            "| Serviço | Tipo | Recurso Terraform | Escopo | Plan em conta real | Observação |",
            "|---|---|---|---|---|---|",
        ]
        for r in by_tier[tier]:
            notes = r.notes.replace("|", "\\|").replace("\n", " ")
            lines.append(f"| {r.service} | `{r.type}` | {r.terraform} | {r.scope} | {_validated(r)} | {notes} |")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"

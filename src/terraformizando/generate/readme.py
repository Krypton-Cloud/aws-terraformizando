"""README do código gerado (RF-08) com diagrama Mermaid por região (RF-09, A-16)."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from terraformizando import __version__
from terraformizando.generate.scaffold import tfvars_name
from terraformizando.generate.selection import Origin, Selection, SelectionEntry
from terraformizando.generate.validate import ContextValidation
from terraformizando.generate.versions import (
    AWS_PROVIDER_CONSTRAINT,
    AWS_PROVIDER_SOURCE,
    TERRAFORM_MIN_VERSION,
    runtime,
)
from terraformizando.inventory.models import DiscoveryResult

_VPC_TYPES = ("aws_vpc", "aws_default_vpc")
_SUBNET_TYPES = ("aws_subnet", "aws_default_subnet")
_EDGE_TYPES = {
    "aws_internet_gateway": "Internet gateway",
    "aws_egress_only_internet_gateway": "Egress-only IGW",
    "aws_nat_gateway": "NAT gateway",
    "aws_vpc_endpoint": "VPC endpoint",
    "aws_vpn_gateway": "VPN gateway",
    "aws_ec2_transit_gateway_vpc_attachment": "TGW attachment",
}


def _mid(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", text)


def _label(text: str) -> str:
    return text.replace('"', "'")


def mermaid_for_context(entries: list[SelectionEntry], raw_by_key: dict[str, dict]) -> str | None:
    vpcs = [e for e in entries if e.terraform_type in _VPC_TYPES]
    if not vpcs:
        return None
    lines = ["```mermaid", "flowchart TB"]
    for vpc in vpcs:
        raw = raw_by_key.get(vpc.key, {})
        cidr = raw.get("CidrBlock", "")
        lines.append(f'  subgraph {_mid(vpc.address)}["VPC {_label(vpc.name)} {cidr}"]')
        subnets = [e for e in entries if e.terraform_type in _SUBNET_TYPES and e.vpc_id == vpc.source_id]
        by_az: dict[str, list[SelectionEntry]] = defaultdict(list)
        for sn in subnets:
            by_az[raw_by_key.get(sn.key, {}).get("AvailabilityZone", "?")].append(sn)
        for az in sorted(by_az):
            lines.append(f'    subgraph {_mid(vpc.address + "_" + az)}["{az}"]')
            for sn in by_az[az]:
                sn_cidr = raw_by_key.get(sn.key, {}).get("CidrBlock", "")
                lines.append(f'      {_mid(sn.address)}["{_label(sn.name)}<br/>{sn_cidr}"]')
            lines.append("    end")
        sgs = [
            e
            for e in entries
            if e.terraform_type in ("aws_security_group", "aws_default_security_group") and e.vpc_id == vpc.source_id
        ]
        if sgs:
            names = ", ".join(e.name for e in sgs[:6]) + (f" +{len(sgs) - 6}" if len(sgs) > 6 else "")
            lines.append(f'    {_mid(vpc.address + "_sgs")}[["Security groups: {_label(names)}"]]')
        lines.append("  end")
        for e in entries:
            if e.terraform_type in _EDGE_TYPES and e.vpc_id == vpc.source_id:
                lines.append(f'  {_mid(e.address)}(["{_EDGE_TYPES[e.terraform_type]}: {_label(e.name)}"])')
                lines.append(f"  {_mid(e.address)} --- {_mid(vpc.address)}")
    lines.append("```")
    return "\n".join(lines)


def render_readme(
    selection: Selection,
    result: DiscoveryResult,
    validations: list[ContextValidation],
    terraform_version: str | None,
    generated_at: datetime,
    diagrams: dict[str, list[Path]] | None = None,
) -> str:
    raw_by_key = {i.key: i.raw for i in result.items if isinstance(i.raw, dict)}
    account = selection.account_id + (f" ({selection.account_alias})" if selection.account_alias else "")
    by_ctx = {v.context: v for v in validations}
    lines = [
        f"# Infraestrutura AWS: {selection.client_name}",
        "",
        "Código Terraform gerado pelo [aws-terraformizando](https://github.com/Krypton-Cloud/aws-terraformizando) "
        "a partir do ambiente real, em modo somente leitura.",
        "",
        "| | |",
        "|---|---|",
        f"| Cliente | {selection.client_name} |",
        f"| Operador | {selection.operator_name} |",
        f"| Conta | {account} |",
        f"| Gerado em | {generated_at.strftime('%Y-%m-%d %H:%M UTC')} |",
        f"| Terraform | {terraform_version or '-'} (mínimo `>= {TERRAFORM_MIN_VERSION}`) |",
        f"| Provider AWS | `{AWS_PROVIDER_SOURCE}` `{AWS_PROVIDER_CONSTRAINT}` (travado em `.terraform.lock.hcl`) |",
        f"| Gerado com | aws-terraformizando {__version__}, {runtime().describe()} |",
        f"| Recursos | {len(selection.entries)} |",
        "",
        "## Como usar",
        "",
        "Cada contexto (`global/` e `regions/<região>/`) é um diretório Terraform independente, com state próprio.",
        "",
        "```bash",
        "cd regions/<região>",
        "terraform init",
        "terraform plan -var-file=<região>.tfvars",
        "```",
        "",
        "O primeiro `plan` deve mostrar apenas importações: `N to import, 0 to add, 0 to change, 0 to destroy`. "
        "Depois do `terraform apply` (executado por você, nunca pela ferramenta), os recursos passam a ser "
        "gerenciados pelo Terraform e o arquivo `imports.tf` pode ser removido.",
        "",
        "Antes do primeiro apply, configure o backend remoto em `backend.tf` (exemplo S3 com `use_lockfile`).",
        "",
        "## Replicar o ambiente",
        "",
        "1. Copie o diretório da região, por exemplo `regions/us-east-1` para `regions/us-west-2`.",
        "2. Renomeie o tfvars e ajuste os valores (`region`, CIDRs).",
        "3. Apague `imports.tf`: as importações só valem para o ambiente de origem.",
        "4. Use um state separado.",
        "",
    ]
    for ctx in selection.contexts():
        entries = selection.for_context(ctx)
        folder = "global" if ctx == "global" else f"regions/{ctx}"
        val = by_ctx.get(ctx)
        status = "-"
        if val is not None:
            status = ("✅ " if val.ok else "❌ ") + (str(val.plan) if val.plan else "plan não executado")
        lines += [
            f"## {ctx}",
            "",
            f"Diretório `{folder}/`, variáveis em `{tfvars_name(ctx)}`. Validação: {status}",
            "",
        ]
        diagram = mermaid_for_context(entries, raw_by_key)
        if diagram:
            lines += [diagram, ""]
        for png in (diagrams or {}).get(ctx, []):
            svg = png.with_suffix(".svg")
            lines += [f"![{png.stem}]({png.as_posix()})", "", f"[Versão SVG]({svg.as_posix()})", ""]
        lines += ["| Recurso Terraform | ID na AWS | Origem |", "|---|---|---|"]
        labels = {Origin.SELECTED: "selecionado", Origin.DEPENDENCY: "dependência", Origin.DERIVED: "associação"}
        for e in entries:
            lines.append(f"| `{e.address}` | `{e.import_id}` | {labels[e.origin]} |")
        lines.append("")
    lines += [
        "## Arquivos",
        "",
        "| Arquivo | Conteúdo |",
        "|---|---|",
        "| `versions.tf` / `providers.tf` | Versões e provider (região por variável) |",
        "| `.terraform.lock.hcl` | Provider travado na versão validada, hashes por plataforma (versione) |",
        "| `.tflint.hcl` | Regras do tflint (plugin AWS) usadas na validação |",
        "| `variables.tf` / `<contexto>.tfvars` | Variáveis e valores do ambiente de origem |",
        "| `imports.tf` | Blocos `import {}` do ambiente de origem |",
        "| `vpc.tf`, ... | Recursos, um arquivo por serviço |",
        "| `diagrams/` | Diagramas PNG/SVG por região e por VPC (ícones AWS) |",
        "| `inventory/` | Descoberta, cobertura, seleção e relatório de validação |",
        "",
    ]
    return "\n".join(lines)

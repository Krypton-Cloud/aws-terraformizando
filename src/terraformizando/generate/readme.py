"""README do código gerado (RF-08) com diagrama Mermaid por região (RF-09, A-16)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from terraformizando import __version__
from terraformizando.cloud import get_rules
from terraformizando.generate.scaffold import tfvars_name
from terraformizando.generate.selection import Origin, Selection
from terraformizando.generate.validate import ContextValidation
from terraformizando.generate.versions import TERRAFORM_MIN_VERSION, runtime
from terraformizando.inventory.models import DiscoveryResult


def render_readme(
    selection: Selection,
    result: DiscoveryResult,
    validations: list[ContextValidation],
    terraform_version: str | None,
    generated_at: datetime,
    diagrams: dict[str, list[Path]] | None = None,
) -> str:
    rules = get_rules(selection.cloud)
    provider = rules.terraform
    raw_by_key = {i.key: i.raw for i in result.items if isinstance(i.raw, dict)}
    account = selection.scope_id + (f" ({selection.scope_alias})" if selection.scope_alias else "")
    by_ctx = {v.context: v for v in validations}
    lines = [
        f"# Infraestrutura {rules.display_name}: {selection.client_name}",
        "",
        "Código Terraform gerado pelo [aws-terraformizando](https://github.com/Krypton-Cloud/aws-terraformizando) "
        "a partir do ambiente real, em modo somente leitura.",
        "",
        "| | |",
        "|---|---|",
        f"| Cliente | {selection.client_name} |",
        f"| Operador | {selection.operator_name} |",
        f"| {rules.scope_label} | {account} |",
        f"| Gerado em | {generated_at.strftime('%Y-%m-%d %H:%M UTC')} |",
        f"| Terraform | {terraform_version or '-'} (mínimo `>= {TERRAFORM_MIN_VERSION}`) |",
        f"| Provider {rules.display_name} | `{provider.source}` `{provider.version}` "
        "(travado em `.terraform.lock.hcl`) |",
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
        f"Antes do primeiro apply, configure o backend remoto em `backend.tf` ({rules.backend_hint}).",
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
        diagram = rules.mermaid(entries, raw_by_key)
        if diagram:
            lines += [diagram, ""]
        for png in (diagrams or {}).get(ctx, []):
            svg = png.with_suffix(".svg")
            lines += [f"![{png.stem}]({png.as_posix()})", "", f"[Versão SVG]({svg.as_posix()})", ""]
        lines += [f"| Recurso Terraform | {rules.id_label} | Origem |", "|---|---|---|"]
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
        f"| `.tflint.hcl` | Regras do tflint (plugin {rules.display_name}) usadas na validação |",
        "| `variables.tf` / `<contexto>.tfvars` | Variáveis e valores do ambiente de origem |",
        "| `imports.tf` | Blocos `import {}` do ambiente de origem |",
        f"| {rules.files_example} | Recursos, um arquivo por serviço |",
        f"| `diagrams/` | {rules.diagrams_description} |",
        "| `inventory/` | Descoberta, cobertura, seleção e relatório de validação |",
        "",
    ]
    return "\n".join(lines)

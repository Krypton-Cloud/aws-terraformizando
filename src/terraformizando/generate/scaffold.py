"""Arquivos fixos de cada contexto: versions.tf, providers.tf, backend.tf e imports.tf."""

from __future__ import annotations

from pathlib import Path

from terraformizando.generate.selection import SelectionEntry
from terraformizando.generate.versions import AWS_PROVIDER_CONSTRAINT, TERRAFORM_MIN_VERSION

GLOBAL_REGION = "us-east-1"

VERSIONS_TF = f"""terraform {{
  required_version = ">= {TERRAFORM_MIN_VERSION}"

  required_providers {{
    aws = {{
      source  = "hashicorp/aws"
      version = "{AWS_PROVIDER_CONSTRAINT}"
    }}
  }}
}}
"""

PROVIDERS_TF = """provider "aws" {
  region = var.region
}
"""

BACKEND_TF = """# State local por padrão. Para usar S3 com lock nativo, descomente e ajuste (D-06).
# A ferramenta não cria o bucket: ela é somente leitura.
#
# terraform {
#   backend "s3" {
#     bucket       = "meu-bucket-de-state"
#     key          = "{key}/terraform.tfstate"
#     region       = "{region}"
#     encrypt      = true
#     use_lockfile = true
#   }
# }
"""

GITIGNORE = """.terraform/
*.tfstate
*.tfstate.*
tfplan
crash.log
"""


def context_dir(run_dir: Path, context: str) -> Path:
    return run_dir / "global" if context == "global" else run_dir / "regions" / context


def context_region(context: str) -> str:
    return GLOBAL_REGION if context == "global" else context


def tfvars_name(context: str) -> str:
    return f"{context}.tfvars"


def hcl_string(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("${", "$${").replace("%{", "%%{")
    return f'"{escaped}"'


def render_imports(entries: list[SelectionEntry]) -> str:
    lines = [
        "# Blocos de importação: ligam o código ao recurso que já existe na conta.",
        "# Valem só para o ambiente de origem. Para replicar o ambiente em outra região/conta,",
        "# apague este arquivo e use um state separado.",
        "",
    ]
    for entry in entries:
        lines += [
            "import {",
            f"  to = {entry.address}",
            f"  id = {hcl_string(entry.import_id)}",
            "}",
            "",
        ]
    return "\n".join(lines)


def write_scaffold(directory: Path, context: str, entries: list[SelectionEntry], state_key: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    region = context_region(context)
    (directory / "versions.tf").write_text(VERSIONS_TF, encoding="utf-8")
    (directory / "providers.tf").write_text(PROVIDERS_TF, encoding="utf-8")
    (directory / "backend.tf").write_text(
        BACKEND_TF.replace("{key}", state_key).replace("{region}", region), encoding="utf-8"
    )
    (directory / "imports.tf").write_text(render_imports(entries), encoding="utf-8")
    # variables.tf e o tfvars mínimos para o plan de geração; reescritos no pós-processamento.
    (directory / "variables.tf").write_text(
        'variable "region" {\n  description = "Região AWS deste contexto."\n  type        = string\n}\n',
        encoding="utf-8",
    )
    (directory / tfvars_name(context)).write_text(f"region = {hcl_string(region)}\n", encoding="utf-8")

"""Arquivos fixos de cada contexto: versions.tf, providers.tf, backend.tf e imports.tf."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

from infrascribe import env
from infrascribe.cloud import CloudRules, get_rules
from infrascribe.generate.selection import SelectionEntry
from infrascribe.generate.versions import ENV_LOCK_FILE, TERRAFORM_MIN_VERSION
from infrascribe.inventory.models import DEFAULT_CLOUD

log = logging.getLogger(__name__)
LOCK_FILE = ".terraform.lock.hcl"


def versions_tf(rules: CloudRules) -> str:
    provider = rules.terraform
    return f"""terraform {{
  required_version = ">= {TERRAFORM_MIN_VERSION}"

  required_providers {{
    {provider.local_name} = {{
      source  = "{provider.source}"
      version = "{provider.version}"
    }}
  }}
}}
"""


GITIGNORE = """.terraform/
*.tfstate
*.tfstate.*
tfplan
crash.log
"""


def context_dir(run_dir: Path, context: str) -> Path:
    return run_dir / "global" if context == "global" else run_dir / "regions" / context


def context_region(context: str, cloud: str = DEFAULT_CLOUD) -> str:
    return get_rules(cloud).global_region if context == "global" else context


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


def write_scaffold(
    directory: Path, context: str, entries: list[SelectionEntry], state_key: str, cloud: str = DEFAULT_CLOUD
) -> None:
    rules = get_rules(cloud)
    directory.mkdir(parents=True, exist_ok=True)
    region = context_region(context, cloud)
    (directory / "versions.tf").write_text(versions_tf(rules), encoding="utf-8")
    (directory / "providers.tf").write_text(rules.terraform.providers_tf, encoding="utf-8")
    (directory / "backend.tf").write_text(
        rules.terraform.backend_tf.replace("{key}", state_key).replace("{region}", region), encoding="utf-8"
    )
    (directory / "imports.tf").write_text(render_imports(entries), encoding="utf-8")
    # variables.tf e o tfvars mínimos para o plan de geração; reescritos no pós-processamento.
    (directory / "variables.tf").write_text(
        f'variable "region" {{\n  description = {hcl_string(rules.region_description)}\n  type        = string\n}}\n',
        encoding="utf-8",
    )
    (directory / tfvars_name(context)).write_text(f"region = {hcl_string(region)}\n", encoding="utf-8")
    (directory / ".tflint.hcl").write_text(rules.terraform.tflint_hcl, encoding="utf-8")
    install_lock_file(directory)


def install_lock_file(directory: Path) -> bool:
    """Copia o ``.terraform.lock.hcl`` de referência (imagem oficial) antes do ``terraform init``.

    O lock fixa o provider na versão validada com hashes de todas as plataformas: o ``init`` não
    escolhe outra versão e o código gerado roda igual em Linux, macOS e Windows.
    """
    template = env.get("TERRAFORM_LOCK_FILE")
    if not template:
        return False
    source = Path(template)
    if not source.is_file():
        log.warning("%s aponta para %s, que não existe; o init vai resolver o provider sozinho.", ENV_LOCK_FILE, source)
        return False
    shutil.copyfile(source, directory / LOCK_FILE)
    return True

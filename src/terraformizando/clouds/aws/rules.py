"""Regras da AWS para o núcleo (contrato em ``terraformizando/cloud.py``).

Tudo que o ``generate/`` precisa saber sobre a AWS e o provider ``hashicorp/aws``: ordem dos tipos,
rede (VPC) de cada item, IDs de importação especiais, recursos derivados, nomes dos recursos padrão,
arquivos por serviço, atributos que viram blocos, textos do README e a topologia dos diagramas.
"""

from __future__ import annotations

import re

from terraformizando.cloud import CloudRules, TerraformProvider
from terraformizando.clouds.aws import diagram
from terraformizando.generate.naming import NameRegistry, short_id
from terraformizando.generate.selection import Origin, SelectionEntry
from terraformizando.generate.versions import (
    AWS_PROVIDER_CONSTRAINT,
    AWS_PROVIDER_SOURCE,
    TFLINT_RULESET_AWS_VERSION,
)
from terraformizando.inventory.models import InventoryItem

GLOBAL_REGION = "us-east-1"

_VPC_TYPES = ("aws_vpc", "aws_default_vpc")

# ---------------------------------------------------------------- seleção

ORDER = (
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
)

#: Tipos cujo ID de importação não é o ID do próprio recurso (documentação do provider AWS).
#: ``aws_default_route_table`` é importado pelo ID da VPC; com o ``rtb-...`` o provider devolve
#: "empty result" e o ``generate-config-out`` não gera nada (conta real, 2026-12-21).
IMPORT_ID_FIELDS = {"aws_default_route_table": "VpcId"}

#: Recursos Terraform criados a partir de outros itens (não vêm de uma listagem própria), por tier.
#: Usado na matriz de cobertura (docs/10-cobertura.md).
DERIVED_TYPES: dict[int, list[tuple[str, str]]] = {
    1: [
        ("aws_route_table_association", "Uma por associação explícita de subnet/gateway da route table."),
        ("aws_vpc_dhcp_options_association", "Uma por VPC com DHCP options do cliente."),
    ],
}


def _raw(item: InventoryItem) -> dict:
    return item.raw if isinstance(item.raw, dict) else {}


def vpc_of(item: InventoryItem) -> str | None:
    raw = _raw(item)
    if item.terraform_type in _VPC_TYPES:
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


def import_id_for(item: InventoryItem) -> str:
    field_name = IMPORT_ID_FIELDS.get(item.terraform_type or "")
    raw = _raw(item)
    return str(raw.get(field_name) or item.id) if field_name else str(item.id)


def name_hint(item: InventoryItem, vpc_names: dict[str, str] | None) -> str | None:
    """Nomes dos recursos padrão da AWS (A-21); ``None`` deixa a regra genérica decidir."""
    raw = _raw(item)
    tf_type = item.terraform_type or ""
    if tf_type == "aws_default_vpc":
        return "default"
    if tf_type == "aws_default_subnet":
        zone = str(raw.get("AvailabilityZone") or "")
        return f"default_{zone[-1]}" if zone else "default"
    if tf_type in ("aws_default_security_group", "aws_default_network_acl", "aws_default_route_table"):
        vpc_id = raw.get("VpcId")
        if vpc_names and vpc_id in vpc_names:
            return vpc_names[vpc_id]
        return f"vpc_{short_id(vpc_id)}" if vpc_id else "default"
    return None


def derived(items: list[InventoryItem], named: dict[str, str], registry: NameRegistry) -> list[SelectionEntry]:
    """Associações que a API devolve dentro de outro recurso."""
    out: list[SelectionEntry] = []
    ids_in_selection = {(i.context, i.id): i for i in items}
    for item in items:
        raw = _raw(item)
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
                        network_id=raw.get("VpcId"),
                        origin=Origin.DERIVED,
                        depends_on=[item.key] + ([target_item.key] if target_item else []),
                    )
                )
        if item.terraform_type in _VPC_TYPES:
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
                        network_id=item.id,
                        origin=Origin.DERIVED,
                        depends_on=[item.key, dopt.key],
                    )
                )
    return out


# ---------------------------------------------------------------- pós-processamento


def zone_pattern(region: str) -> re.Pattern | None:
    """Zonas da AWS são a região + uma letra (us-east-1a); viram ``${var.region}a``."""
    return re.compile(rf"^{re.escape(region)}([a-z])$")


# ---------------------------------------------------------------- provider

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

TFLINT_HCL = f"""# Regras do tflint usadas na validação (A-14). O plugin AWS valida valores (tipos de instância,
# regiões...). Na imagem oficial ele já vem instalado; fora dela, `tflint --init` o baixa.
plugin "aws" {{
  enabled = true
  version = "{TFLINT_RULESET_AWS_VERSION}"
  source  = "github.com/terraform-linters/tflint-ruleset-aws"
}}
"""

RULES = CloudRules(
    name="aws",
    display_name="AWS",
    type_prefix="aws_",
    global_region=GLOBAL_REGION,
    region_description="Região AWS deste contexto.",
    terraform=TerraformProvider(
        local_name="aws",
        source=AWS_PROVIDER_SOURCE,
        version=AWS_PROVIDER_CONSTRAINT,
        providers_tf=PROVIDERS_TF,
        backend_tf=BACKEND_TF,
        tflint_hcl=TFLINT_HCL,
    ),
    scope_label="Conta",
    id_label="ID na AWS",
    backend_hint="exemplo S3 com `use_lockfile`",
    files_example="`vpc.tf`, ...",
    diagrams_description="Diagramas PNG/SVG por região e por VPC (ícones AWS)",
    network_types=frozenset(_VPC_TYPES),
    order=ORDER,
    network_field="VpcId",
    network_of=vpc_of,
    import_id=import_id_for,
    name_hint=name_hint,
    derived=derived,
    derived_types=DERIVED_TYPES,
    computed_attributes=frozenset({"tags_all"}),
    service_files={("ec2", 1): "vpc.tf"},
    file_titles={"vpc.tf": "Rede: VPC, subnets, rotas, gateways, security groups e NACLs (Tier 1)"},
    cidr_types=frozenset({"aws_vpc", "aws_subnet"}),
    attributes_as_blocks={
        "aws_route_table": ("route",),
        "aws_default_route_table": ("route",),
        "aws_security_group": ("ingress", "egress"),
        "aws_default_security_group": ("ingress", "egress"),
        "aws_network_acl": ("ingress", "egress"),
        "aws_default_network_acl": ("ingress", "egress"),
    },
    zone_pattern=zone_pattern,
    mermaid=diagram.mermaid,
    diagram_targets=diagram.diagram_targets,
)

"""Contrato entre o núcleo e cada nuvem (docs/11-multicloud.md, fase M0).

O núcleo (seleção, pós-processamento, scaffold, README, diagramas, pipeline) não conhece nenhuma
nuvem: tudo que é específico vem de um ``CloudRules``. Cada nuvem expõe o seu em
``infrascribe/clouds/<nuvem>/rules.py`` (variável ``RULES``) e o núcleo o obtém com ``get_rules``.
"""

from __future__ import annotations

import importlib
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from infrascribe.generate.naming import NameRegistry
    from infrascribe.generate.selection import SelectionEntry
    from infrascribe.inventory.models import InventoryItem

#: Nuvens com descoberta implementada (connect, discover, catalog).
DISCOVERY_CLOUDS = ("aws", "azure")
#: Nuvens com geração de código implementada (generate, run, validate). Azure entra na M2.
GENERATION_CLOUDS = ("aws",)
#: Nuvens em testes: funcionam, mas ainda não são suportadas para uso com clientes (aviso na CLI).
EXPERIMENTAL_CLOUDS = ("azure", "gcp")
#: Nome antigo de GENERATION_CLOUDS (nuvens com ``CloudRules``).
SUPPORTED_CLOUDS = GENERATION_CLOUDS


@dataclass(frozen=True)
class TerraformProvider:
    """Como o código gerado declara e valida o provider desta nuvem."""

    local_name: str  # nome em required_providers (aws, azurerm, google)
    source: str
    version: str
    providers_tf: str  # bloco provider; usa var.region
    backend_tf: str  # exemplo de backend remoto comentado; aceita {key} e {region}
    tflint_hcl: str  # .tflint.hcl com o plugin da nuvem


@dataclass(frozen=True)
class CloudRules:
    name: str
    display_name: str  # "AWS"
    type_prefix: str  # "aws_"; tirado dos nomes de variáveis geradas
    global_region: str  # região usada pelo contexto global
    region_description: str  # descrição da variável region
    terraform: TerraformProvider

    # ---- textos do README gerado
    scope_label: str  # "Conta", "Subscription", "Projeto"
    id_label: str  # cabeçalho da coluna de IDs ("ID na AWS")
    backend_hint: str  # "exemplo S3 com `use_lockfile`"
    files_example: str  # "`vpc.tf`, ..."
    diagrams_description: str  # linha de diagrams/ na tabela de arquivos

    # ---- seleção
    network_types: frozenset[str]  # tipos que são "a rede" (VPC, VNet, VPC network)
    order: tuple[str, ...]  # ordem dos tipos na seleção e nos arquivos
    network_field: str  # campo do raw com o ID da rede (filtro --vpc)
    network_of: Callable[[InventoryItem], str | None]
    import_id: Callable[[InventoryItem], str]
    name_hint: Callable[[InventoryItem, dict[str, str] | None], str | None]  # None = regra genérica
    derived: Callable[[list[InventoryItem], dict[str, str], NameRegistry], list[SelectionEntry]]
    derived_types: dict[int, list[tuple[str, str]]]

    # ---- pós-processamento
    computed_attributes: frozenset[str]
    service_files: dict[tuple[str, int], str]
    file_titles: dict[str, str]
    cidr_types: frozenset[str]
    attributes_as_blocks: dict[str, tuple[str, ...]]
    zone_pattern: Callable[[str], re.Pattern | None]  # zonas da região viram var.region + sufixo

    # ---- README e diagramas (a topologia de cada nuvem é desenhada por ela)
    mermaid: Callable[[list[SelectionEntry], dict[str, dict]], str | None]
    diagram_targets: Callable[[str, list[SelectionEntry], dict[str, dict]], list[tuple[str, Callable[[Path], None]]]]

    extra: dict[str, Any] = field(default_factory=dict)


def get_rules(cloud: str) -> CloudRules:
    if cloud not in SUPPORTED_CLOUDS:
        raise ValueError(f"nuvem não suportada: {cloud!r} (suportadas: {', '.join(SUPPORTED_CLOUDS)})")
    module = importlib.import_module(f"infrascribe.clouds.{cloud}.rules")
    return module.RULES

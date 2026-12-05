"""Nomes dos recursos no Terraform (decisão D-03).

Regra: tag ``Name`` normalizada em snake_case; sem tag, o nome do catálogo (quando não é o próprio
ID); sem nenhum dos dois, ``<tipo>_<fim do ID>``. Recursos padrão da AWS recebem nomes previsíveis
(``default``, ``default_a``...). Colisões dentro do mesmo tipo e contexto ganham sufixo ``_2``, ``_3``.
"""

from __future__ import annotations

import re
import unicodedata

from terraformizando.inventory.models import InventoryItem


def snake(value: str) -> str:
    text = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    text = re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_").lower()
    text = re.sub(r"_+", "_", text)
    if not text:
        return ""
    if text[0].isdigit():
        text = f"r_{text}"
    return text[:64].rstrip("_")


def short_id(identifier: str | None) -> str:
    if not identifier:
        return "sem_id"
    tail = identifier.rsplit("/", 1)[-1]
    tail = tail.split("-", 1)[1] if "-" in tail else tail
    return re.sub(r"[^a-z0-9]+", "_", tail[-8:].lower()).strip("_") or "sem_id"


def name_hint(item: InventoryItem, vpc_names: dict[str, str] | None = None) -> str:
    """Nome sugerido para o item, antes de resolver colisões."""
    raw = item.raw if isinstance(item.raw, dict) else {}
    tag_name = item.tags.get("Name") if item.tags else None
    if tag_name and snake(tag_name):
        return snake(tag_name)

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

    if item.name and item.name != item.id and snake(item.name):
        return snake(item.name)
    return f"{item.resource_type or 'recurso'}_{short_id(item.id)}"


class NameRegistry:
    """Garante nomes únicos por (contexto, tipo Terraform)."""

    def __init__(self) -> None:
        self._used: dict[tuple[str, str], set[str]] = {}

    def claim(self, context: str, tf_type: str, hint: str) -> str:
        used = self._used.setdefault((context, tf_type), set())
        name = hint or "recurso"
        candidate, n = name, 2
        while candidate in used:
            candidate = f"{name}_{n}"
            n += 1
        used.add(candidate)
        return candidate

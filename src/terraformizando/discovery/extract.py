"""Extração de itens e identificadores a partir das respostas da AWS."""

from __future__ import annotations

from typing import Any

from botocore.model import OperationModel
from jmespath.exceptions import JMESPathError
from jmespath.parser import ParsedResult

TOKEN_MEMBERS = {
    "NextToken",
    "nextToken",
    "Marker",
    "NextMarker",
    "IsTruncated",
    "ContinuationToken",
    "NextContinuationToken",
    "position",
    "NextPageToken",
}
TAG_KEYS = ("Tags", "TagList", "TagSet", "tags", "TagsList")
OWNER_KEYS = {"OwnerId", "AccountId", "RequesterId", "OwnerAccountId", "OwnerAccount", "AwsAccountId"}


def as_ctx(item: Any, parent_ctx: dict | None = None) -> dict:
    """Contexto de avaliação JMESPath: dicionário do item (+ ``_parent``)."""
    ctx = dict(item) if isinstance(item, dict) else {"_value": item}
    if parent_ctx is not None:
        ctx["_parent"] = parent_ctx
    return ctx


def search(expr: ParsedResult | None, data: Any) -> Any:
    if expr is None:
        return None
    try:
        return expr.search(data)
    except JMESPathError:
        return None


def as_str(value: Any) -> str | None:
    if value is None or value == "" or isinstance(value, (dict, list)):
        return None
    return str(value)


def normalize_tags(value: Any) -> dict[str, str]:
    if isinstance(value, dict):
        return {str(k): str(v) for k, v in value.items()}
    if isinstance(value, list):
        out: dict[str, str] = {}
        for tag in value:
            if not isinstance(tag, dict):
                continue
            key = tag.get("Key", tag.get("key"))
            if key is not None:
                out[str(key)] = str(tag.get("Value", tag.get("value", "")))
        return out
    return {}


def auto_tags(item: Any) -> dict[str, str]:
    if not isinstance(item, dict):
        return {}
    for key in TAG_KEYS:
        if key in item:
            return normalize_tags(item[key])
    return {}


def generic_identity(item: Any) -> tuple[str | None, str | None, str | None]:
    """Heurística de (id, arn, name) para itens sem entrada no catálogo."""
    if not isinstance(item, dict):
        value = as_str(item)
        arn = value if value and value.startswith("arn:") else None
        return value, arn, None

    arn = None
    for key, value in item.items():
        if key.lower().endswith("arn") and isinstance(value, str) and value.startswith("arn:"):
            arn = value
            break

    ident = None
    for key in ("Id", "id", "Name", "name"):
        if as_str(item.get(key)):
            ident = as_str(item[key])
            break
    if ident is None:
        for key, value in item.items():
            if key in OWNER_KEYS:
                continue
            if key.endswith(("Id", "Identifier", "Name")) and as_str(value):
                ident = as_str(value)
                break
    if ident is None:
        ident = arn

    name = as_str(item.get("Name") or item.get("name"))
    return ident, arn, name


def generic_items(op_model: OperationModel, page: dict) -> list[Any]:
    """Itens de uma página de resposta de uma operação sem entrada no catálogo.

    * membros do tipo lista no nível raiz viram itens;
    * sem listas, a resposta inteira (sem metadados) vira um único item de configuração.
    """
    shape = op_model.output_shape
    if shape is None:
        return []
    list_members = [
        name for name, member in shape.members.items() if member.type_name == "list" and name not in TOKEN_MEMBERS
    ]
    if list_members:
        items: list[Any] = []
        for member in list_members:
            items.extend(page.get(member) or [])
        return items
    data = {
        k: v
        for k, v in page.items()
        if k != "ResponseMetadata" and k not in TOKEN_MEMBERS and v not in (None, "", {}, [])
    }
    return [data] if data else []

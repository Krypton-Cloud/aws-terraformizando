"""Arquivos gerados antes do suporte a outras nuvens continuam abrindo (fase M0, passo 1)."""

from __future__ import annotations

from terraformizando.generate.selection import Selection
from terraformizando.inventory.models import DEFAULT_CLOUD, DiscoveryMeta

OLD_META = {
    "tool_version": "0.2.0",
    "started_at": "2026-12-05T17:05:30Z",
    "account_id": "123456789012",
    "account_alias": "exemplo",
    "caller_arn": "arn:aws:iam::123456789012:user/teste",
    "partition": "aws",
    "profile": "cliente",
    "profile_kind": "sso",
    "client_name": "Cliente",
    "operator_name": "Operador",
    "regions": ["us-east-1"],
}

OLD_SELECTION = {
    "created_at": "2026-12-05T17:10:00Z",
    "account_id": "123456789012",
    "account_alias": "exemplo",
    "partition": "aws",
    "client_name": "Cliente",
    "operator_name": "Operador",
    "profile": "cliente",
    "regions": ["us-east-1"],
    "entries": [
        {
            "key": "us-east-1:ec2:subnet:subnet-1",
            "context": "us-east-1",
            "service": "ec2",
            "terraform_type": "aws_subnet",
            "name": "app_a",
            "import_id": "subnet-1",
            "source_id": "subnet-1",
            "vpc_id": "vpc-1",
            "origin": "selected",
        }
    ],
}


def test_old_discovery_meta_is_read_with_new_names() -> None:
    meta = DiscoveryMeta.model_validate(OLD_META)
    assert (meta.cloud, meta.scope_id, meta.scope_alias) == (DEFAULT_CLOUD, "123456789012", "exemplo")
    assert meta.identity == "arn:aws:iam::123456789012:user/teste"
    dumped = meta.model_dump(mode="json")
    assert "scope_id" in dumped and "account_id" not in dumped
    assert DiscoveryMeta.model_validate(dumped) == meta


def test_old_selection_is_read_with_new_names() -> None:
    selection = Selection.model_validate(OLD_SELECTION)
    assert (selection.cloud, selection.scope_id, selection.scope_alias) == ("aws", "123456789012", "exemplo")
    assert selection.entries[0].network_id == "vpc-1"
    assert "vpc_id" not in selection.model_dump(mode="json")["entries"][0]
    assert Selection.model_validate(selection.model_dump(mode="json")) == selection

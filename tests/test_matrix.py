"""A matriz de cobertura (docs/10-cobertura.md) é gerada do catálogo e não pode ficar desatualizada."""

from __future__ import annotations

import inspect
from pathlib import Path

from typer.testing import CliRunner

from terraformizando.cli.app import app
from terraformizando.clouds.aws import rules as aws_rules
from terraformizando.clouds.aws.discovery.catalog import load_catalog
from terraformizando.clouds.aws.rules import DERIVED_TYPES
from terraformizando.inventory import matrix

DOC = Path(__file__).resolve().parents[1] / "docs" / "10-cobertura.md"


def test_doc_is_up_to_date() -> None:
    expected = matrix.render_markdown(load_catalog())
    assert DOC.read_text(encoding="utf-8") == expected, (
        "docs/10-cobertura.md desatualizado: rode `tfz catalog --markdown > docs/10-cobertura.md`"
    )


def test_every_catalog_entry_has_tier_and_terraform_type() -> None:
    for entry in load_catalog().entries:
        assert entry.tier in matrix.TIER_NAMES, entry.qualified_type
        assert entry.terraform_type, entry.qualified_type


def test_derived_types_are_really_created_by_selection() -> None:
    source = inspect.getsource(aws_rules)
    for derived in DERIVED_TYPES.values():
        for terraform_type, _ in derived:
            assert source.count(f'"{terraform_type}"') >= 2, terraform_type


def test_validated_types_exist_in_converted_tiers() -> None:
    rows = matrix.rows(load_catalog())
    converted = matrix.terraform_types([r for r in rows if r.tier in matrix.IMPLEMENTED_TIERS])
    assert converted >= matrix.REAL_ACCOUNT_VALIDATED


def test_catalog_command_offline() -> None:
    result = CliRunner().invoke(app, ["catalog", "--markdown"])
    assert result.exit_code == 0
    assert result.output.startswith("# 10 - Cobertura de serviços")

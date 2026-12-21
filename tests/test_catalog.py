import botocore.session
import pytest

from terraformizando.clouds.aws.discovery.catalog import load_catalog

CATALOG = load_catalog()
BOTOCORE = botocore.session.get_session()


@pytest.mark.parametrize("entry", CATALOG.entries, ids=lambda e: e.qualified_type)
def test_operation_exists_and_is_read_only(entry):
    from terraformizando.clouds.aws.policy import deny_reason

    model = BOTOCORE.get_service_model(entry.service)
    assert entry.operation in model.operation_names
    assert deny_reason(entry.service, entry.operation) is None


@pytest.mark.parametrize("entry", CATALOG.entries, ids=lambda e: e.qualified_type)
def test_required_params_are_provided(entry):
    model = BOTOCORE.get_service_model(entry.service).operation_model(entry.operation)
    required = set(model.input_shape.required_members) if model.input_shape else set()
    provided = set(entry.params) | set(entry.parent.params if entry.parent else {})
    assert required <= provided, f"faltam parâmetros: {required - provided}"


def test_every_tier_has_entries():
    assert {e.tier for e in CATALOG.entries} >= set(range(1, 9))


def test_terraform_types_look_valid():
    for entry in CATALOG.entries:
        if entry.terraform_type:
            assert entry.terraform_type.startswith("aws_")

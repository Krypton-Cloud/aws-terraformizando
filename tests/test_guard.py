import pytest
from botocore.stub import Stubber

from terraformizando.clouds.aws.guard import ReadOnlyViolation


def test_guard_blocks_write_before_sending(client_factory):
    ec2 = client_factory("ec2", "us-east-1")
    with Stubber(ec2), pytest.raises(ReadOnlyViolation):
        ec2.delete_vpc(VpcId="vpc-123")


def test_guard_blocks_secret_read(client_factory):
    sm = client_factory("secretsmanager", "us-east-1")
    with Stubber(sm), pytest.raises(ReadOnlyViolation):
        sm.get_secret_value(SecretId="x")


def test_guard_allows_read(client_factory):
    ec2 = client_factory("ec2", "us-east-1")
    with Stubber(ec2) as stub:
        stub.add_response("describe_vpcs", {"Vpcs": []})
        assert ec2.describe_vpcs()["Vpcs"] == []


def test_every_write_operation_of_every_catalog_service_is_blocked(fake_session):
    """Varre os modelos do botocore: nenhuma operação de escrita passa pela política."""
    from terraformizando.clouds.aws.discovery.catalog import load_catalog
    from terraformizando.clouds.aws.policy import deny_reason, is_read_verb

    for service in load_catalog().services:
        model = fake_session._session.get_service_model(service)
        for op in model.operation_names:
            if not is_read_verb(op):
                assert deny_reason(service, op), f"{service}:{op} deveria ser bloqueada"

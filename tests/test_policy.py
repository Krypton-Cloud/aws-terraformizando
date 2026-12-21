import pytest

from terraformizando.clouds.aws.policy import deny_reason, discovery_skip_reason, service_skip_reason


@pytest.mark.parametrize(
    "service,operation",
    [
        ("ec2", "DeleteVpc"),
        ("ec2", "CreateVpc"),
        ("s3", "PutObject"),
        ("iam", "AttachRolePolicy"),
        ("ec2", "ModifyInstanceAttribute"),
        ("secretsmanager", "GetSecretValue"),
        ("secretsmanager", "BatchGetSecretValue"),
        ("ssm", "GetParameter"),
        ("ssm", "GetParametersByPath"),
        ("s3", "GetObject"),
        ("ecr", "GetAuthorizationToken"),
        ("ecr", "GetLoginPassword"),
        ("sts", "GetSessionToken"),
        ("sts", "AssumeRole"),
        ("cloudwatch", "GetMetricData"),
        ("ce", "GetCostAndUsage"),
        ("config", "DescribeConfigRules"),
        ("resource-explorer-2", "ListResources"),
        ("cloudcontrol", "ListResources"),
        ("budgets", "DescribeBudgets"),
        ("account", "GetContactInformation"),
    ],
)
def test_denied(service, operation):
    assert deny_reason(service, operation)


@pytest.mark.parametrize(
    "service,operation",
    [
        ("ec2", "DescribeVpcs"),
        ("secretsmanager", "ListSecrets"),
        ("ssm", "DescribeParameters"),
        ("iam", "GetAccountPasswordPolicy"),
        ("iam", "ListRoles"),
        ("sts", "GetCallerIdentity"),
        ("s3", "ListBuckets"),
        ("s3", "GetBucketLocation"),
        ("resourcegroupstaggingapi", "GetResources"),
    ],
)
def test_allowed(service, operation):
    assert deny_reason(service, operation) is None


@pytest.mark.parametrize(
    "service,operation",
    [
        ("ec2", "DescribeInstanceTypes"),
        ("ec2", "DescribeSpotPriceHistory"),
        ("ec2", "DescribeReservedInstancesOfferings"),
        ("rds", "DescribeDBEngineVersions"),
        ("ec2", "DescribeVpcEndpointServices"),
        ("ec2", "DescribeRegions"),
    ],
)
def test_reference_data_skipped(service, operation):
    assert discovery_skip_reason(service, operation)


def test_relevant_operations_not_skipped():
    for op in ("DescribeVpcs", "DescribeSubnets", "DescribeSecurityGroups", "DescribeInstances"):
        assert discovery_skip_reason("ec2", op) is None
    assert discovery_skip_reason("sns", "ListPlatformApplications") is None


@pytest.mark.parametrize("service", ["sts", "sso", "bedrock-runtime", "rds-data", "budgets", "pricing"])
def test_services_skipped(service):
    assert service_skip_reason(service)


@pytest.mark.parametrize("service", ["ec2", "s3", "iam", "lambda", "bedrock-agentcore-control"])
def test_services_scanned(service):
    assert service_skip_reason(service) is None


def test_reference_and_override_operations_exist_in_botocore():
    import botocore.session

    from terraformizando.clouds.aws.policy import GENERIC_PARAM_OVERRIDES, REFERENCE_OPERATIONS

    session = botocore.session.get_session()
    for service, operation in REFERENCE_OPERATIONS:
        assert operation in session.get_service_model(service).operation_names, (service, operation)
    for (service, operation), params in GENERIC_PARAM_OVERRIDES.items():
        members = session.get_service_model(service).operation_model(operation).input_shape.members
        assert set(params) <= set(members), (service, operation)


def test_public_aws_arns_detected():
    from terraformizando.clouds.aws.discovery.engine import is_public_aws_arn

    assert is_public_aws_arn("arn:aws:bedrock:us-east-1::foundation-model/x")
    assert is_public_aws_arn("arn:aws:ram::aws:permission/AWSRAMDefaultPermission")
    assert not is_public_aws_arn("arn:aws:iam::123456789012:role/app")
    assert not is_public_aws_arn("arn:aws:s3:::bucket")  # S3: conta vazia, mas recurso do cliente
    assert not is_public_aws_arn(None)
    assert not is_public_aws_arn("arn:aws:route53:::hostedzone/Z1")

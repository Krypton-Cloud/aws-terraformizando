from terraformizando.clouds.aws.discovery.catalog import load_catalog
from terraformizando.clouds.aws.discovery.engine import DiscoveryEngine
from terraformizando.clouds.aws.policy import deny_reason
from terraformizando.inventory.coverage import classify, summarize
from terraformizando.inventory.models import (
    CallOutcome,
    DiscoveryMeta,
    DiscoveryResult,
    ItemSource,
    ItemStatus,
)

from .fakes import FakeAccount

ACCOUNT = "123456789012"
VPC_ARN = f"arn:aws:ec2:us-east-1:{ACCOUNT}:vpc/vpc-default"


def _account():
    return FakeAccount(
        data={
            ("ec2", "us-east-1"): {
                "DescribeVpcs": {
                    "Vpcs": [
                        {"VpcId": "vpc-default", "IsDefault": True},
                        {"VpcId": "vpc-app", "IsDefault": False, "Tags": [{"Key": "Name", "Value": "app"}]},
                    ]
                },
                "DescribeSecurityGroups": {"SecurityGroups": [{"GroupId": "sg-1", "GroupName": "default"}]},
                "GetSerialConsoleAccessStatus": {"SerialConsoleAccessEnabled": False},
            },
            ("s3", "us-east-1"): {
                "ListBuckets": {
                    "Buckets": [
                        {"Name": "logs-sa", "BucketRegion": "sa-east-1"},
                        {"Name": "site-us", "BucketRegion": "us-east-1"},
                        {"Name": "old-eu", "BucketRegion": "eu-west-1"},
                    ]
                }
            },
            ("iam", "us-east-1"): {
                "ListRoles": {
                    "Roles": [
                        {"RoleName": "app", "Path": "/", "Arn": f"arn:aws:iam::{ACCOUNT}:role/app"},
                        {
                            "RoleName": "AWSServiceRoleForSupport",
                            "Path": "/aws-service-role/support.amazonaws.com/",
                            "Arn": f"arn:aws:iam::{ACCOUNT}:role/aws-service-role/AWSServiceRoleForSupport",
                        },
                    ]
                },
                "ListAttachedRolePolicies": lambda p: (
                    {"AttachedPolicies": [{"PolicyName": "ro", "PolicyArn": "arn:aws:iam::aws:policy/ReadOnlyAccess"}]}
                    if p["RoleName"] == "app"
                    else {"AttachedPolicies": []}
                ),
            },
            ("elbv2", "us-east-1"): {
                "DescribeLoadBalancers": {
                    "LoadBalancers": [
                        {"LoadBalancerArn": "arn:aws:elasticloadbalancing:lb/1", "LoadBalancerName": "lb"}
                    ]
                },
                "DescribeListeners": lambda p: {"Listeners": [{"ListenerArn": p["LoadBalancerArn"] + "/listener/1"}]},
            },
            ("resourcegroupstaggingapi", "us-east-1"): {
                "GetResources": {
                    "ResourceTagMappingList": [
                        {"ResourceARN": VPC_ARN, "Tags": []},
                        {"ResourceARN": f"arn:aws:kinesis:us-east-1:{ACCOUNT}:stream/x", "Tags": []},
                    ]
                }
            },
        },
        errors={("sqs", "*"): {"ListQueues": "AccessDenied"}},
    )


def _run(account, regions=("us-east-1", "sa-east-1")):
    engine = DiscoveryEngine(
        catalog=load_catalog(),
        client_factory=account.factory,
        account_id=ACCOUNT,
        partition="aws",
        regions=list(regions),
        available_services=["ec2", "s3", "iam", "elbv2", "sqs", "sts", "resourcegroupstaggingapi"],
        max_workers=2,
    )
    engine.run()
    return engine


def _by(engine, **filters):
    return [i for i in engine.items if all(getattr(i, k) == v for k, v in filters.items())]


def test_never_calls_denied_operations():
    account = _account()
    _run(account)
    assert account.log
    for service, _region, operation, _params in account.log:
        assert deny_reason(service, operation) is None, f"{service}:{operation}"


def test_global_first_then_regions_in_order():
    account = _account()
    _run(account)
    contexts = []
    for service, region, _op, _p in account.log:
        ctx = "global" if service in ("iam",) or (service == "s3" and _op == "ListBuckets") else region
        if not contexts or contexts[-1] != ctx:
            contexts.append(ctx)
    assert contexts[0] == "global"
    assert contexts.index("us-east-1") < contexts.index("sa-east-1")


def test_s3_buckets_assigned_to_bucket_region():
    engine = _run(_account())
    buckets = {i.id: i for i in _by(engine, service="s3", resource_type="bucket")}
    assert buckets["logs-sa"].context == "sa-east-1"
    assert buckets["site-us"].context == "us-east-1"
    assert buckets["old-eu"].status is ItemStatus.OUT_OF_SCOPE
    # ListBuckets só é chamado uma vez (global), nunca por região
    assert len([1 for i in engine.items if i.service == "s3"]) == 3


def test_aws_managed_resources_kept_and_mapped_to_default_types():
    engine = _run(_account())
    vpcs = {i.id: i for i in _by(engine, resource_type="vpc", context="us-east-1")}
    assert vpcs["vpc-default"].aws_managed and vpcs["vpc-default"].terraform_type == "aws_default_vpc"
    assert vpcs["vpc-app"].terraform_type == "aws_vpc" and vpcs["vpc-app"].name == "app"
    sg = _by(engine, resource_type="security_group", context="us-east-1")[0]
    assert sg.terraform_type == "aws_default_security_group"
    slr = [i for i in _by(engine, resource_type="role") if i.aws_managed][0]
    assert slr.terraform_type == "aws_iam_service_linked_role"


def test_global_resources_are_not_duplicated_per_region():
    engine = _run(_account())
    roles = _by(engine, resource_type="role")
    assert len(roles) == 2 and all(r.context == "global" for r in roles)


def test_dependent_listings():
    engine = _run(_account())
    attachments = _by(engine, resource_type="role_policy_attachment")
    assert [a.id for a in attachments] == ["app/arn:aws:iam::aws:policy/ReadOnlyAccess"]
    listeners = _by(engine, resource_type="listener")
    assert listeners and listeners[0].parent_key == "arn:aws:elasticloadbalancing:lb/1"


def test_tagging_crosscheck_adds_only_unknown_arns():
    engine = _run(_account())
    tagged = _by(engine, source=ItemSource.TAGGING_API)
    assert [i.arn for i in tagged] == [f"arn:aws:kinesis:us-east-1:{ACCOUNT}:stream/x"]


def test_generic_singleton_is_unclassified_item():
    engine = _run(_account())
    generic = _by(engine, service="ec2", operation="GetSerialConsoleAccessStatus")
    assert len(generic) == 1 and generic[0].source is ItemSource.GENERIC


def test_no_permission_recorded():
    engine = _run(_account())
    denied = [c for c in engine.calls if c.outcome is CallOutcome.NO_PERMISSION]
    assert {(c.service, c.operation) for c in denied} == {("sqs", "ListQueues")}
    assert {c.context for c in denied} == {"us-east-1", "sa-east-1"}


def test_skipped_services_reported():
    engine = _run(_account())
    assert {s.service for s in engine.skipped_services} >= {"sts", "resourcegroupstaggingapi"}


def test_coverage_statuses():
    engine = _run(_account())
    result = DiscoveryResult(
        meta=DiscoveryMeta(
            tool_version="t",
            started_at="2026-11-09T00:00:00Z",
            scope_id=ACCOUNT,
            scope_alias=None,
            identity="arn",
            partition="aws",
            profile="p",
            profile_kind="sso",
            client_name="c",
            operator_name="o",
            regions=["us-east-1", "sa-east-1"],
        ),
        items=engine.items,
        calls=engine.calls,
    )
    for item in result.items:
        classify(item, frozenset({1}))
    vpc = [i for i in result.items if i.resource_type == "vpc"][0]
    role = [i for i in result.items if i.resource_type == "role"][0]
    tagged = [i for i in result.items if i.source is ItemSource.TAGGING_API][0]
    assert vpc.status is ItemStatus.CONVERTIBLE
    assert role.status is ItemStatus.NOT_CONVERTIBLE and "Tier 3" in role.reason
    assert tagged.status is ItemStatus.UNCLASSIFIED
    cov = summarize(result)
    assert cov.totals[ItemStatus.OUT_OF_SCOPE] == 1
    assert cov.no_permission


def test_unavailable_endpoint_stops_remaining_operations_of_service():
    from botocore.exceptions import EndpointConnectionError

    account = _account()
    account.errors[("sqs", "sa-east-1")] = {"ListQueues": EndpointConnectionError(endpoint_url="https://x")}
    engine = _run(account)
    sqs_sa = [op for svc, region, op, _ in account.log if svc == "sqs" and region == "sa-east-1"]
    assert sqs_sa == ["ListQueues"]
    assert any(
        r.service == "sqs" and r.context == "sa-east-1" and r.outcome is CallOutcome.NOT_AVAILABLE for r in engine.calls
    )
    assert ("sa-east-1", "sqs") in engine.service_seconds


def test_binary_fields_never_break_serialization():
    account = _account()
    account.data[("ec2", "us-east-1")]["DescribeVpcs"]["Vpcs"][1]["Blob"] = b"\xff\xfe\x00"
    engine = _run(account, regions=("us-east-1",))
    vpc = next(i for i in engine.items if i.id == "vpc-app")
    assert vpc.raw["Blob"] == "<binário: 3 bytes>"
    result = DiscoveryResult(meta=_meta(), items=engine.items, calls=engine.calls)
    assert "<binário: 3 bytes>" in result.model_dump_json()


def _meta():
    return DiscoveryMeta(
        tool_version="t",
        started_at="2026-11-09T00:00:00Z",
        scope_id=ACCOUNT,
        scope_alias=None,
        identity="arn",
        partition="aws",
        profile="p",
        profile_kind="sso",
        client_name="c",
        operator_name="o",
        regions=["us-east-1"],
    )

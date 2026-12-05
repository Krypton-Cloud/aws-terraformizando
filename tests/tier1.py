"""Inventário de exemplo do Tier 1 (rede), com IDs fictícios."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from terraformizando.inventory.coverage import classify_all
from terraformizando.inventory.models import DiscoveryMeta, DiscoveryResult, InventoryItem, ItemSource

FIXTURES = Path(__file__).parent / "fixtures"
ACCOUNT = "123456789012"
REGION = "us-east-1"


def item(resource_type, terraform_type, id_, raw, tags=None, managed=False, name=None, context=REGION):
    return InventoryItem(
        key=f"arn:aws:ec2:{context}:{ACCOUNT}:{resource_type}/{id_}",
        service="ec2",
        operation="Describe",
        context=context,
        source=ItemSource.CATALOG,
        resource_type=resource_type,
        terraform_type=terraform_type,
        tier=1,
        id=id_,
        name=name or (tags or {}).get("Name") or id_,
        tags=tags or {},
        aws_managed=managed,
        raw=raw,
    )


def discovery() -> DiscoveryResult:
    vpc = "vpc-0aaa1111"
    items = [
        item(
            "vpc",
            "aws_vpc",
            vpc,
            {"VpcId": vpc, "CidrBlock": "10.0.0.0/16", "DhcpOptionsId": "dopt-0123"},
            {"Name": "prod"},
        ),
        item("dhcp_options", "aws_vpc_dhcp_options", "dopt-0123", {"DhcpOptionsId": "dopt-0123"}),
        item(
            "subnet",
            "aws_subnet",
            "subnet-0bbb2222",
            {"SubnetId": "subnet-0bbb2222", "VpcId": vpc, "CidrBlock": "10.0.1.0/24", "AvailabilityZone": "us-east-1a"},
            {"Name": "prod-public-a"},
        ),
        item(
            "internet_gateway",
            "aws_internet_gateway",
            "igw-0ccc3333",
            {"InternetGatewayId": "igw-0ccc3333", "Attachments": [{"VpcId": vpc, "State": "available"}]},
            {"Name": "prod-igw"},
        ),
        item(
            "route_table",
            "aws_route_table",
            "rtb-0ddd4444",
            {
                "RouteTableId": "rtb-0ddd4444",
                "VpcId": vpc,
                "Routes": [{"GatewayId": "local"}, {"GatewayId": "igw-0ccc3333", "DestinationCidrBlock": "0.0.0.0/0"}],
                "Associations": [
                    {
                        "Main": False,
                        "SubnetId": "subnet-0bbb2222",
                        "RouteTableAssociationId": "rtbassoc-1",
                        "AssociationState": {"State": "associated"},
                    },
                ],
            },
            {"Name": "prod-public"},
        ),
        item(
            "security_group",
            "aws_security_group",
            "sg-0eee5555",
            {
                "GroupId": "sg-0eee5555",
                "GroupName": "web",
                "VpcId": vpc,
                "IpPermissions": [{"UserIdGroupPairs": [{"GroupId": "sg-0fff6666"}]}],
            },
            name="web",
        ),
        item(
            "security_group",
            "aws_security_group",
            "sg-0fff6666",
            {
                "GroupId": "sg-0fff6666",
                "GroupName": "app",
                "VpcId": vpc,
                "IpPermissions": [{"UserIdGroupPairs": [{"GroupId": "sg-0eee5555"}]}],
            },
            name="app",
        ),
        item(
            "security_group",
            "aws_default_security_group",
            "sg-0def0000",
            {"GroupId": "sg-0def0000", "GroupName": "default", "VpcId": vpc},
            managed=True,
            name="default",
        ),
        item(
            "managed_prefix_list",
            "aws_ec2_managed_prefix_list",
            "pl-02cd2c6b",
            {"PrefixListId": "pl-02cd2c6b", "OwnerId": "AWS"},
            managed=True,
        ),
    ]
    result = DiscoveryResult(
        meta=DiscoveryMeta(
            tool_version="test",
            started_at=datetime(2026, 12, 5, tzinfo=UTC),
            account_id=ACCOUNT,
            account_alias="exemplo",
            caller_arn=f"arn:aws:iam::{ACCOUNT}:user/teste",
            partition="aws",
            profile="exemplo",
            profile_kind="sso",
            client_name="Cliente Exemplo",
            operator_name="Operador",
            regions=[REGION],
        ),
        items=items,
    )
    classify_all(result, frozenset({1}))
    return result

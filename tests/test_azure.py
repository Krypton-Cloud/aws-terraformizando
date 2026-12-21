"""Camada do Azure (M1): trava de leitura, cliente do ARM, login/escopo e descoberta pelo Resource Graph."""

from __future__ import annotations

import pytest

from infrascribe.clouds.azure import auth, guard
from infrascribe.clouds.azure.catalog import load_catalog
from infrascribe.clouds.azure.discovery import run_discovery, to_item
from infrascribe.clouds.azure.http import ArmClient, ArmError
from infrascribe.clouds.azure.sanitize import REDACTED, sanitize
from infrascribe.errors import AuthError, ReadOnlyViolation, ScopeMismatchError
from infrascribe.inventory.models import ItemSource, ItemStatus
from tests.azure_fakes import FakeCredential, FakeTransport

SUB = "00000000-0000-0000-0000-000000000001"
ARM = "https://management.azure.com"


# ---------------------------------------------------------------- trava de somente leitura


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/subscriptions"),
        ("GET", f"/subscriptions/{SUB}/locations"),
        ("HEAD", f"/subscriptions/{SUB}/resourcegroups/rg"),
        ("POST", "/providers/Microsoft.ResourceGraph/resources"),
    ],
)
def test_guard_allows_reads(method, path):
    assert guard.deny_reason(method, f"{ARM}{path}?api-version=x") is None


@pytest.mark.parametrize(
    ("method", "url"),
    [
        ("PUT", f"{ARM}/subscriptions/{SUB}/resourcegroups/rg"),
        ("PATCH", f"{ARM}/subscriptions/{SUB}/resourcegroups/rg"),
        ("DELETE", f"{ARM}/subscriptions/{SUB}/resourcegroups/rg"),
        ("POST", f"{ARM}/subscriptions/{SUB}/resourceGroups/rg/providers/Microsoft.Storage/storageAccounts/s/listKeys"),
        (
            "POST",
            f"{ARM}/subscriptions/{SUB}/resourceGroups/rg/providers/Microsoft.Web/sites/app/config/appsettings/list",
        ),
        ("GET", "https://graph.microsoft.com/v1.0/users"),
        ("GET", "http://management.azure.com/subscriptions"),
    ],
)
def test_guard_blocks_writes_actions_and_other_hosts(method, url):
    assert guard.deny_reason(method, url)


def test_blocked_request_never_gets_a_token_nor_reaches_the_network():
    transport = FakeTransport(lambda *_: (200, {}))
    credential = FakeCredential()
    client = ArmClient(credential, transport=transport)
    from azure.core.rest import HttpRequest

    with pytest.raises(ReadOnlyViolation):
        client._send(HttpRequest("PUT", "/subscriptions/x/resourcegroups/rg"))  # noqa: SLF001
    with pytest.raises(ReadOnlyViolation):
        client._send(HttpRequest("POST", "/subscriptions/x/providers/Microsoft.Storage/listKeys"))  # noqa: SLF001
    assert transport.requests == []
    assert credential.calls == 0


# ---------------------------------------------------------------- cliente do ARM


def test_get_all_follows_next_link():
    def handler(method, url, body):
        if "page=2" in url:
            return 200, {"value": [{"n": 2}]}
        return 200, {"value": [{"n": 1}], "nextLink": f"{ARM}/subscriptions?api-version=x&page=2"}

    client = ArmClient(FakeCredential(), transport=FakeTransport(handler))
    assert [r["n"] for r in client.get_all("/subscriptions", "x")] == [1, 2]


def test_resource_graph_paginates_with_skip_token():
    transport = FakeTransport(
        lambda m, u, body: (
            (200, {"data": [{"id": "b"}]})
            if body["options"].get("$skipToken")
            else (200, {"data": [{"id": "a"}], "$skipToken": "t1"})
        )
    )
    client = ArmClient(FakeCredential(), transport=transport)
    pages = list(client.resource_graph(SUB, "resources", "x"))
    assert pages == [[{"id": "a"}], [{"id": "b"}]]
    first = transport.requests[0][2]
    assert first["subscriptions"] == [SUB] and first["options"]["$top"] == 1000


def test_arm_errors_are_mapped():
    client = ArmClient(
        FakeCredential(),
        transport=FakeTransport(lambda *_: (403, {"error": {"code": "AuthorizationFailed", "message": "sem Reader"}})),
    )
    with pytest.raises(ArmError) as exc:
        client.get("/subscriptions", "x")
    assert exc.value.no_permission and exc.value.code == "AuthorizationFailed"


# ---------------------------------------------------------------- login e escopo


def _subs_handler(method, url, body):
    return 200, {
        "value": [
            {"subscriptionId": SUB, "displayName": "Produção", "tenantId": "tenant-1", "state": "Enabled"},
            {"subscriptionId": "sub-off", "displayName": "Antiga", "tenantId": "tenant-1", "state": "Disabled"},
        ]
    }


def _session():
    credential = FakeCredential()
    return auth.login(credential=credential, client=ArmClient(credential, transport=FakeTransport(_subs_handler)))


def test_login_reads_identity_from_token():
    session = _session()
    assert session.identity == "operador@exemplo.com (tenant tenant-1)"
    assert session.tenant_id == "tenant-1" and session.auth_method == "az-cli"


def test_login_without_az_session_asks_for_az_login():
    from azure.identity import CredentialUnavailableError

    class NoSession:
        def get_token(self, *a, **k):
            raise CredentialUnavailableError("Please run 'az login' to set up an account")

    with pytest.raises(auth.AzureLoginRequiredError, match="az login --use-device-code --tenant t9"):
        auth.login("t9", credential=NoSession(), client=object())


def test_connect_validates_subscription():
    session = _session()
    conn = auth.connect(session, SUB.upper())
    assert conn.scope_id == SUB and conn.scope_alias == "Produção"
    with pytest.raises(ScopeMismatchError):
        auth.connect(session, SUB, expected_subscription_id="outra")
    with pytest.raises(AuthError, match="não encontrada"):
        auth.connect(session, "inexistente")
    with pytest.raises(AuthError, match="Disabled"):
        auth.connect(session, "sub-off")


def test_list_regions_keeps_physical_only():
    def handler(method, url, body):
        return 200, {
            "value": [
                {"name": "brazilsouth", "metadata": {"regionType": "Physical"}},
                {"name": "eastus", "metadata": {"regionType": "Physical"}},
                {"name": "brazil", "metadata": {"regionType": "Logical"}},
            ]
        }

    credential = FakeCredential()
    conn = auth.Connection(
        subscription=auth.Subscription(SUB, "Produção", "tenant-1", "Enabled"),
        identity="x",
        auth_method="az-cli",
        client=ArmClient(credential, transport=FakeTransport(handler)),
    )
    assert auth.list_regions(conn) == ["brazilsouth", "eastus"]


# ---------------------------------------------------------------- descoberta


def _rid(rg: str, provider: str, name: str) -> str:
    return f"/subscriptions/{SUB}/resourceGroups/{rg}/providers/{provider}/{name}"


RESOURCE_GROUPS = [
    {
        "id": f"/subscriptions/{SUB}/resourceGroups/rg-app",
        "name": "rg-app",
        "location": "brazilsouth",
        "type": "microsoft.resources/subscriptions/resourcegroups",
    },
    {
        "id": f"/subscriptions/{SUB}/resourceGroups/NetworkWatcherRG",
        "name": "NetworkWatcherRG",
        "location": "brazilsouth",
        "type": "microsoft.resources/subscriptions/resourcegroups",
    },
]
RESOURCES = [
    {
        "id": _rid("rg-app", "Microsoft.Network/virtualNetworks", "vnet-app"),
        "name": "vnet-app",
        "type": "microsoft.network/virtualnetworks",
        "location": "brazilsouth",
        "tags": {"env": "prod"},
        "properties": {"addressSpace": {"addressPrefixes": ["10.0.0.0/16"]}},
    },
    {
        "id": _rid("NetworkWatcherRG", "Microsoft.Network/networkWatchers", "NetworkWatcher_brazilsouth"),
        "name": "NetworkWatcher_brazilsouth",
        "type": "microsoft.network/networkwatchers",
        "location": "brazilsouth",
    },
    {
        "id": _rid("rg-app", "Microsoft.Network/virtualNetworks", "vnet-us"),
        "name": "vnet-us",
        "type": "microsoft.network/virtualnetworks",
        "location": "eastus",
    },
    {
        "id": _rid("rg-app", "Microsoft.Network/dnszones", "exemplo.com"),
        "name": "exemplo.com",
        "type": "microsoft.network/dnszones",
        "location": "global",
    },
    {
        "id": _rid("rg-app", "Microsoft.Insights/components", "appi"),
        "name": "appi",
        "type": "microsoft.insights/components",
        "location": "brazilsouth",
        "properties": {
            "ConnectionString": "InstrumentationKey=abc;IngestionEndpoint=x",
            "InstrumentationKey": "abc",
            "ApplicationId": "appi",
        },
    },
    {
        "id": _rid("rg-app", "Microsoft.Foo/bars", "b1"),
        "name": "b1",
        "type": "microsoft.foo/bars",
        "location": "brazilsouth",
    },
]


def _discovery_handler(method, url, body):
    assert method == "POST"
    data = RESOURCE_GROUPS if body["query"].startswith("resourcecontainers") else RESOURCES
    return 200, {"data": data}


def _conn(handler):
    credential = FakeCredential()
    return auth.Connection(
        subscription=auth.Subscription(SUB, "Produção", "tenant-1", "Enabled"),
        identity="operador@exemplo.com",
        auth_method="az-cli",
        client=ArmClient(credential, transport=FakeTransport(handler)),
    )


def test_discovery_lists_everything_with_contexts_and_status():
    result = run_discovery(_conn(_discovery_handler), regions=["brazilsouth"], client_name="C", operator_name="O")
    by_name = {i.name: i for i in result.items}
    assert result.meta.cloud == "azure" and result.meta.scope_id == SUB and result.meta.implemented_tiers == []
    # Resource groups e recursos globais no contexto global (A-33)
    assert by_name["rg-app"].context == "global" and by_name["rg-app"].terraform_type == "azurerm_resource_group"
    assert by_name["exemplo.com"].context == "global"
    # Criados pelo Azure
    assert by_name["NetworkWatcherRG"].aws_managed and by_name["NetworkWatcher_brazilsouth"].aws_managed
    assert not by_name["rg-app"].aws_managed
    # Região escolhida: identificado, conversor ainda pendente (M2)
    vnet = by_name["vnet-app"]
    assert vnet.context == "brazilsouth" and vnet.status is ItemStatus.NOT_CONVERTIBLE
    assert vnet.reason == "Conversor previsto no Tier 1" and vnet.tags == {"env": "prod"}
    # Região não escolhida
    assert by_name["vnet-us"].status is ItemStatus.OUT_OF_SCOPE
    # Tipo fora do catálogo
    assert by_name["b1"].source is ItemSource.GENERIC and by_name["b1"].status is ItemStatus.UNCLASSIFIED
    assert "foo/bars" in by_name["b1"].reason
    # Segredos não vão para o disco
    props = by_name["appi"].raw["properties"]
    assert props["ConnectionString"] == REDACTED and props["InstrumentationKey"] == REDACTED
    assert props["ApplicationId"] == "appi"
    assert {c.operation for c in result.calls} == {"resources", "resourcecontainers"}


def test_discovery_without_permission_is_reported_not_fatal():
    result = run_discovery(
        _conn(lambda *_: (403, {"error": {"code": "AuthorizationFailed", "message": "x"}})),
        regions=["brazilsouth"],
        client_name="C",
        operator_name="O",
    )
    assert result.items == []
    assert all(c.outcome.value == "no_permission" for c in result.calls)


def test_to_item_master_database_is_managed():
    item = to_item(
        {
            "id": _rid("rg", "Microsoft.Sql/servers", "s/databases/master"),
            "name": "master",
            "type": "microsoft.sql/servers/databases",
            "location": "brazilsouth",
        },
        {"brazilsouth"},
        load_catalog(),
    )
    assert item.aws_managed and item.terraform_type == "azurerm_mssql_database"


def test_attached_disk_is_not_azure_managed():
    vm = _rid("rg", "Microsoft.Compute/virtualMachines", "vm1")
    item = to_item(
        {
            "id": _rid("rg", "Microsoft.Compute/disks", "data1"),
            "name": "data1",
            "type": "microsoft.compute/disks",
            "location": "brazilsouth",
            "managedBy": vm,
        },
        {"brazilsouth"},
        load_catalog(),
    )
    assert not item.aws_managed


def test_sanitize_keeps_ids_and_urls():
    data = {
        "keyVaultSecretId": "https://kv/secrets/x",
        "secretUrl": "https://x?sig=1",
        "adminPassword": "p",
        "appSettings": [{"name": "DB", "value": "segredo"}],
        "tokenExpiryTime": "2026",
    }
    out = sanitize(data)
    assert out["keyVaultSecretId"] == "https://kv/secrets/x" and out["tokenExpiryTime"] == "2026"
    assert out["secretUrl"] == REDACTED and out["adminPassword"] == REDACTED
    assert out["appSettings"] == [{"name": "DB", "value": REDACTED}]


def test_catalog_is_consistent():
    catalog = load_catalog()
    assert all(e.terraform_type is None or e.terraform_type.startswith("azurerm_") for e in catalog.values())
    assert all(1 <= e.tier <= 8 for e in catalog.values())
    assert catalog["microsoft.resources/subscriptions/resourcegroups"].scope == "global"


# ---------------------------------------------------------------- CLI de ponta a ponta


def test_cli_discover_azure_end_to_end(monkeypatch, tmp_path):
    from typer.testing import CliRunner

    from infrascribe.cli import app as cli

    def handler(method, url, body):
        if url.startswith(f"{ARM}/subscriptions?"):
            return _subs_handler(method, url, body)
        if "/locations" in url:
            return 200, {"value": [{"name": "brazilsouth", "metadata": {"regionType": "Physical"}}]}
        return _discovery_handler(method, url, body)

    transport = FakeTransport(handler)
    credential = FakeCredential()
    real_login = auth.login
    monkeypatch.setattr(
        auth,
        "login",
        lambda tenant_id=None, device_code=False, **_: real_login(
            tenant_id, credential=credential, client=ArmClient(credential, transport=transport)
        ),
    )
    result = CliRunner().invoke(
        cli.app,
        [
            "discover",
            "--cloud",
            "azure",
            "--non-interactive",
            "--subscription-id",
            SUB,
            "--regions",
            "brazilsouth",
            "--client-name",
            "Cliente",
            "--operator-name",
            "Op",
            "--output-dir",
            str(tmp_path),
        ],
        env={"COLUMNS": "250"},
    )
    assert result.exit_code == 0, result.output
    assert "Subscription" in result.output and "Produção" in result.output
    report = next(tmp_path.rglob("coverage-report.md")).read_text()
    assert "**Nuvem:** Azure" in report and "Gerenciado pelo Azure" in report
    # Só leitura: GETs e o POST do Resource Graph
    assert {m for m, *_ in transport.requests} <= {"GET", "POST"}
    assert all("resourcegraph" in u.lower() for m, u, _ in transport.requests if m == "POST")

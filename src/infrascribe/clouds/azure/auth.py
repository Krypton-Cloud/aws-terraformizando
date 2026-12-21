"""Conexão validada com uma subscription do cliente (A-30).

* Credencial: a do Azure CLI que vem na imagem ``runtime-azure`` (``az login --use-device-code`` dentro
  do container, gravado num diretório montado só da ferramenta), ou device code direto pelo SDK. Nada
  do host: nem ``az`` instalado, nem o ``~/.azure`` do operador. Nada de service principal nem de
  segredos em arquivo.
* Escopo: um tenant e uma subscription por execução. ``--expected-subscription-id`` aborta se a
  subscription for outra, como ``--expected-account-id`` na AWS.
"""

from __future__ import annotations

import base64
import json
import logging
from dataclasses import dataclass, field

from azure.core.credentials import TokenCredential
from azure.core.exceptions import ClientAuthenticationError
from azure.identity import AzureCliCredential, CredentialUnavailableError, DeviceCodeCredential

from infrascribe.clouds.azure import API_SUBSCRIPTIONS, ARM_SCOPE
from infrascribe.clouds.azure.http import ArmClient, ArmError
from infrascribe.errors import AuthError, ScopeMismatchError

log = logging.getLogger(__name__)


class AzureLoginRequiredError(AuthError):
    """Sem sessão do Azure CLI. O operador precisa rodar ``az login``."""

    def __init__(self, tenant_id: str | None, detail: str = ""):
        self.tenant_id = tenant_id
        tenant = f" --tenant {tenant_id}" if tenant_id else ""
        super().__init__(
            f"Sem sessão válida do Azure CLI. Faça o login dentro do container: "
            f"scripts/iscribe-docker az login --use-device-code{tenant} (ou use --device-code)."
            + (f" Detalhe: {detail}" if detail else "")
        )


class SubscriptionMismatchError(ScopeMismatchError):
    """Subscription diferente de ``--expected-subscription-id``. Código de saída 4."""


@dataclass(frozen=True)
class Subscription:
    id: str
    name: str
    tenant_id: str | None
    state: str

    @property
    def enabled(self) -> bool:
        return self.state.lower() in {"enabled", "pastdue", "warned"}


@dataclass
class Connection:
    subscription: Subscription
    identity: str
    auth_method: str  # "az-cli" ou "device-code"
    client: ArmClient = field(repr=False)

    @property
    def scope_id(self) -> str:
        return self.subscription.id

    @property
    def scope_alias(self) -> str | None:
        return self.subscription.name or None

    @property
    def tenant_id(self) -> str | None:
        return self.subscription.tenant_id

    @property
    def account_label(self) -> str:
        return f"{self.subscription.id} ({self.subscription.name})" if self.subscription.name else self.subscription.id


def make_credential(tenant_id: str | None = None, device_code: bool = False) -> TokenCredential:
    if device_code:
        # O código e a URL aparecem no terminal; o operador faz o login no navegador.
        return DeviceCodeCredential(tenant_id=tenant_id) if tenant_id else DeviceCodeCredential()
    return AzureCliCredential(tenant_id=tenant_id) if tenant_id else AzureCliCredential()


@dataclass
class Session:
    """Credencial já validada (login feito), antes de escolher a subscription."""

    credential: TokenCredential = field(repr=False)
    client: ArmClient = field(repr=False)
    identity: str
    tenant_id: str | None
    auth_method: str


def login(
    tenant_id: str | None = None,
    device_code: bool = False,
    *,
    credential: TokenCredential | None = None,
    client: ArmClient | None = None,
) -> Session:
    """Obtém um token do ARM (valida o login) e prepara o cliente com a trava de leitura."""
    credential = credential or make_credential(tenant_id, device_code)
    try:
        token = credential.get_token(ARM_SCOPE)
    except CredentialUnavailableError as exc:
        raise AzureLoginRequiredError(tenant_id, str(exc).splitlines()[0] if str(exc) else "") from exc
    except ClientAuthenticationError as exc:
        raise AuthError(f"Falha de autenticação no Azure: {str(exc).splitlines()[0]}") from exc
    claims = _claims(token.token)
    who = claims.get("upn") or claims.get("unique_name") or claims.get("preferred_username") or claims.get("appid")
    tid = claims.get("tid")
    identity = f"{who or claims.get('oid', '?')}" + (f" (tenant {tid})" if tid else "")
    return Session(
        credential=credential,
        client=client or ArmClient(credential),
        identity=identity,
        tenant_id=tenant_id or tid,
        auth_method="device-code" if device_code else "az-cli",
    )


def _claims(jwt: str) -> dict:
    try:
        payload = jwt.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return json.loads(base64.urlsafe_b64decode(payload))
    except (IndexError, ValueError):
        return {}


def list_subscriptions(client: ArmClient) -> list[Subscription]:
    try:
        rows = list(client.get_all("/subscriptions", API_SUBSCRIPTIONS))
    except ArmError as exc:
        raise AuthError(f"Não foi possível listar as subscriptions: {exc}") from exc
    subs = [
        Subscription(
            id=row["subscriptionId"],
            name=row.get("displayName") or "",
            tenant_id=row.get("tenantId"),
            state=row.get("state") or "",
        )
        for row in rows
    ]
    return sorted(subs, key=lambda s: (s.name.lower(), s.id))


def connect(
    session: Session,
    subscription_id: str,
    expected_subscription_id: str | None = None,
) -> Connection:
    """Confere a subscription escolhida: visível para a identidade, habilitada e a esperada."""
    if expected_subscription_id and expected_subscription_id.lower() != subscription_id.lower():
        raise SubscriptionMismatchError(
            f"Subscription {subscription_id} diferente da esperada ({expected_subscription_id})."
        )
    subs = {s.id.lower(): s for s in list_subscriptions(session.client)}
    sub = subs.get(subscription_id.lower())
    if sub is None:
        raise AuthError(
            f"Subscription {subscription_id} não encontrada para {session.identity}. "
            "Confira o ID, o tenant (--tenant-id) e se a identidade tem o papel Reader nela."
        )
    if not sub.enabled:
        raise AuthError(f"Subscription {sub.id} está no estado {sub.state}; não é possível ler os recursos.")
    log.info("Azure: subscription %s (%s), identidade %s", sub.id, sub.name, session.identity)
    return Connection(
        subscription=sub, identity=session.identity, auth_method=session.auth_method, client=session.client
    )


def list_regions(conn: Connection) -> list[str]:
    """Regiões físicas disponíveis na subscription (nomes do ARM, ex.: ``brazilsouth``)."""
    rows = conn.client.get_all(f"/subscriptions/{conn.scope_id}/locations", API_SUBSCRIPTIONS)
    names = {row["name"] for row in rows if (row.get("metadata") or {}).get("regionType", "Physical") == "Physical"}
    return sorted(names)

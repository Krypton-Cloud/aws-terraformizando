"""Cliente REST do Azure Resource Manager, com a trava de somente leitura no pipeline."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from typing import Any

from azure.core import PipelineClient
from azure.core.credentials import TokenCredential
from azure.core.exceptions import HttpResponseError
from azure.core.pipeline.policies import (
    BearerTokenCredentialPolicy,
    HeadersPolicy,
    NetworkTraceLoggingPolicy,
    RetryPolicy,
    UserAgentPolicy,
)
from azure.core.pipeline.transport import HttpTransport
from azure.core.rest import HttpRequest

from infrascribe import __version__
from infrascribe.clouds.azure import ARM_ENDPOINT, ARM_SCOPE
from infrascribe.clouds.azure.guard import ReadOnlyPolicy

log = logging.getLogger(__name__)


class ArmError(Exception):
    """Resposta de erro do ARM, com o código HTTP e o código de erro do Azure."""

    def __init__(self, status: int | None, code: str | None, message: str):
        self.status, self.code = status, code
        super().__init__(message)

    @property
    def no_permission(self) -> bool:
        return self.status in (401, 403) or (self.code or "") in {"AuthorizationFailed", "Forbidden"}


class ArmClient:
    """``GET`` e consultas do Resource Graph no ARM. Qualquer outra chamada é recusada pela trava."""

    def __init__(self, credential: TokenCredential, *, transport: HttpTransport | None = None):
        policies = [
            ReadOnlyPolicy(),  # antes de tudo: requisição recusada nem recebe token
            HeadersPolicy(),
            UserAgentPolicy(base_user_agent=f"infrascribe/{__version__}"),
            RetryPolicy(),  # respeita o Retry-After do limite do Resource Graph (HTTP 429)
            BearerTokenCredentialPolicy(credential, ARM_SCOPE),
            NetworkTraceLoggingPolicy(),
        ]
        kwargs: dict[str, Any] = {"policies": policies}
        if transport is not None:
            kwargs["transport"] = transport
        self._client = PipelineClient(base_url=ARM_ENDPOINT, **kwargs)

    def _send(self, request: HttpRequest) -> Any:
        # O pipeline não completa caminhos relativos: a trava precisa ver o host real.
        if request.url.startswith("/"):
            request.url = f"{ARM_ENDPOINT}{request.url}"
        try:
            response = self._client.send_request(request)
        except HttpResponseError as exc:  # erros de transporte embrulhados pelo azure-core
            raise ArmError(exc.status_code, None, str(exc)) from exc
        if response.status_code >= 400:
            code, message = None, response.text()
            try:
                error = response.json().get("error") or {}
                code, message = error.get("code"), error.get("message") or message
            except (ValueError, AttributeError):
                pass
            raise ArmError(response.status_code, code, f"HTTP {response.status_code} {code or ''}: {message}".strip())
        return response.json() if response.text() else {}

    def get(self, path: str, api_version: str, **params: str) -> Any:
        return self._send(HttpRequest("GET", path, params={"api-version": api_version, **params}))

    def get_all(self, path: str, api_version: str) -> Iterator[dict]:
        """Itens de uma lista paginada do ARM (``value`` + ``nextLink``)."""
        page = self.get(path, api_version)
        while True:
            yield from page.get("value") or []
            next_link = page.get("nextLink")
            if not next_link:
                return
            page = self._send(HttpRequest("GET", next_link))

    def resource_graph(self, subscription_id: str, query: str, api_version: str) -> Iterator[list[dict]]:
        """Páginas de uma consulta do Resource Graph, restrita à subscription."""
        skip_token: str | None = None
        while True:
            options: dict[str, Any] = {"$top": 1000, "resultFormat": "objectArray"}
            if skip_token:
                options["$skipToken"] = skip_token
            body = {"subscriptions": [subscription_id], "query": query, "options": options}
            request = HttpRequest(
                "POST",
                "/providers/Microsoft.ResourceGraph/resources",
                params={"api-version": api_version},
                content=json.dumps(body),
                headers={"Content-Type": "application/json"},
            )
            page = self._send(request)
            yield page.get("data") or []
            skip_token = page.get("$skipToken")
            if not skip_token:
                return

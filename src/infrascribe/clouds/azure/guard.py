"""Trava de somente leitura do Azure: política no pipeline HTTP do ``azure-core``.

Roda antes da autenticação, então uma requisição recusada nem recebe token. Libera:

* ``GET`` e ``HEAD`` no Azure Resource Manager;
* o ``POST`` de consulta do Resource Graph (``/providers/Microsoft.ResourceGraph/resources``), que é
  leitura apesar do verbo.

Recusa todo o resto: ``PUT``, ``PATCH``, ``DELETE`` e os ``POST`` de ação do ARM, como ``listKeys`` e
``listSecrets``, que devolvem segredos. Também recusa qualquer host fora do ARM.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from azure.core.pipeline import PipelineRequest
from azure.core.pipeline.policies import SansIOHTTPPolicy

from infrascribe.errors import ReadOnlyViolation

ALLOWED_HOSTS = frozenset({"management.azure.com"})
READ_METHODS = frozenset({"GET", "HEAD"})
#: POSTs que são leitura: só a consulta do Resource Graph.
READ_POSTS = frozenset({"/providers/microsoft.resourcegraph/resources"})


def deny_reason(method: str, url: str) -> str | None:
    """Motivo da recusa, ou ``None`` se a requisição for de leitura permitida."""
    parts = urlsplit(url)
    if parts.scheme != "https" or (parts.hostname or "").lower() not in ALLOWED_HOSTS:
        return f"host fora do Azure Resource Manager: {parts.hostname}"
    verb = method.upper()
    if verb in READ_METHODS:
        return None
    if verb == "POST" and parts.path.rstrip("/").lower() in READ_POSTS:
        return None
    return f"{verb} não é leitura"


class ReadOnlyPolicy(SansIOHTTPPolicy):
    def on_request(self, request: PipelineRequest) -> None:
        http = request.http_request
        reason = deny_reason(http.method, http.url)
        if reason:
            path = urlsplit(http.url).path
            raise ReadOnlyViolation(f"Chamada bloqueada: {http.method} {path} ({reason})")

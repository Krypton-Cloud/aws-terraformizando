"""Transporte HTTP e credencial falsos para testar a camada do Azure sem rede."""

from __future__ import annotations

import base64
import io
import json
import time
from collections.abc import Callable

from azure.core.credentials import AccessToken
from azure.core.pipeline.transport import RequestsTransport
from requests import Response, Session
from requests.adapters import BaseAdapter
from urllib3 import HTTPResponse


def fake_jwt(**claims) -> str:
    def part(data: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")

    return f"{part({'alg': 'none'})}.{part(claims)}.assinatura"


class FakeCredential:
    def __init__(self, **claims):
        self.claims = claims or {"upn": "operador@exemplo.com", "tid": "tenant-1"}
        self.calls = 0

    def get_token(self, *scopes, **kwargs) -> AccessToken:
        self.calls += 1
        return AccessToken(fake_jwt(**self.claims), int(time.time()) + 3600)


class _Adapter(BaseAdapter):
    def __init__(self, owner: FakeTransport):
        super().__init__()
        self.owner = owner

    def send(self, request, **kwargs):
        raw = request.body
        body = json.loads(raw) if raw else None
        self.owner.requests.append((request.method, request.url, body))
        status, payload = self.owner.handler(request.method, request.url, body)
        content = json.dumps(payload).encode() if payload is not None else b""
        response = Response()
        response.status_code = status
        response.raw = HTTPResponse(body=io.BytesIO(content), status=status, preload_content=False)
        response._content = content  # noqa: SLF001
        response.headers["Content-Type"] = "application/json"
        response.url = request.url
        response.request = request
        response.reason = "OK" if status < 400 else "Erro"
        return response

    def close(self):
        return None


class FakeTransport(RequestsTransport):
    """Transporte real do azure-core sobre um ``requests`` que nunca sai da máquina.

    ``handler(method, url, body) -> (status, json)``; as requisições ficam em ``requests``.
    """

    def __init__(self, handler: Callable[[str, str, dict | None], tuple[int, object]]):
        self.handler = handler
        self.requests: list[tuple[str, str, dict | None]] = []
        session = Session()
        session.mount("https://", _Adapter(self))
        session.mount("http://", _Adapter(self))
        super().__init__(session=session, session_owner=False)

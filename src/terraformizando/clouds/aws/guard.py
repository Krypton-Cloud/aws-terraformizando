"""Guarda de somente leitura instalado na sessão boto3.

Toda chamada feita por qualquer cliente criado a partir da sessão passa pelo evento
``before-parameter-build`` do botocore, antes de a requisição ser montada ou assinada. Se a
operação não for permitida por :func:`terraformizando.clouds.aws.policy.deny_reason`, o guarda levanta
:class:`ReadOnlyViolation` e nada é enviado à AWS.
"""

from __future__ import annotations

from typing import Any

import boto3

from terraformizando.clouds.aws.policy import AUTH_SERVICES, deny_reason

_MARKER = "_terraformizando_guard_installed"


class ReadOnlyViolation(RuntimeError):
    """Tentativa de chamada fora da política de somente leitura. Indica bug na ferramenta."""


def _guard(model: Any = None, **_: Any) -> None:
    if model is None:
        return
    service = model.service_model.service_name
    if service in AUTH_SERVICES:
        return
    reason = deny_reason(service, model.name)
    if reason:
        raise ReadOnlyViolation(f"Chamada bloqueada: {service}:{model.name} ({reason})")


def install_read_only_guard(session: boto3.Session) -> boto3.Session:
    """Instala o guarda na sessão. Precisa ocorrer antes de criar qualquer cliente."""
    core = session._session  # noqa: SLF001 - API pública não expõe o emissor de eventos
    if not getattr(core, _MARKER, False):
        session.events.register_first("before-parameter-build.*.*", _guard, unique_id="terraformizando-guard")
        setattr(core, _MARKER, True)
    return session

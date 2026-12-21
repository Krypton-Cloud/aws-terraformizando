"""Remove valores sensíveis das respostas antes de gravar em disco (RNF-02)."""

from __future__ import annotations

import re
from typing import Any

REDACTED = "***REDACTED***"

_SENSITIVE_KEY = re.compile(r"(password|secret|token|privatekey|private_key|credential|apikey|api_key)", re.I)
# Chaves que só parecem sensíveis mas são identificadores/metadados.
_SAFE_KEYS = {
    "SecretList",
    "ARN",
    "Name",
    "SecretId",
    "SecretArn",
    "KmsKeyId",
    "PasswordLastUsed",
    "PasswordResetRequired",
    "TokenValidityUnits",
    "PasswordPolicy",
    "MasterUserSecret",
    "SecretStatus",
    "SecretsManagerSecretId",
}


_SAFE_SUFFIXES = ("Arn", "ARN", "Id", "Name", "Status", "Type", "Enabled")


def _is_sensitive_key(key: str) -> bool:
    return key not in _SAFE_KEYS and not key.endswith(_SAFE_SUFFIXES) and bool(_SENSITIVE_KEY.search(key))


def _redact_env_list(value: list) -> list:
    out = []
    for entry in value:
        if isinstance(entry, dict) and "value" in entry:
            entry = {**entry, "value": REDACTED}
        out.append(entry)
    return out


def sanitize(value: Any) -> Any:
    """Copia ``value`` trocando valores sensíveis por ``***REDACTED***``.

    * chaves com nome sensível (senha, segredo, token...);
    * variáveis de ambiente (Lambda ``Environment.Variables`` e listas ``environment`` do ECS):
      os nomes são mantidos para virar variáveis ``sensitive`` na geração, os valores não.
    """
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            if _is_sensitive_key(key) and not isinstance(item, (dict, list, bool)):
                out[key] = REDACTED
            elif key == "Variables" and isinstance(item, dict):
                out[key] = {k: REDACTED for k in item}
            elif key.lower() == "environment" and isinstance(item, list):
                out[key] = _redact_env_list(item)
            else:
                out[key] = sanitize(item)
        return out
    if isinstance(value, list):
        return [sanitize(v) for v in value]
    if isinstance(value, (bytes, bytearray, memoryview)):
        # Blobs (certificados, relatórios, chaves públicas...) não são gravados: só o tamanho.
        return f"<binário: {len(value)} bytes>"
    return value

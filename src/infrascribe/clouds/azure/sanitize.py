"""Remove valores sensíveis do retorno do Resource Graph antes de gravar em disco (RNF-02).

O Resource Graph não devolve segredos de cofres nem chaves de acesso (essas saem só de ``POST``
``listKeys``, bloqueados pela trava). Alguns tipos, porém, trazem valores sensíveis em ``properties``,
como a connection string do Application Insights. Os nomes dos campos são mantidos; os valores não.
"""

from __future__ import annotations

import re
from typing import Any

REDACTED = "***REDACTED***"

_SENSITIVE = re.compile(
    r"(password|secret|token|credential|connectionstring|instrumentationkey|primarykey|secondarykey|"
    r"accesskey|sharedkey|accountkey|apikey|sas(url|token|key)?$|privatekey)",
    re.I,
)
#: Nomes que só parecem sensíveis: identificadores, datas, flags e referências a cofres.
_SAFE_SUFFIXES = ("id", "ids", "uri", "url", "name", "names", "type", "enabled", "state", "status", "version", "time")


def _is_sensitive(key: str) -> bool:
    lowered = key.lower()
    if lowered.endswith(_SAFE_SUFFIXES) and not lowered.endswith(("sasurl", "secreturl")):
        return False
    return bool(_SENSITIVE.search(key))


def sanitize(value: Any) -> Any:
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            if _is_sensitive(str(key)) and not isinstance(item, (dict, list, bool)) and item not in (None, ""):
                out[key] = REDACTED
            elif str(key).lower() == "appsettings" and isinstance(item, list):
                out[key] = [{**e, "value": REDACTED} if isinstance(e, dict) and "value" in e else e for e in item]
            else:
                out[key] = sanitize(item)
        return out
    if isinstance(value, list):
        return [sanitize(item) for item in value]
    return value

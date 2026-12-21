"""Variáveis de ambiente da ferramenta: ``ISCRIBE_*``, aceitando as antigas ``TFZ_*`` (A-28).

As ``TFZ_*`` continuam valendo por uma versão, para não quebrar automações já escritas. Quando as
duas existem, vale a ``ISCRIBE_*``.
"""

from __future__ import annotations

import os

PREFIX = "ISCRIBE_"
LEGACY_PREFIX = "TFZ_"


def name(key: str) -> str:
    """Nome oficial da variável: ``name("PROFILE") == "ISCRIBE_PROFILE"``."""
    return f"{PREFIX}{key}"


def names(key: str) -> list[str]:
    """Nomes aceitos, em ordem de prioridade (para ``envvar=`` do Typer)."""
    return [f"{PREFIX}{key}", f"{LEGACY_PREFIX}{key}"]


def get(key: str, default: str | None = None) -> str | None:
    for var in names(key):
        value = os.environ.get(var)
        if value is not None:
            return value
    return default

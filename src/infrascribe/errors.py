"""Erros comuns às nuvens, tratados da mesma forma pela CLI."""

from __future__ import annotations


class ReadOnlyViolation(RuntimeError):
    """Tentativa de chamada fora da política de somente leitura. Indica bug na ferramenta."""


class AuthError(Exception):
    """Falha de autenticação. Mapeada para o código de saída 3."""


class ScopeMismatchError(Exception):
    """Conta, subscription ou projeto diferente do esperado (``--expected-*``). Código de saída 4."""

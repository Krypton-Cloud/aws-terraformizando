"""Validação de parâmetros mínimos e códigos de saída (docs/03-cli.md)."""

from __future__ import annotations

from enum import IntEnum

import typer
from rich.markup import escape

from terraformizando.ui import err_console


class ExitCode(IntEnum):
    OK = 0
    UNEXPECTED = 1
    MISSING_PARAMS = 2
    AUTH = 3
    ACCOUNT_MISMATCH = 4
    CANCELLED = 5
    VALIDATION_FAILED = 6


def require_non_interactive(required: dict[str, tuple[object, str | None]]) -> None:
    """No modo não interativo, aborta **antes de qualquer chamada à AWS** se faltar parâmetro.

    ``required`` mapeia ``--flag`` -> (valor, variável de ambiente ou None).
    """
    missing = [(flag, env) for flag, (value, env) in required.items() if value in (None, "", False)]
    if not missing:
        return
    err_console.print("[bold red]Erro:[/] parâmetros obrigatórios ausentes no modo não interativo:")
    for flag, env in missing:
        suffix = f"(ou {env})" if env else ""
        err_console.print(f"  {flag:<16} {suffix}")
    err_console.print("Nenhuma chamada à AWS foi feita.")
    raise typer.Exit(ExitCode.MISSING_PARAMS)


def fail(message: str, code: ExitCode) -> None:
    err_console.print(f"[bold red]Erro:[/] {escape(message)}")
    raise typer.Exit(code)


def parse_csv(value: str | None) -> set[str] | None:
    if not value:
        return None
    return {v.strip() for v in value.split(",") if v.strip()}


def resolve_regions(value: str, enabled: list[str]) -> list[str]:
    """``all`` ou lista separada por vírgula, validada contra as regiões habilitadas."""
    if value.strip().lower() == "all":
        return list(enabled)
    chosen = [r.strip() for r in value.split(",") if r.strip()]
    invalid = [r for r in chosen if r not in enabled]
    if invalid:
        fail(
            f"região(ões) não habilitada(s) na conta: {', '.join(invalid)}. Habilitadas: {', '.join(enabled)}",
            ExitCode.MISSING_PARAMS,
        )
    seen: list[str] = []
    for region in chosen:
        if region not in seen:
            seen.append(region)
    return seen

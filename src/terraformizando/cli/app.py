"""Ponto de entrada da CLI (``terraformizando`` / ``tfz``)."""

from __future__ import annotations

import logging
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import questionary
import typer
from rich.logging import RichHandler
from rich.markup import escape
from rich.panel import Panel
from rich.progress import BarColumn, MofNCompleteColumn, Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.table import Table

from terraformizando import __version__
from terraformizando.auth import (
    AccountMismatchError,
    AuthError,
    Connection,
    SsoLoginRequiredError,
    connect,
    list_enabled_regions,
    list_profiles,
)
from terraformizando.aws.guard import ReadOnlyViolation
from terraformizando.cli.params import ExitCode, fail, parse_csv, require_non_interactive, resolve_regions
from terraformizando.discovery.runner import run_discovery
from terraformizando.doctor import CheckStatus, run_checks
from terraformizando.inventory import store
from terraformizando.ui import console
from terraformizando.ui.report import render_coverage

app = typer.Typer(
    name="tfz",
    help="Lê uma conta AWS (somente leitura) e gera código Terraform documentado.",
    no_args_is_help=True,
    rich_markup_mode="rich",
    add_completion=False,
)

log = logging.getLogger("terraformizando")

# ---------------------------------------------------------------- opções compartilhadas

ProfileOpt = Annotated[str | None, typer.Option("--profile", envvar="TFZ_PROFILE", help="Perfil do ~/.aws/config.")]
ExpectedAccountOpt = Annotated[
    str | None,
    typer.Option("--expected-account-id", envvar="TFZ_EXPECTED_ACCOUNT_ID", help="Aborta se a conta for outra."),
]
NonInteractiveOpt = Annotated[
    bool, typer.Option("--non-interactive", help="Não pergunta nada; exige todos os parâmetros mínimos.")
]
LogLevelOpt = Annotated[str, typer.Option("--log-level", help="debug, info, warning, error (arquivo run.log).")]


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"aws-terraformizando {__version__}")
        raise typer.Exit()


@app.callback()
def _root(
    version: Annotated[
        bool, typer.Option("--version", callback=_version_callback, is_eager=True, help="Mostra a versão.")
    ] = False,
) -> None:
    """aws-terraformizando — da conta AWS existente para Terraform."""


# ---------------------------------------------------------------- helpers


def _setup_logging(level: str, log_file: Path | None = None) -> None:
    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
    root.setLevel(logging.DEBUG)
    console_handler = RichHandler(console=console, show_path=False, level=logging.WARNING)
    # No terminal, só mensagens da própria ferramenta; avisos internos do botocore
    # (ex.: falha ao renovar token SSO) vão apenas para o run.log e viram erros tratados.
    console_handler.addFilter(lambda record: record.name.startswith("terraformizando"))
    root.addHandler(console_handler)
    if log_file:
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setLevel(getattr(logging, level.upper(), logging.INFO))
        file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        root.addHandler(file_handler)
    for noisy in ("botocore", "boto3", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def _ask(question):
    answer = question.ask()
    if answer is None:  # Ctrl+C
        fail("operação cancelada pelo operador.", ExitCode.CANCELLED)
    return answer


def _choose_profile() -> str:
    profiles = list_profiles()
    if not profiles:
        fail("nenhum perfil encontrado em ~/.aws/config. Configure com 'aws configure sso'.", ExitCode.AUTH)
    choices = [
        questionary.Choice(
            title=f"{p.name}  —  {p.kind_label}" + (f"  [{p.region}]" if p.region else ""),
            value=p.name,
            disabled="assume role não suportado" if not p.supported else None,
        )
        for p in profiles
    ]
    return _ask(questionary.select("Perfil AWS:", choices=choices))


def _connect(profile: str, expected_account_id: str | None, interactive: bool) -> Connection:
    while True:
        try:
            with console.status(f"Validando o perfil [bold]{profile}[/]..."):
                return connect(profile, expected_account_id)
        except SsoLoginRequiredError as exc:
            if not interactive:
                fail(str(exc), ExitCode.AUTH)
            console.print(f"[yellow]{exc}[/]")
            action = _ask(
                questionary.select(
                    "O que deseja fazer?",
                    choices=[
                        questionary.Choice("Executar 'aws sso login' agora", "login"),
                        questionary.Choice("Já fiz o login em outro terminal — tentar de novo", "retry"),
                        questionary.Choice("Cancelar", "cancel"),
                    ],
                )
            )
            if action == "cancel":
                fail("operação cancelada pelo operador.", ExitCode.CANCELLED)
            if action == "login":
                subprocess.run(["aws", "sso", "login", "--profile", profile], check=False)
        except AccountMismatchError as exc:
            fail(str(exc), ExitCode.ACCOUNT_MISMATCH)
        except AuthError as exc:
            fail(str(exc), ExitCode.AUTH)


def _print_identity(conn: Connection) -> None:
    console.print(
        Panel(
            f"Conta: [bold]{conn.account_label}[/]\n"
            f"Identidade: {conn.caller_arn}\n"
            f"Perfil: {conn.profile.name} ({conn.profile.kind_label})",
            title="Conexão validada",
            expand=False,
        )
    )


def _choose_regions(enabled: list[str]) -> list[str]:
    mode = _ask(
        questionary.select(
            "Quais regiões processar?",
            choices=[
                questionary.Choice(f"Todas as regiões habilitadas ({len(enabled)})", "all"),
                questionary.Choice("Escolher regiões", "pick"),
            ],
        )
    )
    if mode == "all":
        return list(enabled)
    return _ask(
        questionary.checkbox(
            "Selecione as regiões (espaço marca, enter confirma). A ordem de processamento segue a lista:",
            choices=enabled,
            validate=lambda chosen: bool(chosen) or "Selecione ao menos uma região.",
        )
    )


def _text(prompt: str, default: str = "") -> str:
    return _ask(
        questionary.text(prompt, default=default, validate=lambda v: bool(v.strip()) or "Campo obrigatório.")
    ).strip()


# ---------------------------------------------------------------- comandos


@app.command()
def doctor() -> None:
    """Verifica os pré-requisitos locais (Python, AWS CLI, Terraform, tflint, Graphviz)."""
    checks = run_checks()
    table = Table(title="Pré-requisitos")
    table.add_column("Item")
    table.add_column("Status")
    table.add_column("Detalhe")
    icons = {
        CheckStatus.OK: "[green]✅ ok[/]",
        CheckStatus.WARN: "[yellow]⚠️  aviso[/]",
        CheckStatus.FAIL: "[red]❌ falha[/]",
    }
    for check in checks:
        table.add_row(check.name, icons[check.status], escape(check.detail))
    console.print(table)
    if any(c.status is CheckStatus.FAIL for c in checks):
        raise typer.Exit(ExitCode.UNEXPECTED)


@app.command("connect")
def connect_cmd(
    profile: ProfileOpt = None,
    expected_account_id: ExpectedAccountOpt = None,
    non_interactive: NonInteractiveOpt = False,
) -> None:
    """Valida perfil, sessão SSO e identidade; mostra conta, alias e regiões habilitadas."""
    _setup_logging("warning")
    interactive = not non_interactive
    if not interactive:
        require_non_interactive({"--profile": (profile, "TFZ_PROFILE")})
    profile = profile or _choose_profile()
    conn = _connect(profile, expected_account_id, interactive)
    _print_identity(conn)
    regions = list_enabled_regions(conn)
    console.print(f"Regiões habilitadas ({len(regions)}): {', '.join(regions)}")


@app.command()
def discover(
    profile: ProfileOpt = None,
    regions: Annotated[
        str | None, typer.Option("--regions", envvar="TFZ_REGIONS", help="Regiões separadas por vírgula ou 'all'.")
    ] = None,
    client_name: Annotated[
        str | None, typer.Option("--client-name", envvar="TFZ_CLIENT_NAME", help="Nome do cliente (dono da conta).")
    ] = None,
    operator_name: Annotated[
        str | None, typer.Option("--operator-name", envvar="TFZ_OPERATOR_NAME", help="Nome do operador.")
    ] = None,
    output_dir: Annotated[
        Path | None, typer.Option("--output-dir", envvar="TFZ_OUTPUT_DIR", help="Diretório de saída.")
    ] = None,
    expected_account_id: ExpectedAccountOpt = None,
    include_services: Annotated[
        str | None, typer.Option("--include-services", help="Só estes serviços (ex.: ec2,s3).")
    ] = None,
    exclude_services: Annotated[str | None, typer.Option("--exclude-services", help="Ignora estes serviços.")] = None,
    max_workers: Annotated[int, typer.Option("--max-workers", min=1, max=32, help="Paralelismo por região.")] = 8,
    non_interactive: NonInteractiveOpt = False,
    log_level: LogLevelOpt = "info",
) -> None:
    """Conecta, lista TODOS os recursos listáveis e mostra o relatório de cobertura."""
    _setup_logging(log_level)
    interactive = not non_interactive
    if not interactive:
        require_non_interactive(
            {
                "--profile": (profile, "TFZ_PROFILE"),
                "--regions": (regions, "TFZ_REGIONS"),
                "--client-name": (client_name, "TFZ_CLIENT_NAME"),
                "--operator-name": (operator_name, "TFZ_OPERATOR_NAME"),
                "--output-dir": (output_dir, "TFZ_OUTPUT_DIR"),
            }
        )

    # 1-2. Perfil e identidade
    profile = profile or _choose_profile()
    conn = _connect(profile, expected_account_id, interactive)
    _print_identity(conn)
    if interactive and not _ask(questionary.confirm("Esta é a conta correta?", default=True)):
        fail("operação cancelada pelo operador.", ExitCode.CANCELLED)

    # 3. Cliente e operador
    if interactive:
        client_name = client_name or _text("Nome do cliente (proprietário da conta):")
        operator_name = operator_name or _text("Nome do operador:")
        output_dir = output_dir or Path(_text("Diretório de saída:", default="./output"))

    # 4. Regiões
    enabled = list_enabled_regions(conn)
    chosen = resolve_regions(regions, enabled) if regions else _choose_regions(enabled)

    started = datetime.now(UTC)
    run_dir = store.run_directory(output_dir.expanduser().resolve(), conn.account_id, conn.account_alias, started)
    _setup_logging(log_level, store.inventory_dir(run_dir) / store.LOG_FILE)
    log.info(
        "Descoberta iniciada: conta=%s perfil=%s regiões=%s operador=%s",
        conn.account_id,
        conn.profile.name,
        ",".join(chosen),
        operator_name,
    )

    # 5. Descoberta
    with Progress(
        SpinnerColumn(),
        TextColumn("[bold]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TextColumn("{task.fields[service]}"),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        tasks: dict[str, int] = {}

        def on_progress(context: str, done: int, total: int, service: str) -> None:
            if context not in tasks:
                tasks[context] = progress.add_task(context, total=total, service="")
            progress.update(tasks[context], completed=done, total=total, service=service)

        try:
            result = run_discovery(
                conn,
                regions=chosen,
                client_name=client_name,
                operator_name=operator_name,
                include_services=parse_csv(include_services),
                exclude_services=parse_csv(exclude_services),
                max_workers=max_workers,
                progress=on_progress,
            )
        except ReadOnlyViolation as exc:
            log.critical("Violação da política de somente leitura: %s", exc)
            fail(f"{exc}. Isto é um bug da ferramenta; nada foi alterado na conta.", ExitCode.UNEXPECTED)

    # 6. Relatório
    files = [store.save_discovery(result, run_dir), store.save_coverage_markdown(result, run_dir)]
    files.append(store.inventory_dir(run_dir) / store.LOG_FILE)
    log.info("Descoberta concluída: %d recursos", len(result.items))
    render_coverage(console, result, files)


@app.command()
def report(
    path: Annotated[Path, typer.Argument(help="Diretório da execução ou caminho do discovery.json.")],
) -> None:
    """Reexibe o relatório de cobertura de uma execução anterior (não acessa a AWS)."""
    try:
        result = store.load_discovery(path)
    except FileNotFoundError:
        fail(f"discovery.json não encontrado em {path}", ExitCode.MISSING_PARAMS)
    render_coverage(console, result)


def main() -> None:
    app()


if __name__ == "__main__":
    main()

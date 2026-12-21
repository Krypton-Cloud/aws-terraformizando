"""Ponto de entrada da CLI (``iscribe``; ``tfz`` fica como alias por uma versão)."""

from __future__ import annotations

import logging
import subprocess
from dataclasses import dataclass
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

from infrascribe import PRODUCT_NAME, __version__, env
from infrascribe.cli.params import ExitCode, fail, parse_csv, require_non_interactive, resolve_regions
from infrascribe.cloud import DISCOVERY_CLOUDS, EXPERIMENTAL_CLOUDS, GENERATION_CLOUDS
from infrascribe.clouds.aws.auth import (
    AccountMismatchError,
    AuthError,
    Connection,
    SsoLoginRequiredError,
    connect,
    list_enabled_regions,
    list_profiles,
)
from infrascribe.clouds.aws.discovery.catalog import load_catalog
from infrascribe.clouds.aws.discovery.runner import run_discovery
from infrascribe.clouds.aws.guard import ReadOnlyViolation
from infrascribe.doctor import CheckStatus, run_checks
from infrascribe.errors import ScopeMismatchError
from infrascribe.generate.pipeline import TerraformVersionMismatch, revalidate, run_generation
from infrascribe.generate.selection import (
    Origin,
    build_selection,
    convertible,
    load_selection,
    make_filter,
    save_selection,
)
from infrascribe.generate.terraform import TerraformNotAllowed, TerraformNotFound
from infrascribe.generate.validate import ContextValidation, StepStatus
from infrascribe.inventory import store
from infrascribe.inventory.coverage import IMPLEMENTED_TIERS, classify_all
from infrascribe.inventory.matrix import render_markdown
from infrascribe.inventory.matrix import rows as matrix_rows
from infrascribe.ui import console, err_console
from infrascribe.ui.report import render_coverage

app = typer.Typer(
    name="iscribe",
    help="Lê uma conta AWS (somente leitura) e gera código Terraform documentado.",
    no_args_is_help=True,
    rich_markup_mode="rich",
    add_completion=False,
)

log = logging.getLogger("infrascribe")

# ---------------------------------------------------------------- opções compartilhadas

ProfileOpt = Annotated[
    str | None, typer.Option("--profile", envvar=env.names("PROFILE"), help="Perfil do ~/.aws/config.")
]
ExpectedAccountOpt = Annotated[
    str | None,
    typer.Option("--expected-account-id", envvar=env.names("EXPECTED_ACCOUNT_ID"), help="Aborta se a conta for outra."),
]
CloudOpt = Annotated[
    str,
    typer.Option(
        "--cloud",
        envvar=env.names("CLOUD"),
        help=(
            f"Nuvem de origem ({', '.join(DISCOVERY_CLOUDS)}). Geração de código: {', '.join(GENERATION_CLOUDS)}. "
            "Azure e GCP estão em testes."
        ),
    ),
]
SubscriptionOpt = Annotated[
    str | None,
    typer.Option("--subscription-id", envvar=env.names("SUBSCRIPTION_ID"), help="Azure: subscription a ler."),
]
TenantOpt = Annotated[
    str | None, typer.Option("--tenant-id", envvar=env.names("TENANT_ID"), help="Azure: tenant (diretório).")
]
ExpectedSubscriptionOpt = Annotated[
    str | None,
    typer.Option(
        "--expected-subscription-id",
        envvar=env.names("EXPECTED_SUBSCRIPTION_ID"),
        help="Azure: aborta se a subscription for outra.",
    ),
]
DeviceCodeOpt = Annotated[
    bool, typer.Option("--device-code", help="Azure: login por device code, sem depender do 'az login'.")
]
NonInteractiveOpt = Annotated[
    bool, typer.Option("--non-interactive", help="Não pergunta nada; exige todos os parâmetros mínimos.")
]
LogLevelOpt = Annotated[str, typer.Option("--log-level", help="debug, info, warning, error (arquivo run.log).")]


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"{PRODUCT_NAME} {__version__}")
        raise typer.Exit()


@app.callback()
def _root(
    version: Annotated[
        bool, typer.Option("--version", callback=_version_callback, is_eager=True, help="Mostra a versão.")
    ] = False,
) -> None:
    """Infrascribe — o as-built da sua nuvem, em código (Terraform gerado em modo somente leitura)."""


# ---------------------------------------------------------------- helpers


def _check_cloud(cloud: str, *, generation: bool = False) -> None:
    """Falha antes de qualquer chamada externa se a nuvem não tiver a camada pedida."""
    if cloud not in DISCOVERY_CLOUDS:
        fail(
            f"nuvem '{cloud}' ainda não suportada. Disponíveis: {', '.join(DISCOVERY_CLOUDS)}.",
            ExitCode.MISSING_PARAMS,
        )
    if cloud in EXPERIMENTAL_CLOUDS:
        err_console.print(
            f"[yellow]Aviso: o suporte a {cloud} está em testes. Só a AWS é suportada para uso com clientes; "
            "confira o resultado antes de entregar qualquer coisa.[/]"
        )
    if generation and cloud not in GENERATION_CLOUDS:
        fail(
            f"a geração de código para '{cloud}' ainda não existe (Azure: fase M2, docs/11-multicloud.md). "
            f"Por enquanto use 'iscribe discover --cloud {cloud}' para o inventário e o relatório de cobertura.",
            ExitCode.MISSING_PARAMS,
        )


def _require_azure_sdk() -> None:
    """O SDK do Azure só existe na imagem runtime-azure (extra ``azure``); a da AWS não o carrega."""
    try:
        import azure.identity  # noqa: F401
    except ImportError:
        fail(
            "esta imagem não tem o suporte ao Azure. Use a imagem runtime-azure "
            "(ghcr.io/krypton-cloud/infrascribe:azure) pelo scripts/iscribe-docker com --cloud azure; "
            "não há nada a instalar no host.",
            ExitCode.MISSING_PARAMS,
        )


@dataclass
class AzureArgs:
    subscription_id: str | None = None
    tenant_id: str | None = None
    expected_subscription_id: str | None = None
    device_code: bool = False


def _azure_connect(args: AzureArgs, interactive: bool):
    """Login (az CLI da imagem ou device code), escolha e validação da subscription."""
    from infrascribe.clouds.azure import auth as azure_auth

    try:
        if args.device_code:
            console.print("[bold]Login por device code:[/] siga as instruções abaixo no navegador.")
            session = azure_auth.login(args.tenant_id, device_code=True)
        else:
            with console.status("Validando a credencial do Azure CLI..."):
                session = azure_auth.login(args.tenant_id)
        subscription_id = args.subscription_id
        if not subscription_id:
            subs = [s for s in azure_auth.list_subscriptions(session.client) if s.enabled]
            if not subs:
                fail(f"nenhuma subscription habilitada visível para {session.identity}.", ExitCode.AUTH)
            subscription_id = _ask(
                questionary.select(
                    "Subscription:",
                    choices=[questionary.Choice(f"{s.name}  —  {s.id}", s.id) for s in subs],
                )
            )
        with console.status(f"Validando a subscription [bold]{subscription_id}[/]..."):
            return azure_auth.connect(session, subscription_id, args.expected_subscription_id)
    except ScopeMismatchError as exc:
        fail(str(exc), ExitCode.ACCOUNT_MISMATCH)
    except AuthError as exc:
        fail(str(exc), ExitCode.AUTH)


def _print_azure_identity(conn) -> None:
    console.print(
        Panel(
            f"Subscription: [bold]{conn.account_label}[/]\n"
            f"Tenant: {conn.tenant_id or '-'}\n"
            f"Identidade: {conn.identity}\n"
            f"Login: {conn.auth_method}",
            title="Conexão validada (Azure)",
            expand=False,
        )
    )


def _setup_logging(level: str, log_file: Path | None = None) -> None:
    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
    root.setLevel(logging.DEBUG)
    console_handler = RichHandler(console=console, show_path=False, level=logging.WARNING)
    # No terminal, só mensagens da própria ferramenta; avisos internos do botocore
    # (ex.: falha ao renovar token SSO) vão apenas para o run.log e viram erros tratados.
    console_handler.addFilter(lambda record: record.name.startswith("infrascribe"))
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
            f"Identidade: {conn.identity}\n"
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


@app.command("catalog")
def catalog_cmd(
    markdown: Annotated[
        bool, typer.Option("--markdown", help="Imprime o Markdown de docs/10-cobertura.md em vez da tabela.")
    ] = False,
    cloud: CloudOpt = "aws",
) -> None:
    """Mostra a cobertura de serviços: tipos do catálogo, recurso Terraform e se já converte. Não acessa a nuvem."""
    _check_cloud(cloud)
    if cloud == "azure":
        _azure_catalog_table(markdown)
        return
    catalog = load_catalog()
    if markdown:
        typer.echo(render_markdown(catalog), nl=False)
        return
    table = Table(title="Cobertura de serviços (catálogo)")
    for col in ("Tier", "Serviço", "Tipo", "Recurso Terraform", "Escopo", "Status"):
        table.add_column(col)
    for row in matrix_rows(catalog):
        status = "[green]✅ converte[/]" if row.tier in IMPLEMENTED_TIERS else "[yellow]🔎 identifica[/]"
        table.add_row(str(row.tier), row.service, row.type, row.terraform.replace("`", ""), row.scope, status)
    console.print(table)


def _azure_catalog_table(markdown: bool) -> None:
    from infrascribe.clouds.azure.catalog import load_catalog as load_azure_catalog
    from infrascribe.inventory.coverage import implemented_tiers_for

    if markdown:
        fail(
            "--markdown só existe para a AWS (docs/10-cobertura.md); o do Azure chega com a M2.",
            ExitCode.MISSING_PARAMS,
        )
    implemented = implemented_tiers_for("azure")
    table = Table(title="Cobertura de serviços do Azure (catálogo)")
    for col in ("Tier", "Serviço", "Tipo", "Tipo do ARM", "Recurso Terraform", "Escopo", "Status"):
        table.add_column(col)
    for e in sorted(load_azure_catalog().values(), key=lambda e: (e.tier, e.service, e.name)):
        status = "[green]✅ converte[/]" if e.tier in implemented else "[yellow]🔎 identifica[/]"
        table.add_row(str(e.tier), e.service, e.name, e.type, e.terraform_type or "-", e.scope, status)
    console.print(table)


@app.command("connect")
def connect_cmd(
    profile: ProfileOpt = None,
    expected_account_id: ExpectedAccountOpt = None,
    cloud: CloudOpt = "aws",
    subscription_id: SubscriptionOpt = None,
    tenant_id: TenantOpt = None,
    expected_subscription_id: ExpectedSubscriptionOpt = None,
    device_code: DeviceCodeOpt = False,
    non_interactive: NonInteractiveOpt = False,
) -> None:
    """Valida credencial e identidade; mostra conta (ou subscription) e regiões disponíveis."""
    _check_cloud(cloud)
    _setup_logging("warning")
    interactive = not non_interactive
    if not interactive:
        require_non_interactive(_auth_required(cloud, profile, subscription_id))
    if cloud == "azure":
        _require_azure_sdk()
        from infrascribe.clouds.azure.auth import list_regions

        conn = _azure_connect(AzureArgs(subscription_id, tenant_id, expected_subscription_id, device_code), interactive)
        _print_azure_identity(conn)
        regions = list_regions(conn)
        console.print(f"Regiões disponíveis ({len(regions)}): {', '.join(regions)}")
        return
    profile = profile or _choose_profile()
    conn = _connect(profile, expected_account_id, interactive)
    _print_identity(conn)
    regions = list_enabled_regions(conn)
    console.print(f"Regiões habilitadas ({len(regions)}): {', '.join(regions)}")


@app.command()
def discover(
    profile: ProfileOpt = None,
    regions: Annotated[
        str | None,
        typer.Option("--regions", envvar=env.names("REGIONS"), help="Regiões separadas por vírgula ou 'all'."),
    ] = None,
    client_name: Annotated[
        str | None,
        typer.Option("--client-name", envvar=env.names("CLIENT_NAME"), help="Nome do cliente (dono da conta)."),
    ] = None,
    operator_name: Annotated[
        str | None, typer.Option("--operator-name", envvar=env.names("OPERATOR_NAME"), help="Nome do operador.")
    ] = None,
    output_dir: Annotated[
        Path | None, typer.Option("--output-dir", envvar=env.names("OUTPUT_DIR"), help="Diretório de saída.")
    ] = None,
    expected_account_id: ExpectedAccountOpt = None,
    include_services: Annotated[
        str | None, typer.Option("--include-services", help="Só estes serviços (ex.: ec2,s3).")
    ] = None,
    exclude_services: Annotated[str | None, typer.Option("--exclude-services", help="Ignora estes serviços.")] = None,
    max_workers: Annotated[int, typer.Option("--max-workers", min=1, max=32, help="Paralelismo por região.")] = 8,
    cloud: CloudOpt = "aws",
    subscription_id: SubscriptionOpt = None,
    tenant_id: TenantOpt = None,
    expected_subscription_id: ExpectedSubscriptionOpt = None,
    device_code: DeviceCodeOpt = False,
    non_interactive: NonInteractiveOpt = False,
    log_level: LogLevelOpt = "info",
) -> None:
    """Conecta, lista TODOS os recursos listáveis e mostra o relatório de cobertura."""
    _check_cloud(cloud)
    _setup_logging(log_level)
    interactive = not non_interactive
    if not interactive:
        require_non_interactive(
            _discover_required(cloud, profile, regions, client_name, operator_name, output_dir, subscription_id)
        )
    if cloud == "azure":
        _require_azure_sdk()
        azure = AzureArgs(subscription_id, tenant_id, expected_subscription_id, device_code)
        _run_discover_azure(azure, regions, client_name, operator_name, output_dir, interactive, log_level)
        return
    _run_discover(
        profile,
        regions,
        client_name,
        operator_name,
        output_dir,
        expected_account_id,
        include_services,
        exclude_services,
        max_workers,
        interactive,
        log_level,
    )


def _auth_required(cloud: str, profile: str | None, subscription_id: str | None = None) -> dict:
    """Parâmetros de autenticação obrigatórios no modo não interativo, por nuvem."""
    if cloud == "aws":
        return {"--profile": (profile, env.name("PROFILE"))}
    if cloud == "azure":
        return {"--subscription-id": (subscription_id, env.name("SUBSCRIPTION_ID"))}
    return {}


def _discover_required(cloud, profile, regions, client_name, operator_name, output_dir, subscription_id=None) -> dict:
    return _auth_required(cloud, profile, subscription_id) | {
        "--regions": (regions, env.name("REGIONS")),
        "--client-name": (client_name, env.name("CLIENT_NAME")),
        "--operator-name": (operator_name, env.name("OPERATOR_NAME")),
        "--output-dir": (output_dir, env.name("OUTPUT_DIR")),
    }


def _run_discover(
    profile: str | None,
    regions: str | None,
    client_name: str | None,
    operator_name: str | None,
    output_dir: Path | None,
    expected_account_id: str | None,
    include_services: str | None,
    exclude_services: str | None,
    max_workers: int,
    interactive: bool,
    log_level: str,
):
    """Passos 1 a 6 (conexão, escopo, descoberta, relatório). Devolve ``(resultado, diretório da execução)``."""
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
    run_dir = store.run_directory(output_dir.expanduser().resolve(), conn.scope_id, conn.scope_alias, started)
    _setup_logging(log_level, store.inventory_dir(run_dir) / store.LOG_FILE)
    log.info(
        "Descoberta iniciada: conta=%s perfil=%s regiões=%s operador=%s",
        conn.scope_id,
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
    return result, run_dir


def _run_discover_azure(
    args: AzureArgs,
    regions: str | None,
    client_name: str | None,
    operator_name: str | None,
    output_dir: Path | None,
    interactive: bool,
    log_level: str,
):
    """Descoberta no Azure: login, subscription, regiões, Resource Graph e relatório."""
    from infrascribe.clouds.azure.auth import list_regions
    from infrascribe.clouds.azure.discovery import run_discovery as run_azure_discovery
    from infrascribe.clouds.azure.http import ArmError

    conn = _azure_connect(args, interactive)
    _print_azure_identity(conn)
    if interactive and not _ask(questionary.confirm("Esta é a subscription correta?", default=True)):
        fail("operação cancelada pelo operador.", ExitCode.CANCELLED)
    if interactive:
        client_name = client_name or _text("Nome do cliente (proprietário da subscription):")
        operator_name = operator_name or _text("Nome do operador:")
        output_dir = output_dir or Path(_text("Diretório de saída:", default="./output"))

    try:
        enabled = list_regions(conn)
    except ArmError as exc:
        fail(f"não foi possível listar as regiões da subscription: {exc}", ExitCode.AUTH)
    chosen = resolve_regions(regions, enabled) if regions else _choose_regions(enabled)

    started = datetime.now(UTC)
    run_dir = store.run_directory(output_dir.expanduser().resolve(), conn.scope_id, conn.scope_alias, started)
    _setup_logging(log_level, store.inventory_dir(run_dir) / store.LOG_FILE)
    log.info(
        "Descoberta Azure iniciada: subscription=%s login=%s regiões=%s operador=%s",
        conn.scope_id,
        conn.auth_method,
        ",".join(chosen),
        operator_name,
    )
    with Progress(
        SpinnerColumn(),
        TextColumn("[bold]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TextColumn("{task.fields[service]}"),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Resource Graph", total=1, service="")

        def on_progress(_context: str, done: int, total: int, step: str) -> None:
            progress.update(task, completed=done, total=total, service=step)

        try:
            result = run_azure_discovery(
                conn, regions=chosen, client_name=client_name, operator_name=operator_name, progress=on_progress
            )
        except ReadOnlyViolation as exc:
            log.critical("Violação da política de somente leitura: %s", exc)
            fail(f"{exc}. Isto é um bug da ferramenta; nada foi alterado na subscription.", ExitCode.UNEXPECTED)

    files = [store.save_discovery(result, run_dir), store.save_coverage_markdown(result, run_dir)]
    files.append(store.inventory_dir(run_dir) / store.LOG_FILE)
    log.info("Descoberta concluída: %d recursos", len(result.items))
    render_coverage(console, result, files)
    return result, run_dir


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


def _load_run(path: Path):
    try:
        result = store.load_discovery(path)
    except FileNotFoundError:
        fail(f"discovery.json não encontrado em {path}", ExitCode.MISSING_PARAMS)
    run_dir = path if path.is_dir() else path.parent.parent
    if run_dir.name == "inventory":
        run_dir = run_dir.parent
    return result, run_dir.resolve()


def _print_validations(results: list[ContextValidation]) -> None:
    icons = {StepStatus.OK: "[green]✅[/]", StepStatus.FAILED: "[red]❌[/]", StepStatus.SKIPPED: "[yellow]⏭️[/]"}
    table = Table(title="Validação (fmt, validate, tflint, plan)")
    table.add_column("Contexto")
    table.add_column("Etapa")
    table.add_column("")
    table.add_column("Detalhe")
    for res in results:
        for i, step in enumerate(res.steps):
            table.add_row(res.context if i == 0 else "", step.name, icons[step.status], escape(step.detail[:120]))
    console.print(table)
    for res in results:
        if res.plan and res.plan.divergences:
            console.print(f"[yellow]Divergências em {res.context}:[/]")
            for d in res.plan.divergences[:20]:
                console.print(f"  • {escape(d)}")


@app.command()
def generate(
    path: Annotated[Path, typer.Argument(help="Diretório da execução do 'iscribe discover'.")],
    profile: ProfileOpt = None,
    selection_opt: Annotated[
        str | None,
        typer.Option(
            "--selection",
            envvar=env.names("SELECTION"),
            help="'all', tipos Terraform separados por vírgula ou caminho de um selection.json.",
        ),
    ] = None,
    yes: Annotated[bool, typer.Option("--yes", help="Confirma a lista final sem perguntar.")] = False,
    contexts: Annotated[
        str | None, typer.Option("--contexts", help="Só estes contextos (ex.: us-east-1,global).")
    ] = None,
    vpcs: Annotated[str | None, typer.Option("--vpc", help="Só recursos destas VPCs (IDs).")] = None,
    skip_validation: Annotated[
        bool, typer.Option("--skip-validation", help="Não roda fmt/validate/tflint/plan no fim.")
    ] = False,
    git_init: Annotated[bool, typer.Option("--git-init", help="git init + commit inicial na saída (D-11).")] = False,
    non_interactive: NonInteractiveOpt = False,
    log_level: LogLevelOpt = "info",
) -> None:
    """Seleciona recursos convertíveis e gera o código Terraform validado (imports + plan, nunca apply)."""
    interactive = not non_interactive
    if not interactive:
        require_non_interactive(_generate_required(selection_opt, yes))
    result, run_dir = _load_run(path)
    _setup_logging(log_level, store.inventory_dir(run_dir) / store.LOG_FILE)
    _run_generate(result, run_dir, profile, selection_opt, yes, contexts, vpcs, skip_validation, git_init, interactive)


def _generate_required(selection_opt, yes) -> dict:
    return {"--selection": (selection_opt, env.name("SELECTION")), "--yes": (yes, None)}


def _run_generate(
    result,
    run_dir: Path,
    profile: str | None,
    selection_opt: str | None,
    yes: bool,
    contexts: str | None,
    vpcs: str | None,
    skip_validation: bool,
    git_init: bool,
    interactive: bool,
) -> None:
    """Passos 7 a 12 (seleção, confirmação, geração, validação, documentação)."""
    _check_cloud(result.meta.cloud, generation=True)
    classify_all(result, IMPLEMENTED_TIERS)
    pool = convertible(result)
    if not pool:
        fail(
            f"nenhum recurso convertível nesta descoberta (tiers implementados: "
            f"{', '.join(map(str, sorted(IMPLEMENTED_TIERS)))}).",
            ExitCode.MISSING_PARAMS,
        )

    # 7. Seleção
    preset = Path(selection_opt).expanduser() if selection_opt and selection_opt.endswith(".json") else None
    if preset is not None:
        try:
            selection = load_selection(preset)
        except FileNotFoundError:
            fail(f"selection.json não encontrado: {preset}", ExitCode.MISSING_PARAMS)
        if selection.scope_id != result.meta.scope_id:
            fail("o selection.json é de outra conta.", ExitCode.ACCOUNT_MISMATCH)
    else:
        types: set[str] | None = None
        if selection_opt and selection_opt.strip().lower() != "all":
            types = parse_csv(selection_opt)
        elif not selection_opt and interactive:
            counts: dict[str, int] = {}
            for item in pool:
                counts[item.terraform_type] = counts.get(item.terraform_type, 0) + 1
            types = set(
                _ask(
                    questionary.checkbox(
                        "Tipos a converter (dependências entram automaticamente):",
                        choices=[questionary.Choice(f"{t} ({n})", t, checked=True) for t, n in sorted(counts.items())],
                        validate=lambda chosen: bool(chosen) or "Selecione ao menos um tipo.",
                    )
                )
            )
        selection = build_selection(
            result, make_filter(parse_csv(contexts), types, parse_csv(vpcs), cloud=result.meta.cloud)
        )
    if not selection.entries:
        fail("o filtro não selecionou nenhum recurso.", ExitCode.MISSING_PARAMS)

    # 8. Confirmação final
    labels = {Origin.SELECTED: "selecionado", Origin.DEPENDENCY: "dependência", Origin.DERIVED: "associação"}
    table = Table(title=f"Será gerado ({len(selection.entries)} recursos)")
    table.add_column("Contexto")
    table.add_column("Recurso Terraform")
    table.add_column("ID na AWS")
    table.add_column("Origem")
    for e in selection.entries:
        table.add_row(e.context, e.address, escape(e.import_id), labels[e.origin])
    console.print(table)
    if not yes and not _ask(questionary.confirm("Gerar o código para estes recursos?", default=True)):
        fail("operação cancelada pelo operador.", ExitCode.CANCELLED)
    save_selection(selection, store.inventory_dir(run_dir))

    # Conexão: o plan lê a AWS com o mesmo perfil, sempre na conta da descoberta.
    profile = profile or result.meta.profile
    conn = _connect(profile, result.meta.scope_id, interactive)
    _print_identity(conn)

    # 9-11. Geração, validação, documentação
    try:
        with console.status("Gerando...") as status:
            report = run_generation(
                run_dir,
                selection,
                result,
                profile,
                validate=not skip_validation,
                git_init=git_init,
                progress=lambda ctx, step: status.update(f"[bold]{ctx}[/]: {step}..."),
            )
    except (TerraformNotFound, TerraformNotAllowed, TerraformVersionMismatch) as exc:
        fail(str(exc), ExitCode.UNEXPECTED)
    for warning in report.warnings:
        console.print(f"[yellow]Aviso:[/] {escape(warning)}")

    # 12. Resumo
    summary = Table(title="Geração")
    summary.add_column("Contexto")
    summary.add_column("Diretório")
    summary.add_column("Recursos", justify="right")
    summary.add_column("Referências", justify="right")
    summary.add_column("Variáveis", justify="right")
    summary.add_column("Observações")
    for c in report.contexts:
        notes = [f"[red]{escape(c.error)}[/]"] if c.error else []
        if c.missing:
            notes.append(f"[yellow]não gerados: {len(c.missing)}[/]")
        if c.healed:
            notes.append(f"{c.healed} argumento(s) conflitante(s) removido(s)")
        summary.add_row(
            c.context,
            str(c.directory.relative_to(run_dir)),
            str(c.resources),
            str(c.references),
            str(c.variables),
            "; ".join(notes),
        )
    console.print(summary)
    if report.validations:
        _print_validations(report.validations)
    console.print(f"Saída: [bold]{run_dir}[/] (README.md, inventory/selection.json)")
    if any(c.error for c in report.contexts):
        raise typer.Exit(ExitCode.UNEXPECTED)
    if report.validations and not report.ok:
        console.print("[red]A validação encontrou divergências: veja inventory/validation-report.md[/]")
        raise typer.Exit(ExitCode.VALIDATION_FAILED)


@app.command()
def run(
    profile: ProfileOpt = None,
    regions: Annotated[
        str | None,
        typer.Option("--regions", envvar=env.names("REGIONS"), help="Regiões separadas por vírgula ou 'all'."),
    ] = None,
    client_name: Annotated[
        str | None,
        typer.Option("--client-name", envvar=env.names("CLIENT_NAME"), help="Nome do cliente (dono da conta)."),
    ] = None,
    operator_name: Annotated[
        str | None, typer.Option("--operator-name", envvar=env.names("OPERATOR_NAME"), help="Nome do operador.")
    ] = None,
    output_dir: Annotated[
        Path | None, typer.Option("--output-dir", envvar=env.names("OUTPUT_DIR"), help="Diretório de saída.")
    ] = None,
    expected_account_id: ExpectedAccountOpt = None,
    include_services: Annotated[
        str | None, typer.Option("--include-services", help="Só estes serviços (ex.: ec2,s3).")
    ] = None,
    exclude_services: Annotated[str | None, typer.Option("--exclude-services", help="Ignora estes serviços.")] = None,
    max_workers: Annotated[int, typer.Option("--max-workers", min=1, max=32, help="Paralelismo por região.")] = 8,
    selection_opt: Annotated[
        str | None,
        typer.Option(
            "--selection",
            envvar=env.names("SELECTION"),
            help="'all', tipos Terraform separados por vírgula ou caminho de um selection.json.",
        ),
    ] = None,
    yes: Annotated[bool, typer.Option("--yes", help="Confirma a lista final sem perguntar.")] = False,
    contexts: Annotated[
        str | None, typer.Option("--contexts", help="Só estes contextos (ex.: us-east-1,global).")
    ] = None,
    vpcs: Annotated[str | None, typer.Option("--vpc", help="Só recursos destas VPCs (IDs).")] = None,
    skip_validation: Annotated[
        bool, typer.Option("--skip-validation", help="Não roda fmt/validate/tflint/plan no fim.")
    ] = False,
    git_init: Annotated[bool, typer.Option("--git-init", help="git init + commit inicial na saída (D-11).")] = False,
    cloud: CloudOpt = "aws",
    non_interactive: NonInteractiveOpt = False,
    log_level: LogLevelOpt = "info",
) -> None:
    """Pipeline completo num comando: discover + generate + validate (nunca apply)."""
    _check_cloud(cloud, generation=True)
    _setup_logging(log_level)
    interactive = not non_interactive
    if not interactive:
        # Tudo validado antes da primeira chamada à AWS.
        require_non_interactive(
            _discover_required(cloud, profile, regions, client_name, operator_name, output_dir)
            | _generate_required(selection_opt, yes)
        )
    result, run_dir = _run_discover(
        profile,
        regions,
        client_name,
        operator_name,
        output_dir,
        expected_account_id,
        include_services,
        exclude_services,
        max_workers,
        interactive,
        log_level,
    )
    _run_generate(
        result,
        run_dir,
        profile or result.meta.profile,
        selection_opt,
        yes,
        contexts,
        vpcs,
        skip_validation,
        git_init,
        interactive,
    )


@app.command()
def validate(
    path: Annotated[Path, typer.Argument(help="Diretório de uma execução já gerada.")],
    profile: ProfileOpt = None,
    non_interactive: NonInteractiveOpt = False,
) -> None:
    """Reexecuta fmt, validate, tflint e plan no código gerado (nunca apply)."""
    result, run_dir = _load_run(path)
    _setup_logging("info", store.inventory_dir(run_dir) / store.LOG_FILE)
    try:
        selection = load_selection(run_dir)
    except FileNotFoundError:
        fail("selection.json não encontrado: rode 'iscribe generate' antes.", ExitCode.MISSING_PARAMS)
    profile = profile or result.meta.profile
    _connect(profile, result.meta.scope_id, not non_interactive)
    with console.status("Validando..."):
        results = revalidate(run_dir, selection, profile)
    _print_validations(results)
    if not all(r.ok for r in results):
        raise typer.Exit(ExitCode.VALIDATION_FAILED)


def main() -> None:
    app(prog_name="iscribe")


def main_legacy() -> None:
    """``tfz``: nome antigo, mantido por uma versão (A-28)."""
    err_console.print("[yellow]Aviso:[/] o comando `tfz` vai sair na próxima versão; use `iscribe`.")
    app(prog_name="tfz")


if __name__ == "__main__":
    main()

"""Motor de descoberta.

Ordem de execução (decisão A-06):

1. **Global** — serviços globais (IAM, Route 53, CloudFront...) e entradas do catálogo marcadas
   ``scope: global`` em serviços regionais (S3 ListBuckets, WAFv2 escopo CLOUDFRONT).
2. **Cada região**, na ordem escolhida pelo operador:
   a. entradas do catálogo (com listagens dependentes);
   b. varredura genérica: toda operação de leitura sem parâmetro obrigatório que não esteja no
      catálogo nem bloqueada pela política;
   c. verificação cruzada com a Resource Groups Tagging API (gratuita): ARNs que aparecem lá e
      não foram encontrados acima entram como "não classificado".

Recursos são deduplicados por ARN (ou chave equivalente); o primeiro contexto que registra um
recurso é o dono dele.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from collections import defaultdict
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from botocore import xform_name
from botocore.exceptions import (
    ClientError,
    ConnectTimeoutError,
    EndpointConnectionError,
    ParamValidationError,
    ReadTimeoutError,
    UnknownEndpointError,
)

from terraformizando.clouds.aws.discovery.catalog import Catalog, CatalogEntry
from terraformizando.clouds.aws.discovery.extract import (
    as_ctx,
    as_str,
    auto_tags,
    generic_identity,
    generic_items,
    normalize_tags,
    search,
)
from terraformizando.clouds.aws.discovery.sanitize import sanitize
from terraformizando.clouds.aws.discovery.scopes import GLOBAL_ENTRY_REGION, GLOBAL_SERVICES, is_global_service
from terraformizando.clouds.aws.guard import ReadOnlyViolation
from terraformizando.clouds.aws.policy import GENERIC_PARAM_OVERRIDES, discovery_skip_reason, service_skip_reason
from terraformizando.inventory.models import (
    GLOBAL_CONTEXT,
    CallOutcome,
    CallRecord,
    InventoryItem,
    ItemSource,
    ItemStatus,
    SkippedOperation,
    SkippedService,
)

log = logging.getLogger(__name__)

ClientFactory = Callable[[str, str], Any]
ProgressCallback = Callable[[str, int, int, str], None]

NO_PERMISSION_CODES = {
    "AccessDenied",
    "AccessDeniedException",
    "UnauthorizedOperation",
    "UnauthorizedException",
    "AuthorizationError",
    "AuthorizationErrorException",
    "Forbidden",
    "ForbiddenException",
    "NotAuthorized",
    "NotAuthorizedException",
}
NOT_AVAILABLE_CODES = {
    "OptInRequired",
    "SubscriptionRequiredException",
    "UnrecognizedClientException",
    "InvalidClientTokenId",
    "AuthFailure",
    "UnsupportedOperation",
    "UnsupportedOperationException",
    "InvalidAction",
    "UnknownOperationException",
    "NotSubscribed",
    "ServiceNotEnabled",
    "AWSOrganizationsNotInUseException",
    "OptInRequiredException",
    "UninitializedAccountException",
    "InvalidAccessException",
}
NEEDS_PARAMS_CODES = {
    "ValidationException",
    "ValidationError",
    "InvalidParameterValue",
    "InvalidParameterValueException",
    "InvalidParameterException",
    "InvalidParameterCombination",
    "InvalidParameter",
    "MissingParameter",
    "MissingRequiredParameter",
    "InvalidRequestException",
    "InvalidRequest",
    "BadRequestException",
    "InvalidInputException",
    "InvalidInput",
    "InvalidArgument",
    "InvalidArgumentException",
    "InvalidParameterCombinationException",
    "InvalidParametersException",
}
# Mensagens que indicam recurso/serviço descontinuado ou não habilitado (o código varia por serviço).
_NOT_AVAILABLE_MESSAGES = ("no longer available", "no longer accept", "not initialized", "not registered")
# Mensagens de operação que precisa de identificador (não é recurso faltando).
_NEEDS_PARAMS_MESSAGES = ("must specify", "must be specified", "either ", "one of ", "both ")

TAGGING_SERVICE = "resourcegroupstaggingapi"


def classify_client_error(exc: ClientError) -> tuple[CallOutcome, str]:
    error = exc.response.get("Error", {})
    code = str(error.get("Code", ""))
    message = str(error.get("Message", "")).lower()
    status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
    if any(text in message for text in _NOT_AVAILABLE_MESSAGES):
        return CallOutcome.NOT_AVAILABLE, code
    if code in NO_PERMISSION_CODES or "not authorized" in message:
        return CallOutcome.NO_PERMISSION, code
    if "NotFound" in code or code.startswith("NoSuch") or code == "NoSuchEntity":
        return CallOutcome.EMPTY, code
    if code in NOT_AVAILABLE_CODES or "not subscribed" in message or "is not enabled" in message:
        return CallOutcome.NOT_AVAILABLE, code
    if code in NEEDS_PARAMS_CODES or "required" in message:
        return CallOutcome.NEEDS_PARAMS, code
    if any(text in message for text in _NEEDS_PARAMS_MESSAGES):
        return CallOutcome.NEEDS_PARAMS, code
    if status == 403:
        return CallOutcome.NO_PERMISSION, code
    if status == 404:
        return CallOutcome.EMPTY, code
    return CallOutcome.ERROR, code


def is_public_aws_arn(arn: str | None) -> bool:
    """ARN de recurso público/gerenciado pela AWS: conta ``aws``, ou conta vazia com região preenchida.

    Ex.: ``arn:aws:bedrock:us-east-1::foundation-model/...``, ``arn:aws:ram::aws:permission/...``.
    Esses itens são catálogos da AWS, não recursos da conta do cliente. Conta **e** região vazias
    (``arn:aws:s3:::bucket``, ``arn:aws:route53:::hostedzone/...``) são recursos do cliente.
    """
    if not arn or not arn.startswith("arn:"):
        return False
    parts = arn.split(":", 5)
    if len(parts) != 6:
        return False
    region, account = parts[3], parts[4]
    return account == "aws" or (account == "" and region != "")


def _s3_region(value: str | None) -> str:
    if not value:
        return "us-east-1"
    return {"EU": "eu-west-1"}.get(value, value)


SLOW_CALL_SECONDS = 15.0


class _ServiceUnavailable(Exception):
    """Endpoint do serviço não existe/não responde na região: encerra a varredura do serviço."""


class DiscoveryEngine:
    def __init__(
        self,
        *,
        catalog: Catalog,
        client_factory: ClientFactory,
        account_id: str,
        partition: str,
        regions: list[str],
        available_services: Iterable[str],
        service_regions: Callable[[str], list[str]] | None = None,
        include_services: set[str] | None = None,
        exclude_services: set[str] | None = None,
        max_workers: int = 8,
        max_pages: int = 200,
        progress: ProgressCallback | None = None,
        tagging_crosscheck: bool = True,
    ):
        self.catalog = catalog
        self.client_factory = client_factory
        self.account_id = account_id
        self.partition = partition
        self.regions = list(regions)
        self.service_regions = service_regions or (lambda _service: [])
        self.max_workers = max_workers
        self.max_pages = max_pages
        self.progress = progress
        self.tagging_crosscheck = tagging_crosscheck

        self._lock = threading.RLock()
        self._clients: dict[tuple[str, str], Any] = {}
        self._registry: dict[str, InventoryItem] = {}
        self._arns: set[str] = set()
        self._calls: dict[tuple, CallRecord] = {}
        self._skipped_ops: dict[tuple[str, str], str] = {}
        self._needs_params: set[tuple[str, str]] = set()
        self.duplicates = 0
        self._last_seconds = threading.local()
        self.service_seconds: dict[tuple[str, str], float] = {}

        self.services: list[str] = []
        self.skipped_services: list[SkippedService] = []
        for service in sorted(set(available_services)):
            if include_services and service not in include_services:
                continue
            if exclude_services and service in exclude_services:
                self.skipped_services.append(SkippedService(service=service, reason="excluído pelo operador"))
                continue
            reason = service_skip_reason(service)
            if reason:
                self.skipped_services.append(SkippedService(service=service, reason=reason))
                continue
            self.services.append(service)

    # ------------------------------------------------------------------ execução

    def run(self) -> None:
        global_tasks: list[tuple[str, str, str]] = [
            (svc, GLOBAL_SERVICES[svc], "global_service") for svc in self.services if is_global_service(svc)
        ]
        for svc in self.services:
            if not is_global_service(svc) and any(e.scope == "global" for e in self.catalog.for_service(svc)):
                global_tasks.append((svc, GLOBAL_ENTRY_REGION, "global_entries"))
        self._run_tasks(GLOBAL_CONTEXT, global_tasks)

        for region in self.regions:
            tasks = []
            for svc in self.services:
                if is_global_service(svc):
                    continue
                known = self.service_regions(svc)
                if known and region not in known:
                    continue
                tasks.append((svc, region, "regional"))
            self._run_tasks(region, tasks)
            if self.tagging_crosscheck:
                self._tagging_crosscheck(region)

    def _run_tasks(self, context: str, tasks: list[tuple[str, str, str]]) -> None:
        started = time.monotonic()
        try:
            self._run_tasks_inner(context, tasks)
        finally:
            slowest = sorted(
                ((sec, svc) for (ctx, svc), sec in self.service_seconds.items() if ctx == context), reverse=True
            )[:10]
            calls = sum(r.calls for r in self._calls.values() if r.context == context)
            log.info(
                "Contexto %s: %d serviços, %d chamadas, %.0fs. Mais lentos: %s",
                context,
                len(tasks),
                calls,
                time.monotonic() - started,
                ", ".join(f"{svc}={sec:.0f}s" for sec, svc in slowest),
            )

    def _run_tasks_inner(self, context: str, tasks: list[tuple[str, str, str]]) -> None:
        total = len(tasks)
        if self.progress:
            self.progress(context, 0, total, "")
        done = 0
        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            futures = {pool.submit(self._scan_service, svc, region, context, mode): svc for svc, region, mode in tasks}
            for future in as_completed(futures):
                svc = futures[future]
                exc = future.exception()
                if isinstance(exc, ReadOnlyViolation):
                    raise exc
                if exc is not None:
                    log.exception("Falha inesperada no serviço %s (%s)", svc, context, exc_info=exc)
                    self._record(svc, "*", context, context, CallOutcome.ERROR, 0, type(exc).__name__, str(exc))
                done += 1
                if self.progress:
                    self.progress(context, done, total, svc)

    # ------------------------------------------------------------------ resultados

    @property
    def items(self) -> list[InventoryItem]:
        return list(self._registry.values())

    @property
    def calls(self) -> list[CallRecord]:
        return list(self._calls.values())

    @property
    def skipped_operations(self) -> list[SkippedOperation]:
        return [SkippedOperation(service=s, operation=o, reason=r) for (s, o), r in sorted(self._skipped_ops.items())]

    @property
    def operations_needing_params(self) -> int:
        return len(self._needs_params)

    # ------------------------------------------------------------------ chamadas

    def _client(self, service: str, region: str):
        key = (service, region)
        with self._lock:
            if key not in self._clients:
                self._clients[key] = self.client_factory(service, region)
            return self._clients[key]

    def _record(
        self, service, operation, context, region, outcome, items, code=None, message=None, seconds=0.0
    ) -> None:
        key = (service, operation, context, outcome, code)
        with self._lock:
            rec = self._calls.get(key)
            if rec is None:
                self._calls[key] = CallRecord(
                    service=service,
                    operation=operation,
                    context=context,
                    region=region,
                    outcome=outcome,
                    items=items,
                    error_code=code,
                    message=(message or "")[:300] or None,
                    seconds=round(seconds, 3),
                )
            else:
                rec.calls += 1
                rec.items += items
                rec.seconds = round(rec.seconds + seconds, 3)

    def _call(self, client, service: str, operation: str, params: dict, context: str, region: str) -> list[dict]:
        """Executa a operação (paginando). Retorna as páginas; erros viram registro de chamada."""
        method = xform_name(operation)
        started = time.monotonic()
        try:
            if client.can_paginate(method):
                pages = []
                for index, page in enumerate(client.get_paginator(method).paginate(**params)):
                    pages.append(page)
                    if index + 1 >= self.max_pages:
                        log.warning("%s:%s (%s) truncado em %d páginas", service, operation, context, index + 1)
                        break
                self._last_seconds.value = time.monotonic() - started
                return pages
            page = getattr(client, method)(**params)
            self._last_seconds.value = time.monotonic() - started
            return [page]
        except ReadOnlyViolation:
            raise
        except ParamValidationError as exc:
            self._record(
                service,
                operation,
                context,
                region,
                CallOutcome.NEEDS_PARAMS,
                0,
                "ParamValidation",
                str(exc),
                time.monotonic() - started,
            )
        except ClientError as exc:
            outcome, code = classify_client_error(exc)
            if outcome is CallOutcome.NEEDS_PARAMS:
                with self._lock:
                    self._needs_params.add((service, operation))
            elif exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode") == 503:
                # 503 mesmo após os retries: serviço fora do ar/descontinuado nesta região (ex.: Lex V1).
                self._record(
                    service,
                    operation,
                    context,
                    region,
                    CallOutcome.NOT_AVAILABLE,
                    0,
                    code,
                    str(exc),
                    time.monotonic() - started,
                )
                raise _ServiceUnavailable from exc
            else:
                self._record(
                    service, operation, context, region, outcome, 0, code, str(exc), time.monotonic() - started
                )
        except (EndpointConnectionError, ConnectTimeoutError, UnknownEndpointError) as exc:
            self._record(
                service,
                operation,
                context,
                region,
                CallOutcome.NOT_AVAILABLE,
                0,
                type(exc).__name__,
                str(exc),
                time.monotonic() - started,
            )
            raise _ServiceUnavailable from exc
        except ReadTimeoutError as exc:
            self._record(
                service,
                operation,
                context,
                region,
                CallOutcome.ERROR,
                0,
                "ReadTimeout",
                str(exc),
                time.monotonic() - started,
            )
        except Exception as exc:  # noqa: BLE001 - nunca derrubar a varredura por uma operação
            log.debug("Erro em %s:%s (%s)", service, operation, context, exc_info=True)
            self._record(
                service,
                operation,
                context,
                region,
                CallOutcome.ERROR,
                0,
                type(exc).__name__,
                str(exc),
                time.monotonic() - started,
            )
        return []

    def _done(self, service, operation, context, region, pages: list[dict], items: int) -> None:
        if pages:
            outcome = CallOutcome.OK if items else CallOutcome.EMPTY
            seconds = getattr(self._last_seconds, "value", 0.0)
            if seconds > SLOW_CALL_SECONDS:
                log.info(
                    "Chamada lenta: %s:%s (%s) %.0fs, %d páginas", service, operation, context, seconds, len(pages)
                )
            self._record(service, operation, context, region, outcome, items, seconds=seconds)

    # ------------------------------------------------------------------ registro

    def _register(self, item: InventoryItem) -> bool:
        with self._lock:
            if item.key in self._registry or (item.arn and item.arn in self._arns):
                self.duplicates += 1
                return False
            self._registry[item.key] = item
            if item.arn:
                self._arns.add(item.arn)
            return True

    @staticmethod
    def _fallback_key(*parts: Any, raw: Any = None) -> str:
        digest = hashlib.sha1(json.dumps(raw, sort_keys=True, default=str).encode()).hexdigest()[:12]
        return "|".join(str(p) for p in parts) + f"|#{digest}"

    # ------------------------------------------------------------------ varredura de um serviço

    def _scan_service(self, service: str, region: str, context: str, mode: str) -> None:
        try:
            client = self._client(service, region)
        except Exception as exc:  # noqa: BLE001
            self._record(service, "*", context, region, CallOutcome.NOT_AVAILABLE, 0, type(exc).__name__, str(exc))
            return

        entries = self.catalog.for_service(service)
        if mode == "global_entries":
            entries = [e for e in entries if e.scope == "global"]
        elif mode == "regional":
            entries = [e for e in entries if e.scope != "global"]

        found: dict[str, list[tuple[InventoryItem, dict]]] = defaultdict(list)
        started = time.monotonic()
        try:
            self._scan_catalog(client, service, region, context, entries, found)
            if mode != "global_entries":
                self._scan_generic(client, service, region, context)
        except _ServiceUnavailable:
            # Endpoint inexistente/inacessível nesta região: as demais operações do serviço falhariam
            # do mesmo jeito (cada uma com timeout e retries), então o serviço é encerrado aqui.
            log.info("%s indisponível em %s; demais operações ignoradas", service, region)
        finally:
            elapsed = time.monotonic() - started
            with self._lock:
                self.service_seconds[(context, service)] = round(elapsed, 3)
            log.debug("%s (%s) concluído em %.1fs", service, context, elapsed)

    def _scan_catalog(self, client, service, region, context, entries: list[CatalogEntry], found) -> None:
        groups: dict[tuple[str, str], list[CatalogEntry]] = defaultdict(list)
        for entry in entries:
            if not entry.parent:
                groups[(entry.operation, json.dumps(entry.params, sort_keys=True))].append(entry)

        for (operation, params_json), group in groups.items():
            params = json.loads(params_json)
            pages = self._call(client, service, operation, params, context, region)
            count = 0
            for page in pages:
                for entry in group:
                    count += self._extract(client, entry, page, context, region, None, None, found)
            self._done(service, operation, context, region, pages, count)

        for entry in entries:
            if not entry.parent:
                continue
            parents = found.get(entry.parent.type, [])
            count, pages_seen = 0, False
            for parent_item, parent_ctx in parents:
                params = dict(entry.params)
                missing = False
                for param, expr in entry.compiled_parent_params.items():
                    value = search(expr, {"_parent": parent_ctx})
                    if value is None:
                        missing = True
                        break
                    params[param] = value
                if missing:
                    continue
                pages = self._call(client, service, entry.operation, params, context, region)
                pages_seen = pages_seen or bool(pages)
                for page in pages:
                    count += self._extract(client, entry, page, context, region, parent_item, parent_ctx, found)
            if parents:
                self._done(service, entry.operation, context, region, [{}] if pages_seen else [], count)

    def _extract(self, client, entry, page, context, region, parent_item, parent_ctx, found) -> int:
        raw_items = search(entry.compiled["items"], page)
        if raw_items is None:
            return 0
        if not isinstance(raw_items, list):
            raw_items = [raw_items]
        added = 0
        for raw in raw_items:
            if raw is None:
                continue
            ctx = as_ctx(raw, parent_ctx)
            ident = as_str(search(entry.compiled["id"], ctx))
            tags = normalize_tags(search(entry.compiled.get("tags"), ctx)) if entry.tags else auto_tags(raw)
            name = as_str(search(entry.compiled.get("name"), ctx)) or tags.get("Name")
            if not name and ident:
                name = ident.rsplit("/", 1)[-1]
            arn = as_str(search(entry.compiled.get("arn"), ctx))
            if not arn and entry.arn_template and ident:
                arn = entry.arn_template.format(
                    partition=self.partition,
                    region=region,
                    account=self.account_id,
                    id=ident,
                    id_last=ident.rsplit("/", 1)[-1],
                )
            aws_managed = bool(search(entry.compiled.get("aws_managed_when"), ctx))
            terraform_type = entry.terraform_type
            if aws_managed and entry.aws_managed_terraform_type:
                terraform_type = entry.aws_managed_terraform_type

            item_context, status, reason = context, ItemStatus.UNCLASSIFIED, None
            if entry.region_from:
                item_region = as_str(search(entry.compiled["region_from"], ctx))
                if not item_region and entry.service == "s3" and ident:
                    item_region = self._bucket_location(client, ident, context, region)
                item_region = _s3_region(item_region) if entry.service == "s3" else item_region
                if item_region:
                    item_context = item_region
                    if item_region not in self.regions:
                        status = ItemStatus.OUT_OF_SCOPE
                        reason = f"Região {item_region} não selecionada"

            key = arn or self._fallback_key(entry.service, item_context, entry.type, ident, raw=raw)
            item = InventoryItem(
                key=key,
                service=entry.service,
                operation=entry.operation,
                context=item_context,
                source=ItemSource.CATALOG,
                resource_type=entry.type,
                terraform_type=terraform_type,
                tier=entry.tier,
                id=ident,
                name=name,
                arn=arn,
                tags=tags,
                aws_managed=aws_managed,
                parent_key=parent_item.key if parent_item else None,
                status=status,
                reason=reason,
                raw=sanitize(raw),
            )
            if self._register(item):
                added += 1
                found[entry.type].append((item, ctx))
        return added

    def _bucket_location(self, client, bucket: str, context: str, region: str) -> str | None:
        pages = self._call(client, "s3", "GetBucketLocation", {"Bucket": bucket}, context, region)
        self._done("s3", "GetBucketLocation", context, region, pages, len(pages))
        return pages[0].get("LocationConstraint") if pages else None

    def _scan_generic(self, client, service: str, region: str, context: str) -> None:
        model = client.meta.service_model
        catalog_ops = self.catalog.operations(service)
        for operation in model.operation_names:
            if operation in catalog_ops:
                continue
            reason = discovery_skip_reason(service, operation)
            if reason:
                with self._lock:
                    self._skipped_ops[(service, operation)] = reason
                continue
            op_model = model.operation_model(operation)
            params = GENERIC_PARAM_OVERRIDES.get((service, operation), {})
            required = op_model.input_shape.required_members if op_model.input_shape else []
            if required and not params:
                with self._lock:
                    self._needs_params.add((service, operation))
                continue
            pages = self._call(client, service, operation, params, context, region)
            count = 0
            public = 0
            for page in pages:
                for raw in generic_items(op_model, page):
                    ident, arn, name = generic_identity(raw)
                    if is_public_aws_arn(arn):
                        public += 1
                        continue
                    key = arn or self._fallback_key(service, context, operation, ident, raw=raw)
                    item = InventoryItem(
                        key=key,
                        service=service,
                        operation=operation,
                        context=context,
                        source=ItemSource.GENERIC,
                        id=ident,
                        name=name or auto_tags(raw).get("Name"),
                        arn=arn,
                        tags=auto_tags(raw),
                        raw=sanitize(raw),
                    )
                    if self._register(item):
                        count += 1
            if public and not count:
                with self._lock:
                    self._skipped_ops[(service, operation)] = (
                        f"catálogo público da AWS: {public} itens com ARN sem conta (não são recursos da conta)"
                    )
            self._done(service, operation, context, region, pages, count)

    def _tagging_crosscheck(self, region: str) -> None:
        try:
            client = self._client(TAGGING_SERVICE, region)
        except Exception as exc:  # noqa: BLE001
            self._record(TAGGING_SERVICE, "GetResources", region, region, CallOutcome.ERROR, 0, type(exc).__name__)
            return
        try:
            pages = self._call(client, TAGGING_SERVICE, "GetResources", {}, region, region)
        except _ServiceUnavailable:
            return
        count = 0
        for page in pages:
            for mapping in page.get("ResourceTagMappingList", []):
                arn = mapping.get("ResourceARN")
                if not arn or arn in self._arns:
                    continue
                parts = arn.split(":", 5)
                service = parts[2] if len(parts) > 2 else "desconhecido"
                item = InventoryItem(
                    key=arn,
                    service=service,
                    operation="tagging:GetResources",
                    context=region,
                    source=ItemSource.TAGGING_API,
                    id=parts[-1],
                    arn=arn,
                    tags=normalize_tags(mapping.get("Tags")),
                    name=normalize_tags(mapping.get("Tags")).get("Name"),
                )
                if self._register(item):
                    count += 1
        self._done(TAGGING_SERVICE, "GetResources", region, region, pages, count)

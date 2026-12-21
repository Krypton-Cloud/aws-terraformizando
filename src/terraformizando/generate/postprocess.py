"""Pós-processamento do HCL gerado pelo Terraform (etapa 5 do pipeline, docs/02-arquitetura.md).

1. Remove atributos ``null`` e computados (``tags_all``); listas de objetos em modo
   "attributes as blocks" (rotas, regras de SG e NACL) viram blocos aninhados sem campos vazios.
2. Valores sensíveis (``null # sensitive``) viram variáveis ``sensitive`` sem valor (D-12).
3. Troca IDs literais por referências (``vpc_id = aws_vpc.prod.id``), sem criar ciclos.
4. Extrai valores da região para variáveis: zonas de disponibilidade e CIDRs de VPC/subnet.
5. Separa em um arquivo por serviço.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from terraformizando.cloud import CloudRules, get_rules
from terraformizando.generate import hcl
from terraformizando.generate.scaffold import hcl_string
from terraformizando.generate.selection import SelectionEntry
from terraformizando.inventory.models import DEFAULT_CLOUD

#: Atributos computados que o ``generate-config-out`` ainda escreve e que só geram ruído.

#: Diagnósticos do ``terraform validate`` que o pós-processamento corrige sozinho, removendo o
#: atributo apontado (o gerador do Terraform às vezes escreve dois argumentos mutuamente exclusivos).
#: Conflitos apontam os dois lados e são resolvidos em grupo (fica um).
CONFLICT_SUMMARIES = {
    "Conflicting configuration arguments",
    "Invalid combination of arguments",
}
#: Atributos que simplesmente não podem estar no código: removidos um a um, nunca agrupados com
#: conflitos (senão ``id`` "venceria" ``subnet_id`` por ter o nome mais curto).
REMOVE_SUMMARIES = {
    "Value for unconfigurable attribute",
    # Provider 6.7x: o gerador escreve ``id = "..."``, que o schema rejeita como argumento.
    "Invalid or unknown key",
}
SELF_HEALING_SUMMARIES = CONFLICT_SUMMARIES | REMOVE_SUMMARIES
#: Diagnósticos corrigidos só quando o atributo apontado tem valor "vazio": o gerador escreve
#: ``ipv6_netmask_length = 0`` e o provider passa a exigir o argumento par (``ipv6_ipam_pool_id``).
ZERO_VALUE_SUMMARIES = {
    "Missing required argument",
    # ``private_dns_specified_domains = []`` em endpoints (conta real, 2026-12-21): mínimo de 1 item.
    "Not enough list items",
}
_ZERO_VALUES = {"0", "false", '""', "[]", "{}"}


_GOT_EMPTY = re.compile(r"\bgot\s*(0|false)?\s*$")


def _is_empty_value_error(summary: str) -> bool:
    """Validação de formato que falhou num valor vazio (``"" is not a valid CIDR block``,
    ``expected ... to be one of [...], got``): o gerador escreveu ``""`` onde a AWS não tem valor."""
    return summary.startswith('""') or bool(_GOT_EMPTY.search(summary))


#: As listas de cada nuvem (arquivos por serviço, atributos computados, tipos com CIDR, atributos que
#: viram blocos) ficam em ``CloudRules`` (``clouds/<nuvem>/rules.py``). Atributos em modo "attributes as
#: blocks": o gerador escreve ``route = [{ ... }]`` com todos os campos, inclusive ``ipv6_cidr_block = ""``,
#: que o provider rejeita no plan; na forma de blocos aninhados os campos vazios podem ser omitidos.
_EMPTY_FIELD_VALUES = {'""', "[]"}


@dataclass
class Variable:
    name: str
    description: str
    type: str = "string"
    value: str | None = None  # expressão HCL já formatada
    sensitive: bool = False


@dataclass
class ProcessedContext:
    files: dict[str, str] = field(default_factory=dict)
    variables: list[Variable] = field(default_factory=list)
    references: int = 0
    kept_literals: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)  # endereços que o Terraform não gerou


def apply_diagnostic_fixes(text: str, diagnostics: list[dict], filename: str = "generated.tf") -> tuple[str, int]:
    """Remove atributos de uma linha apontados por diagnósticos corrigíveis. Devolve (texto, nº de remoções).

    Em conflitos, o Terraform aponta os dois lados (``availability_zone`` e ``availability_zone_id``).
    Dentro do mesmo recurso, saem primeiro os valores vazios; dos restantes, fica o de nome mais curto.
    """
    lines = text.splitlines()
    targets: set[int] = set()
    conflicts: dict[int, list[tuple[int, str, str]]] = {}  # início do bloco -> [(linha, chave, valor)]
    for diag in diagnostics:
        summary = diag.get("summary") or ""
        empty_value_error = _is_empty_value_error(summary)
        if diag.get("severity") != "error" or (
            summary not in SELF_HEALING_SUMMARIES | ZERO_VALUE_SUMMARIES and not empty_value_error
        ):
            continue
        rng = diag.get("range") or {}
        if rng.get("filename", "").rsplit("/", 1)[-1] != filename:
            continue
        line_no = (rng.get("start") or {}).get("line")
        if not isinstance(line_no, int) or not 1 <= line_no <= len(lines):
            continue
        idx = line_no - 1
        match = hcl._ATTR.match(lines[idx])
        if not match or hcl._scan_depth(lines[idx], 0) != (0, None):
            continue
        value = match.group("value").strip()
        if empty_value_error and summary not in SELF_HEALING_SUMMARIES:
            if value in _ZERO_VALUES:
                targets.add(idx)
            continue
        if summary in REMOVE_SUMMARIES:
            targets.add(idx)
            continue
        if summary in ZERO_VALUE_SUMMARIES:
            if value in _ZERO_VALUES:
                targets.add(idx)
            continue
        block = next((i for i in range(idx, -1, -1) if lines[i].startswith("resource ")), 0)
        group = conflicts.setdefault(block, [])
        if all(g[0] != idx for g in group):
            group.append((idx, match.group("key"), value))
    for group in conflicts.values():
        if len(group) == 1:
            targets.add(group[0][0])
            continue
        non_zero = [g for g in group if g[2] not in _ZERO_VALUES]
        targets.update(g[0] for g in group if g[2] in _ZERO_VALUES)
        if non_zero:
            keep = min(non_zero, key=lambda g: (len(g[1]), g[0]))
            targets.update(g[0] for g in non_zero if g is not keep)
    if not targets:
        return text, 0
    kept = [line for i, line in enumerate(lines) if i not in targets]
    return "\n".join(kept) + "\n", len(targets)


def _objects_to_blocks(st: hcl.Statement) -> list[hcl.Statement] | None:
    """``key = [{a = 1}, {b = 2}]`` → blocos ``key { a = 1 }``. ``None`` se o formato não for o esperado."""
    first = st.lines[0]
    indent = first[: len(first) - len(first.lstrip())]
    if not first.rstrip().endswith("= [{") or st.lines[-1].strip() != "}]":
        return None
    objects: list[list[str]] = [[]]
    for line in st.lines[1:-1]:
        if line.strip() == "}, {":
            objects.append([])
        else:
            objects[-1].append(line)
    blocks: list[hcl.Statement] = []
    for body in objects:
        inner = [f"{indent}{st.key} {{"]
        for field_st in hcl._split_statements(body):
            if len(field_st.lines) == 1 and field_st.value in _EMPTY_FIELD_VALUES:
                continue
            inner.extend(field_st.lines)
        inner.append(f"{indent}}}")
        blocks.append(hcl.Statement(key=st.key, lines=inner, is_block=True))
    return blocks


def _attributes_to_blocks(res: hcl.Resource, rules: CloudRules) -> None:
    keys = rules.attributes_as_blocks.get(res.type)
    if not keys:
        return
    body: list[hcl.Statement] = []
    for st in res.body:
        if st.key in keys and st.is_block:
            body.append(_drop_empty_fields(st))
            continue
        converted = _objects_to_blocks(st) if st.key in keys else None
        body.extend(converted or [st])
    res.body = body


def _drop_empty_fields(st: hcl.Statement) -> hcl.Statement:
    """Bloco já aninhado (``egress { ... }``, como o gerador escreve em ``aws_default_network_acl``):
    remove os campos vazios, que o provider rejeita (``ipv6_cidr_block = ""``)."""
    inner = [st.lines[0]]
    for field_st in hcl._split_statements(st.lines[1:-1]):
        if len(field_st.lines) == 1 and field_st.value in _EMPTY_FIELD_VALUES:
            continue
        inner.extend(field_st.lines)
    inner.append(st.lines[-1])
    return hcl.Statement(key=st.key, lines=inner, is_block=True)


def _would_cycle(edges: dict[str, set[str]], src: str, dst: str) -> bool:
    """Verdadeiro se já existe caminho dst → src (adicionar src → dst fecharia um ciclo)."""
    stack, seen = [dst], set()
    while stack:
        node = stack.pop()
        if node == src:
            return True
        if node in seen:
            continue
        seen.add(node)
        stack.extend(edges.get(node, ()))
    return False


def _sensitive_to_variables(res: hcl.Resource, variables: list[Variable], rules: CloudRules) -> None:
    for st in res.body:
        if st.is_block or len(st.lines) != 1 or not hcl.is_sensitive_null(st.lines[0]):
            continue
        var_name = f"{res.type.removeprefix(rules.type_prefix)}_{res.name}_{st.key}"
        indent = st.lines[0][: len(st.lines[0]) - len(st.lines[0].lstrip())]
        st.lines = [f"{indent}{st.key} = var.{var_name}"]
        variables.append(
            Variable(
                name=var_name,
                description=f"Valor sensível de {res.address}.{st.key}. Preencha fora do controle de versão.",
                sensitive=True,
            )
        )


def _cidr_to_variable(res: hcl.Resource, variables: list[Variable], rules: CloudRules) -> None:
    if res.type not in rules.cidr_types:
        return
    st = res.get("cidr_block")
    if st is None or len(st.lines) != 1:
        return
    value = st.value
    if not re.fullmatch(r'"[0-9a-fA-F:./]+"', value):
        return
    var_name = f"{res.type.removeprefix(rules.type_prefix)}_{res.name}_cidr_block"
    indent = st.lines[0][: len(st.lines[0]) - len(st.lines[0].lstrip())]
    st.lines = [f"{indent}cidr_block = var.{var_name}"]
    variables.append(Variable(name=var_name, description=f"CIDR de {res.address}.", value=value))


def process(text: str, entries: list[SelectionEntry], context: str, cloud: str = DEFAULT_CLOUD) -> ProcessedContext:
    rules = get_rules(cloud)
    out = ProcessedContext()
    by_address = {e.address: e for e in entries}
    # Ordem da seleção, não a do arquivo gerado: o ``generate-config-out`` muda a ordem dos recursos a
    # cada execução, e dela dependem o lado que vira literal num ciclo e a ordem das variáveis.
    order = {e.address: i for i, e in enumerate(entries)}
    resources = sorted(
        (r for r in hcl.parse_resources(text) if r.address in by_address), key=lambda r: order[r.address]
    )
    generated = {r.address for r in resources}
    out.missing = [e.address for e in entries if e.address not in generated]

    id_to_address = {e.source_id: e.address for e in entries if e.source_id and e.address in generated}
    region = None if context == "global" else context
    az_pattern = rules.zone_pattern(region) if region else None

    # 1-2. Limpeza e sensíveis
    for res in resources:
        for key in rules.computed_attributes:
            res.remove(key)
        # Provider 6.x: argumento ``region`` por recurso. Igual à região do contexto, é redundante e
        # impediria replicar o diretório para outra região.
        region_attr = res.get("region")
        if region_attr is not None and region and region_attr.value == f'"{region}"':
            res.remove("region")
        _sensitive_to_variables(res, out.variables, rules)
        _attributes_to_blocks(res, rules)
        for st in res.body:
            st.lines = hcl.strip_null_lines(st.lines)
        res.body = [st for st in res.body if st.lines]

    # 3. Referências sem ciclos
    edges: dict[str, set[str]] = {}
    for res in resources:
        own_id = by_address[res.address].source_id
        mapping: dict[str, str] = {}
        for st in res.body:
            for content in hcl.iter_code_literals(st.lines):
                target = id_to_address.get(content)
                if not target or content == own_id or content in mapping:
                    continue
                if _would_cycle(edges, res.address, target):
                    out.kept_literals.append(f"{res.address} → {content} (evita ciclo)")
                    continue
                edges.setdefault(res.address, set()).add(target)
                mapping[content] = f"{target}.id"
        if mapping:
            for st in res.body:
                st.lines, used = hcl.replace_literals(st.lines, mapping)
                out.references += len(used)

    # 4. Valores da região
    for res in resources:
        _cidr_to_variable(res, out.variables, rules)
        if az_pattern:
            for st in res.body:
                zones: dict[str, str] = {}
                for content in hcl.iter_code_literals(st.lines):
                    match = az_pattern.match(content)
                    if match:
                        zones[content] = f'"${{var.region}}{match.group(1)}"'
                if zones:
                    st.lines, _ = hcl.replace_literals(st.lines, zones)

    # 5. Um arquivo por serviço, na ordem da seleção
    for res in resources:
        entry = by_address[res.address]
        filename = rules.service_files.get((entry.service, entry.tier or 0), f"{entry.service}.tf")
        header = (
            "" if filename in out.files else f"# {rules.file_titles.get(filename, filename.removesuffix('.tf'))}\n\n"
        )
        out.files[filename] = out.files.get(filename, "") + header + res.render() + "\n\n"
    out.files = {name: body.rstrip() + "\n" for name, body in out.files.items()}
    return out


def render_variables(variables: list[Variable], cloud: str = DEFAULT_CLOUD) -> str:
    description = get_rules(cloud).region_description
    blocks = [f'variable "region" {{\n  description = {hcl_string(description)}\n  type        = string\n}}']
    for var in variables:
        lines = [
            f'variable "{var.name}" {{',
            f"  description = {hcl_string(var.description)}",
            f"  type        = {var.type}",
        ]
        if var.sensitive:
            lines += ["  sensitive   = true", "  default     = null"]
        lines.append("}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + "\n"


def render_tfvars(context_region: str, variables: list[Variable]) -> str:
    lines = [f"region = {hcl_string(context_region)}"]
    plain = [v for v in variables if not v.sensitive and v.value is not None]
    if plain:
        lines.append("")
        lines += [f"{v.name} = {v.value}" for v in plain]
    secret = [v for v in variables if v.sensitive]
    if secret:
        lines += ["", "# Valores sensíveis (D-12): preencha por variável de ambiente TF_VAR_<nome> ou num"]
        lines += ["# arquivo fora do controle de versão. Vazio, o Terraform mantém o valor atual."]
        lines += [f'# {v.name} = ""' for v in secret]
    return "\n".join(lines) + "\n"

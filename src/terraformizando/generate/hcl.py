"""Leitura e edição do HCL gerado pelo ``terraform plan -generate-config-out``.

O arquivo gerado pelo Terraform é regular: blocos ``resource "tipo" "nome" { ... }`` no nível
superior, um atributo por linha (``chave = valor``), valores de várias linhas balanceados por
colchetes/chaves e, às vezes, heredocs. Este módulo faz uma análise léxica mínima (strings,
interpolações, heredocs e comentários) para separar blocos e instruções sem depender de
substituição cega de texto.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_HEADER = re.compile(r'^resource\s+"(?P<type>[\w-]+)"\s+"(?P<name>[\w-]+)"\s*\{\s*$')
_ATTR = re.compile(r"^\s*(?P<key>[\w-]+)\s*=\s*(?P<value>.*)$")
_BLOCK_OPEN = re.compile(r"^\s*(?P<key>[\w-]+)\s*\{\s*$")
_HEREDOC = re.compile(r"<<-?(?P<tag>[A-Za-z_][A-Za-z0-9_]*)\s*$")
_GENERATED_FROM = re.compile(r'^#\s*__generated__ by Terraform from "(?P<id>.*)"\s*$')


def _scan_depth(line: str, depth: int) -> tuple[int, str | None]:
    """Atualiza a profundidade de ``{[(`` fora de strings e devolve a tag de heredoc aberta, se houver."""
    i, n = 0, len(line)
    in_str = False
    interp = 0  # profundidade de ${ ... } dentro de string
    while i < n:
        ch = line[i]
        if in_str:
            if ch == "\\":
                i += 2
                continue
            if interp:
                if ch == "{":
                    interp += 1
                elif ch == "}":
                    interp -= 1
            elif ch == "$" and line.startswith("${", i):
                interp = 1
                i += 2
                continue
            elif ch == '"':
                in_str = False
        else:
            if ch == '"':
                in_str = True
            elif ch == "#" or line.startswith("//", i):
                break
            elif ch in "{[(":
                depth += 1
            elif ch in "}])":
                depth -= 1
        i += 1
    match = None if in_str else _HEREDOC.search(line)
    return depth, (match.group("tag") if match else None)


@dataclass
class Statement:
    """Instrução no corpo de um recurso: atributo (``key = ...``) ou bloco aninhado (``key { ... }``)."""

    key: str
    lines: list[str]
    is_block: bool = False

    @property
    def text(self) -> str:
        return "\n".join(self.lines)

    @property
    def value(self) -> str:
        """Valor bruto de um atributo de uma linha (sem comentário final)."""
        match = _ATTR.match(self.lines[0])
        return match.group("value").strip() if match else ""


@dataclass
class Resource:
    type: str
    name: str
    import_id: str | None = None
    body: list[Statement] = field(default_factory=list)

    @property
    def address(self) -> str:
        return f"{self.type}.{self.name}"

    def get(self, key: str) -> Statement | None:
        return next((s for s in self.body if s.key == key), None)

    def remove(self, key: str) -> bool:
        before = len(self.body)
        self.body = [s for s in self.body if s.key != key]
        return len(self.body) != before

    def render(self) -> str:
        lines = [f'resource "{self.type}" "{self.name}" {{']
        for st in self.body:
            lines.extend(st.lines)
        lines.append("}")
        return "\n".join(lines)


def _split_statements(lines: list[str]) -> list[Statement]:
    """Divide as linhas do corpo de um bloco em instruções do primeiro nível."""
    out: list[Statement] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("//"):
            i += 1
            continue
        block = _BLOCK_OPEN.match(line)
        attr = None if block else _ATTR.match(line)
        key = (block or attr).group("key") if (block or attr) else stripped
        chunk = [line]
        depth, heredoc = _scan_depth(line, 0)
        i += 1
        while i < len(lines) and (depth > 0 or heredoc):
            current = lines[i]
            chunk.append(current)
            if heredoc:
                if current.strip() == heredoc:
                    heredoc = None
            else:
                depth, heredoc = _scan_depth(current, depth)
            i += 1
        out.append(Statement(key=key, lines=chunk, is_block=bool(block)))
    return out


def parse_resources(text: str) -> list[Resource]:
    """Extrai os blocos ``resource`` de um arquivo gerado; o restante (comentários) é descartado."""
    resources: list[Resource] = []
    lines = text.splitlines()
    pending_id: str | None = None
    i = 0
    while i < len(lines):
        line = lines[i]
        gen = _GENERATED_FROM.match(line.strip())
        if gen:
            pending_id = gen.group("id")
            i += 1
            continue
        header = _HEADER.match(line.strip())
        if not header:
            i += 1
            continue
        depth, heredoc = 1, None
        body: list[str] = []
        i += 1
        while i < len(lines):
            current = lines[i]
            if heredoc:
                body.append(current)
                if current.strip() == heredoc:
                    heredoc = None
                i += 1
                continue
            depth, heredoc = _scan_depth(current, depth)
            if depth == 0:
                i += 1
                break
            body.append(current)
            i += 1
        resources.append(
            Resource(
                type=header.group("type"),
                name=header.group("name"),
                import_id=pending_id,
                body=_split_statements(body),
            )
        )
        pending_id = None
    return resources


def iter_string_literals(line: str):
    """Gera ``(início, fim, conteúdo)`` de cada string literal simples (sem interpolação) da linha."""
    i, n = 0, len(line)
    while i < n:
        ch = line[i]
        if ch == "#" or line.startswith("//", i):
            return
        if ch != '"':
            i += 1
            continue
        start = i
        i += 1
        has_interp = False
        while i < n:
            c = line[i]
            if c == "\\":
                i += 2
                continue
            if c == "$" and line.startswith("${", i):
                has_interp = True
            if c == '"':
                break
            i += 1
        end = i + 1
        if not has_interp:
            yield start, end, line[start + 1 : i]
        i = end


def iter_code_literals(lines: list[str]):
    """Conteúdo das strings literais das linhas, ignorando o corpo de heredocs."""
    heredoc: str | None = None
    for line in lines:
        if heredoc:
            if line.strip() == heredoc:
                heredoc = None
            continue
        for _start, _end, content in iter_string_literals(line):
            yield content
        _, heredoc = _scan_depth(line, 0)


def replace_literals(lines: list[str], mapping: dict[str, str]) -> tuple[list[str], set[str]]:
    """Troca strings literais cujo conteúdo é exatamente uma chave de ``mapping`` pela expressão.

    Heredocs são preservados. Devolve as novas linhas e o conjunto de chaves substituídas.
    """
    out: list[str] = []
    used: set[str] = set()
    heredoc: str | None = None
    for line in lines:
        if heredoc:
            out.append(line)
            if line.strip() == heredoc:
                heredoc = None
            continue
        pieces: list[str] = []
        last = 0
        for start, end, content in iter_string_literals(line):
            if content in mapping:
                pieces.append(line[last:start])
                pieces.append(mapping[content])
                used.add(content)
                last = end
        pieces.append(line[last:])
        new_line = "".join(pieces)
        out.append(new_line)
        _, heredoc = _scan_depth(new_line, 0)
    return out, used


def is_null_attribute(line: str) -> bool:
    match = _ATTR.match(line)
    if not match:
        return False
    value = match.group("value").strip()
    return value == "null" or value.startswith("null #") or value.startswith("null //")


def is_sensitive_null(line: str) -> bool:
    match = _ATTR.match(line)
    return bool(match) and re.match(r"null\s*#\s*sensitive", match.group("value").strip()) is not None


def strip_null_lines(lines: list[str]) -> list[str]:
    """Remove atributos ``= null`` de uma linha em qualquer nível (fora de heredocs)."""
    out: list[str] = []
    heredoc: str | None = None
    for line in lines:
        if heredoc:
            out.append(line)
            if line.strip() == heredoc:
                heredoc = None
            continue
        if is_null_attribute(line):
            continue
        out.append(line)
        _, heredoc = _scan_depth(line, 0)
    return out

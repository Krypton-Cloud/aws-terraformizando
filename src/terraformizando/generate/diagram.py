"""Diagramas PNG/SVG (RF-09, A-16): orquestração comum a todas as nuvens.

Cada nuvem diz o que desenhar em cada contexto (``CloudRules.diagram_targets``) e como (ícones e
topologia, em ``clouds/<nuvem>/diagram.py``). Aqui ficam o diretório de saída, a checagem do
Graphviz, o SVG portátil e a regra de que uma falha de diagrama nunca derruba a geração. Sem
Graphviz (``dot``) os diagramas são pulados com aviso e o README mantém só o Mermaid.
"""

from __future__ import annotations

import base64
import logging
import re
import shutil
from pathlib import Path

from terraformizando.cloud import get_rules
from terraformizando.generate.selection import Selection

log = logging.getLogger(__name__)

DIAGRAMS_DIR = "diagrams"
FORMATS = ("png", "svg")


def slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", text).strip("-") or "x"


def wrap(text: str, width: int = 16) -> str:
    """Quebra nomes longos nos ``_``/``-`` para os rótulos não se sobreporem (nomes reais passam de 25 caracteres)."""
    lines: list[str] = []
    current = ""
    for part in re.split(r"(?<=[_-])", text):
        if current and len(current) + len(part) > width:
            lines.append(current)
            current = part
        else:
            current += part
    if current:
        lines.append(current)
    return "\n".join(lines)


def embed_svg_images(svg_path: Path) -> None:
    """O SVG do Graphviz aponta para os ícones dentro do site-packages; embute-os em base64 para portabilidade."""
    if not svg_path.exists():
        return
    text = svg_path.read_text(encoding="utf-8")

    def inline(match: re.Match) -> str:
        attr, href = match.group(1), match.group(2)
        icon = Path(href)
        if not icon.is_file():
            return match.group(0)
        data = base64.b64encode(icon.read_bytes()).decode("ascii")
        return f'{attr}="data:image/png;base64,{data}"'

    svg_path.write_text(re.sub(r'((?:xlink:)?href)="(/[^"]+\.png)"', inline, text), encoding="utf-8")


def graphviz_available() -> bool:
    return shutil.which("dot") is not None


def render_diagrams(run_dir: Path, selection: Selection, raw_by_key: dict[str, dict]) -> dict[str, list[Path]]:
    """Gera os diagramas; devolve ``{contexto: [arquivos png]}``. Falhas viram aviso, nunca interrompem a geração."""
    if not graphviz_available():
        log.warning("Graphviz (dot) não encontrado: diagramas PNG/SVG não gerados (o README mantém o Mermaid).")
        return {}
    rules = get_rules(selection.cloud)
    out_dir = run_dir / DIAGRAMS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    produced: dict[str, list[Path]] = {}
    for context in selection.contexts():
        targets = rules.diagram_targets(context, selection.for_context(context), raw_by_key)
        files: list[Path] = []
        for suffix, render in targets:
            base = out_dir / f"{slug(context)}-{slug(suffix)}"
            try:
                render(base)
            except Exception as exc:  # noqa: BLE001 - diagrama é complementar, nunca derruba a geração
                log.warning("Diagrama %s não gerado: %s", base.name, exc)
                continue
            embed_svg_images(base.with_suffix(".svg"))
            files.append(base.with_suffix(".png"))
        if files:
            produced[context] = files
    return produced

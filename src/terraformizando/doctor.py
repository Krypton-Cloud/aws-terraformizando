"""Verificação de pré-requisitos locais (``tfz doctor``)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import boto3

MIN_PYTHON = (3, 12)
MIN_TERRAFORM = (1, 17, 1)


class CheckStatus(StrEnum):
    OK = "ok"
    WARN = "warn"
    FAIL = "fail"


@dataclass
class Check:
    name: str
    status: CheckStatus
    detail: str


def _version_tuple(text: str) -> tuple[int, ...] | None:
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", text)
    return tuple(int(x) for x in match.groups()) if match else None


def _run(cmd: list[str]) -> str | None:
    if not shutil.which(cmd[0]):
        return None
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return (proc.stdout or "") + (proc.stderr or "")


_VALID_SECTION = re.compile(r"^(default|profile .+|sso-session .+|services .+|plugins)$")


def ignored_config_sections(config: Path) -> list[str]:
    """Seções do ``~/.aws/config`` que a AWS CLI/boto3 não tratam como perfil (ex.: ``[cliente]``)."""
    if not config.exists():
        return []
    sections = re.findall(r"^\s*\[([^\]]+)\]", config.read_text(errors="replace"), flags=re.MULTILINE)
    return [f"[{s.strip()}]" for s in sections if not _VALID_SECTION.match(s.strip())]


def run_checks() -> list[Check]:
    checks: list[Check] = []

    py = sys.version_info
    checks.append(
        Check(
            "Python",
            CheckStatus.OK if py[:2] >= MIN_PYTHON else CheckStatus.FAIL,
            f"{py.major}.{py.minor}.{py.micro} (mínimo {'.'.join(map(str, MIN_PYTHON))})",
        )
    )
    checks.append(Check("boto3", CheckStatus.OK, boto3.__version__))

    out = _run(["aws", "--version"])
    if out is None:
        checks.append(Check("AWS CLI", CheckStatus.FAIL, "não encontrada no PATH (necessária para aws sso login)"))
    elif "aws-cli/2." in out:
        checks.append(Check("AWS CLI", CheckStatus.OK, out.split()[0]))
    else:
        checks.append(Check("AWS CLI", CheckStatus.FAIL, f"versão 2 necessária ({out.split()[0]})"))

    config = Path(os.environ.get("AWS_CONFIG_FILE", Path.home() / ".aws" / "config")).expanduser()
    checks.append(
        Check(
            "~/.aws/config",
            CheckStatus.OK if config.exists() else CheckStatus.FAIL,
            str(config) if config.exists() else f"{config} não existe",
        )
    )
    ignored = ignored_config_sections(config)
    if ignored:
        checks.append(
            Check(
                "Seções ignoradas",
                CheckStatus.WARN,
                f"{', '.join(ignored)} em {config.name} não são perfis válidos e serão ignoradas "
                "(use [profile <nome>] ou [sso-session <nome>])",
            )
        )

    out = _run(["terraform", "version"])
    if out is None:
        checks.append(Check("Terraform", CheckStatus.WARN, "não encontrado (necessário a partir da Fase 2)"))
    else:
        version = _version_tuple(out)
        ok = version is not None and version >= MIN_TERRAFORM
        checks.append(
            Check(
                "Terraform",
                CheckStatus.OK if ok else CheckStatus.WARN,
                f"{'.'.join(map(str, version or ()))} (mínimo {'.'.join(map(str, MIN_TERRAFORM))})",
            )
        )

    out = _run(["tflint", "--version"])
    checks.append(
        Check(
            "tflint",
            CheckStatus.OK if out else CheckStatus.WARN,
            (out or "").splitlines()[0] if out else "não encontrado (necessário a partir da Fase 2)",
        )
    )

    out = _run(["dot", "-V"])
    checks.append(
        Check(
            "Graphviz (dot)",
            CheckStatus.OK if out else CheckStatus.WARN,
            out.strip().splitlines()[0] if out else "não encontrado (necessário para os diagramas, Fase 2)",
        )
    )
    return checks

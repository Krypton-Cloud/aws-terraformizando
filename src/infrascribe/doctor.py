"""Verificação de pré-requisitos locais (``iscribe doctor``)."""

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

from infrascribe import env
from infrascribe.generate import versions

MIN_PYTHON = (3, 12)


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


def _versioned(name: str, output: str | None, expected: str, required: bool) -> Check:
    """OK na versão de referência; aviso em outra versão ou ausente (falha se ``required`` e abaixo do mínimo)."""
    if output is None:
        return Check(name, CheckStatus.WARN, f"não encontrado (referência {expected})")
    found = _version_tuple(output)
    shown = ".".join(map(str, found or ())) or output.splitlines()[0]
    if found == versions.as_tuple(expected):
        return Check(name, CheckStatus.OK, shown)
    if required and found is not None and found < (versions.as_tuple(versions.TERRAFORM_MIN_VERSION) or ()):
        return Check(name, CheckStatus.FAIL, f"{shown} (mínimo {versions.TERRAFORM_MIN_VERSION})")
    return Check(name, CheckStatus.WARN, f"{shown} (referência {expected}: o resultado pode variar)")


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
            str(config)
            if config.exists()
            else f"{config} não existe"
            + (" (monte o ~/.aws do host: -v ~/.aws:/home/iscribe/.aws)" if versions.runtime().in_image else ""),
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

    checks.append(_versioned("Terraform", _run(["terraform", "version"]), versions.TERRAFORM_VERSION, True))
    checks.append(_versioned("tflint", _run(["tflint", "--version"]), versions.TFLINT_VERSION, False))

    out = _run(["dot", "-V"])
    checks.append(
        Check(
            "Graphviz (dot)",
            CheckStatus.OK if out else CheckStatus.WARN,
            out.strip().splitlines()[0] if out else "não encontrado (diagramas PNG/SVG pulados)",
        )
    )

    lock = env.get("TERRAFORM_LOCK_FILE")
    checks.append(
        Check(
            "Lock do provider",
            CheckStatus.OK if lock and Path(lock).is_file() else CheckStatus.WARN,
            f"{versions.AWS_PROVIDER_SOURCE} {versions.AWS_PROVIDER_VERSION} ({lock})"
            if lock and Path(lock).is_file()
            else f"sem lock de referência: o init baixa {versions.AWS_PROVIDER_SOURCE} {versions.AWS_PROVIDER_VERSION}",
        )
    )
    rt = versions.runtime()
    checks.append(Check("Ambiente", CheckStatus.OK if rt.in_image else CheckStatus.WARN, rt.describe()))
    return checks

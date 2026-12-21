"""Execução do Terraform com trava de somente leitura (A-05, A-13, A-14).

Só subcomandos que não alteram a infraestrutura nem o state são permitidos. ``apply``,
``destroy``, ``import``, ``state``, ``taint`` e qualquer outro são recusados antes de executar.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

ALLOWED_SUBCOMMANDS = frozenset({"version", "init", "plan", "show", "validate", "fmt", "providers"})
FORBIDDEN_FLAGS = frozenset({"-auto-approve", "-destroy", "-refresh-only"})
#: Credenciais estáticas no ambiente teriam precedência sobre o perfil validado e poderiam apontar
#: para outra conta. O Terraform recebe apenas ``AWS_PROFILE``.
_STRIPPED_ENV = (
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "AWS_SESSION_TOKEN",
    "AWS_SECURITY_TOKEN",
    "AWS_DEFAULT_PROFILE",
)


class TerraformNotAllowed(RuntimeError):
    """Tentativa de executar um comando do Terraform que pode alterar algo."""


class TerraformNotFound(RuntimeError):
    pass


@dataclass
class TerraformResult:
    args: list[str]
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0

    def json(self):
        return json.loads(self.stdout)


def check_allowed(args: list[str]) -> None:
    if not args:
        raise TerraformNotAllowed("comando vazio")
    sub = args[0]
    if sub not in ALLOWED_SUBCOMMANDS:
        raise TerraformNotAllowed(f"'terraform {sub}' não é permitido: a ferramenta é somente leitura")
    bad = [a for a in args[1:] if a.split("=", 1)[0] in FORBIDDEN_FLAGS]
    if bad:
        raise TerraformNotAllowed(f"flag não permitida: {', '.join(bad)}")


class Terraform:
    """Executa o Terraform num diretório, com o perfil AWS validado."""

    def __init__(self, workdir: Path, profile: str | None, binary: str | None = None, timeout: int = 1800):
        self.workdir = workdir
        self.profile = profile
        self.binary = binary or shutil.which("terraform")
        self.timeout = timeout

    def env(self) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if k not in _STRIPPED_ENV}
        if self.profile:
            env["AWS_PROFILE"] = self.profile
        env["TF_IN_AUTOMATION"] = "1"
        env["TF_INPUT"] = "0"
        env.setdefault("CHECKPOINT_DISABLE", "1")
        return env

    def run(self, *args: str) -> TerraformResult:
        argv = list(args)
        check_allowed(argv)
        if not self.binary:
            raise TerraformNotFound("terraform não encontrado no PATH (veja 'iscribe doctor')")
        log.info("terraform %s (em %s)", " ".join(argv), self.workdir)
        proc = subprocess.run(
            [self.binary, *argv],
            cwd=self.workdir,
            env=self.env(),
            capture_output=True,
            text=True,
            timeout=self.timeout,
            check=False,
        )
        if proc.returncode != 0:
            log.info("terraform %s terminou com código %d: %s", argv[0], proc.returncode, proc.stderr[-2000:])
        return TerraformResult(argv, proc.returncode, proc.stdout, proc.stderr)

    def version(self) -> str | None:
        try:
            result = self.run("version", "-json")
        except TerraformNotFound:
            return None
        if not result.ok:
            return None
        return result.json().get("terraform_version")

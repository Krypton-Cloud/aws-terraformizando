"""Validação do código gerado (A-14): fmt, validate, tflint e plan. Nunca apply."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from terraformizando.generate.scaffold import tfvars_name
from terraformizando.generate.terraform import Terraform

VALIDATION_FILE = "validation-report.md"


class StepStatus(StrEnum):
    OK = "ok"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass
class Step:
    name: str
    status: StepStatus
    detail: str = ""


@dataclass
class PlanSummary:
    to_import: int = 0
    to_add: int = 0
    to_change: int = 0
    to_destroy: int = 0
    divergences: list[str] = field(default_factory=list)

    @property
    def clean(self) -> bool:
        return self.to_add == 0 and self.to_change == 0 and self.to_destroy == 0

    def __str__(self) -> str:
        return (
            f"{self.to_import} to import, {self.to_add} to add, "
            f"{self.to_change} to change, {self.to_destroy} to destroy"
        )


@dataclass
class ContextValidation:
    context: str
    steps: list[Step] = field(default_factory=list)
    plan: PlanSummary | None = None
    expected_imports: int = 0

    @property
    def ok(self) -> bool:
        if any(s.status is StepStatus.FAILED for s in self.steps):
            return False
        return self.plan is not None and self.plan.clean and self.plan.to_import == self.expected_imports


def summarize_plan(plan_json: dict) -> PlanSummary:
    """Conta ações a partir de ``terraform show -json tfplan``."""
    summary = PlanSummary()
    for rc in plan_json.get("resource_changes") or []:
        change = rc.get("change") or {}
        actions = change.get("actions") or []
        address = rc.get("address", "?")
        if change.get("importing") is not None:
            summary.to_import += 1
        if "create" in actions:
            summary.to_add += 1
        if "update" in actions:
            summary.to_change += 1
            summary.divergences.append(f"{address}: alteraria {', '.join(_changed_keys(change)) or 'atributos'}")
        if "delete" in actions:
            summary.to_destroy += 1
            if "create" in actions:
                summary.divergences.append(f"{address}: seria recriado")
            else:
                summary.divergences.append(f"{address}: seria destruído")
        elif "create" in actions:
            summary.divergences.append(f"{address}: seria criado (não existe ou não foi importado)")
    return summary


def _changed_keys(change: dict) -> list[str]:
    before = change.get("before") or {}
    after = change.get("after") or {}
    unknown = change.get("after_unknown") or {}
    keys = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k) and not unknown.get(k))
    return keys[:8]


def _first_error(text: str) -> str:
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("Error:") or line.startswith("│ Error:"):
            return line.lstrip("│ ").strip()
    return text.strip().splitlines()[-1] if text.strip() else ""


def validate_context(directory: Path, context: str, profile: str | None, expected_imports: int) -> ContextValidation:
    tf = Terraform(directory, profile)
    result = ContextValidation(context=context, expected_imports=expected_imports)
    var_file = f"-var-file={tfvars_name(context)}"

    fmt = tf.run("fmt", "-check", "-recursive")
    result.steps.append(
        Step("terraform fmt -check", StepStatus.OK if fmt.ok else StepStatus.FAILED, fmt.stdout.strip())
    )

    val = tf.run("validate", "-no-color")
    result.steps.append(
        Step("terraform validate", StepStatus.OK if val.ok else StepStatus.FAILED, _first_error(val.stderr))
    )

    tflint = shutil.which("tflint")
    if tflint:
        subprocess.run([tflint, "--init"], cwd=directory, capture_output=True, check=False)
        lint = subprocess.run(
            [tflint, "--no-color", f"--var-file={tfvars_name(context)}"],
            cwd=directory,
            capture_output=True,
            text=True,
            check=False,
        )
        detail = (lint.stdout or lint.stderr).strip().splitlines()
        result.steps.append(
            Step("tflint", StepStatus.OK if lint.returncode == 0 else StepStatus.FAILED, " ".join(detail[:3]))
        )
    else:
        result.steps.append(Step("tflint", StepStatus.SKIPPED, "tflint não instalado"))

    if not val.ok:
        result.steps.append(Step("terraform plan", StepStatus.SKIPPED, "validate falhou"))
        return result

    plan = tf.run("plan", "-input=false", "-lock=false", "-no-color", var_file, "-out=tfplan")
    if not plan.ok:
        result.steps.append(Step("terraform plan", StepStatus.FAILED, _first_error(plan.stderr)))
        return result
    show = tf.run("show", "-json", "tfplan")
    (directory / "tfplan").unlink(missing_ok=True)
    if not show.ok:
        result.steps.append(Step("terraform plan", StepStatus.FAILED, _first_error(show.stderr)))
        return result
    result.plan = summarize_plan(show.json())
    status = StepStatus.OK if result.plan.clean and result.plan.to_import == expected_imports else StepStatus.FAILED
    result.steps.append(Step("terraform plan", status, str(result.plan)))
    return result


_ICONS = {StepStatus.OK: "✅", StepStatus.FAILED: "❌", StepStatus.SKIPPED: "⏭️"}


def render_report(results: list[ContextValidation]) -> str:
    lines = [
        "# Relatório de validação",
        "",
        "Resultado esperado em cada contexto: `N to import, 0 to add, 0 to change, 0 to destroy`.",
        "",
    ]
    for res in results:
        icon = "✅" if res.ok else "❌"
        lines += [f"## {res.context} {icon}", "", "| Etapa | Resultado | Detalhe |", "|---|---|---|"]
        for step in res.steps:
            detail = step.detail.replace("|", "\\|").replace("\n", " ")
            lines.append(f"| {step.name} | {_ICONS[step.status]} {step.status} | {detail} |")
        if res.plan and res.plan.to_import != res.expected_imports:
            lines += ["", f"Importações esperadas: {res.expected_imports}; o plan mostrou {res.plan.to_import}."]
        if res.plan and res.plan.divergences:
            lines += ["", "### Divergências", ""]
            lines += [f"- {d}" for d in res.plan.divergences]
        lines.append("")
    return "\n".join(lines)

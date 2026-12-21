"""Pipeline de conversão por contexto (A-13), validação (A-14) e documentação (RF-08/RF-09)."""

from __future__ import annotations

import json
import logging
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from infrascribe import PRODUCT_NAME
from infrascribe.generate import postprocess, scaffold, versions
from infrascribe.generate.diagram import render_diagrams
from infrascribe.generate.readme import render_readme
from infrascribe.generate.selection import Selection, SelectionEntry
from infrascribe.generate.terraform import Terraform
from infrascribe.generate.validate import VALIDATION_FILE, ContextValidation, render_report, validate_context
from infrascribe.inventory.models import DiscoveryResult

log = logging.getLogger(__name__)

GENERATED_FILE = "generated.tf"
MAX_HEALING_ROUNDS = 5

Progress = Callable[[str, str], None]  # (contexto, etapa)


@dataclass
class ContextOutcome:
    context: str
    directory: Path
    resources: int = 0
    error: str | None = None
    missing: list[str] = field(default_factory=list)
    kept_literals: list[str] = field(default_factory=list)
    healed: int = 0
    references: int = 0
    variables: int = 0


@dataclass
class GenerationReport:
    run_dir: Path
    contexts: list[ContextOutcome] = field(default_factory=list)
    validations: list[ContextValidation] = field(default_factory=list)
    terraform_version: str | None = None
    diagrams: dict[str, list[Path]] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        if any(c.error for c in self.contexts):
            return False
        return bool(self.validations) and all(v.ok for v in self.validations)


def _first_error(text: str) -> str:
    for line in text.splitlines():
        stripped = line.strip().lstrip("│").strip()
        if stripped.startswith("Error:"):
            return stripped
    return text.strip().splitlines()[-1] if text.strip() else "erro desconhecido"


def _clean_dir(directory: Path) -> None:
    if not directory.exists():
        return
    for pattern in ("*.tf", "*.tfvars", "tfplan", ".terraform.lock.hcl", ".tflint.hcl"):
        for path in directory.glob(pattern):
            path.unlink()


def generate_context(
    run_dir: Path, context: str, entries: list[SelectionEntry], selection: Selection, profile: str | None
) -> ContextOutcome:
    directory = scaffold.context_dir(run_dir, context)
    outcome = ContextOutcome(context=context, directory=directory)
    _clean_dir(directory)
    scaffold.write_scaffold(
        directory, context, entries, cloud=selection.cloud, state_key=f"{selection.scope_id}/{context}"
    )
    tf = Terraform(directory, profile)
    var_file = f"-var-file={scaffold.tfvars_name(context)}"

    init = tf.run("init", "-input=false", "-no-color")
    if not init.ok:
        outcome.error = f"terraform init: {_first_error(init.stderr)}"
        return outcome

    generated = directory / GENERATED_FILE
    plan = tf.run(
        "plan", "-input=false", "-lock=false", "-no-color", var_file, f"-generate-config-out={GENERATED_FILE}"
    )
    if not generated.exists():
        outcome.error = f"terraform plan -generate-config-out: {_first_error(plan.stderr)}"
        return outcome

    # Autocorreção: o gerador do Terraform às vezes escreve argumentos mutuamente exclusivos.
    for _ in range(MAX_HEALING_ROUNDS):
        val = tf.run("validate", "-json", "-no-color")
        try:
            diagnostics = json.loads(val.stdout).get("diagnostics") or []
        except json.JSONDecodeError:
            break
        text, removed = postprocess.apply_diagnostic_fixes(generated.read_text(encoding="utf-8"), diagnostics)
        if not removed:
            break
        generated.write_text(text, encoding="utf-8")
        outcome.healed += removed

    processed = postprocess.process(generated.read_text(encoding="utf-8"), entries, context, selection.cloud)
    generated.unlink()
    for name, body in processed.files.items():
        (directory / name).write_text(body, encoding="utf-8")
    (directory / "variables.tf").write_text(
        postprocess.render_variables(processed.variables, selection.cloud), encoding="utf-8"
    )
    (directory / scaffold.tfvars_name(context)).write_text(
        postprocess.render_tfvars(scaffold.context_region(context, selection.cloud), processed.variables),
        encoding="utf-8",
    )
    if processed.missing:
        kept = [e for e in entries if e.address not in processed.missing]
        (directory / "imports.tf").write_text(scaffold.render_imports(kept), encoding="utf-8")
    tf.run("fmt", "-recursive")

    outcome.resources = len(entries) - len(processed.missing)
    outcome.missing = processed.missing
    outcome.kept_literals = processed.kept_literals
    outcome.references = processed.references
    outcome.variables = len(processed.variables)
    return outcome


class TerraformVersionMismatch(RuntimeError):
    """Terraform diferente do de referência com ``ISCRIBE_STRICT_VERSIONS`` ligado (imagem oficial)."""


def run_generation(
    run_dir: Path,
    selection: Selection,
    result: DiscoveryResult,
    profile: str | None,
    validate: bool = True,
    git_init: bool = False,
    progress: Progress | None = None,
) -> GenerationReport:
    report = GenerationReport(run_dir=run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    report.terraform_version = Terraform(run_dir, profile).version()
    mismatch = versions.terraform_mismatch(report.terraform_version)
    if mismatch:
        if versions.strict_versions():
            raise TerraformVersionMismatch(mismatch)
        log.warning(mismatch)
        report.warnings.append(mismatch)
    notify = progress or (lambda _ctx, _step: None)

    for context in selection.contexts():
        entries = selection.for_context(context)
        notify(context, "gerando código")
        outcome = generate_context(run_dir, context, entries, selection, profile)
        report.contexts.append(outcome)
        if outcome.error:
            log.error("Contexto %s: %s", context, outcome.error)
            continue
        if validate:
            notify(context, "validando")
            report.validations.append(validate_context(outcome.directory, context, profile, outcome.resources))

    inventory = run_dir / "inventory"
    inventory.mkdir(parents=True, exist_ok=True)
    if report.validations:
        (inventory / VALIDATION_FILE).write_text(render_report(report.validations), encoding="utf-8")
    (run_dir / ".gitignore").write_text(scaffold.GITIGNORE, encoding="utf-8")
    notify("diagramas", "desenhando")
    raw_by_key = {i.key: i.raw for i in result.items if isinstance(i.raw, dict)}
    report.diagrams = render_diagrams(run_dir, selection, raw_by_key)
    (run_dir / "README.md").write_text(
        render_readme(
            selection,
            result,
            report.validations,
            report.terraform_version,
            datetime.now(UTC),
            diagrams={ctx: [f.relative_to(run_dir) for f in files] for ctx, files in report.diagrams.items()},
        ),
        encoding="utf-8",
    )
    if git_init:
        _git_init(run_dir)
    return report


def revalidate(run_dir: Path, selection: Selection, profile: str | None) -> list[ContextValidation]:
    results = []
    for context in selection.contexts():
        directory = scaffold.context_dir(run_dir, context)
        if not directory.exists():
            continue
        imports = (directory / "imports.tf").read_text(encoding="utf-8").count("import {")
        results.append(validate_context(directory, context, profile, imports))
    (run_dir / "inventory" / VALIDATION_FILE).write_text(render_report(results), encoding="utf-8")
    return results


def _git_init(run_dir: Path) -> None:
    """D-11: versiona a saída com um commit inicial (opcional, via --git-init)."""
    if (run_dir / ".git").exists():
        return
    for args in (
        ["git", "init", "-q", "-b", "main"],
        ["git", "add", "-A"],
        ["git", "commit", "-q", "-m", f"Código Terraform gerado pelo {PRODUCT_NAME}"],
    ):
        proc = subprocess.run(args, cwd=run_dir, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            log.warning("git %s falhou: %s", args[1], proc.stderr.strip())
            return

# Infrascribe

**Infrascribe — your cloud's as-built, in code.**

[![CI](https://github.com/Krypton-Cloud/aws-terraformizando/actions/workflows/ci.yml/badge.svg)](https://github.com/Krypton-Cloud/aws-terraformizando/actions/workflows/ci.yml)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)

[Português](README.md) · **English**

> The project used to be called **aws-terraformizando**. The old `tfz` command and `TFZ_*` variables still work in this release, with a warning; use `iscribe` and `ISCRIBE_*`.

An interactive CLI (with a non-interactive mode driven by flags) that **reads** an existing AWS account (Azure and GCP in testing, see below) and generates reliable, manageable **Terraform** code from the real environment, with documentation and infrastructure diagrams.

> **Status:** Phases 1 and 2 are done: **Tier 1 (networking)** generates Terraform that validates with a no-changes plan
> (imports, post-processing, per-region variables, README and PNG/SVG diagrams).
> The docs in `docs/` (in Portuguese) are the project's source of truth.

> ⚠️ **Azure and GCP are in testing.** Only **AWS** is supported for client work.
> Azure already does discovery (`iscribe discover --cloud azure`: inventory and coverage report), not yet validated
> on a real subscription and without code generation; GCP has nothing implemented yet.
> Track it in [11 - Multicloud](docs/11-multicloud.md).

## Quick start

With the **official image** (recommended) you only need Docker and your `~/.aws`. Terraform, the provider, tflint, Graphviz
and the AWS CLI ship in the image at pinned versions ([09 - Official image](docs/09-container.md), in Portuguese).

```bash
export ISCRIBE_IMAGE=ghcr.io/krypton-cloud/infrascribe:0.2.0-aws
scripts/iscribe-docker aws sso login --profile customer --use-device-code   # or aws sso login on the host
scripts/iscribe-docker run                                                 # discovery + generation + validation
```

Without a container, using `uv` (results depend on the installed versions; `iscribe doctor` warns about it):

```bash
uv sync --all-extras
uv run iscribe doctor
uv run iscribe connect
uv run iscribe discover
uv run iscribe generate output/<account>/<date>   # Tier 1: VPC, subnets, routes, gateways, SGs, NACLs...
```

Non-interactive mode (every minimum parameter is required; see [03 - CLI](docs/03-cli.md)):

```bash
uv run iscribe discover --non-interactive \
  --profile customer-prod --expected-account-id 123456789012 \
  --regions us-east-1,sa-east-1 \
  --client-name "Company X" --operator-name "Jane Doe" \
  --output-dir ./output
```

## Non-negotiable principles

1. **Read-only.** The tool never runs `terraform apply` and never creates, changes or deletes anything in the customer's account. A guard installed on the boto3 session blocks any write call before it is signed.
2. **No cost and nothing to enable in the customer's account.** Discovery uses only read calls through boto3 (the same as the AWS CLI). It does not require AWS Config, Resource Explorer or any service that must be enabled or is billed per use.
3. **Nothing is left out silently.** Every resource found shows up in the report: converted, convertible or **not convertible (with a reason)**.
4. **One account per run**, regions chosen by the operator, processed linearly, with no duplicated resources.
5. **Every generation produces a README + diagram** of the imported environment.

## How it works

1. **Discovery:** a generic sweep over every read-only, parameter-less `List*/Describe*/Get*` operation in botocore, plus a YAML catalog with precise rules for ~37 services, plus a cross-check with the Resource Groups Tagging API.
2. **Coverage report:** ✅ convertible, ❌ not yet convertible, 🔒 access denied, ❓ unclassified.
3. **Generation (Phase 2, Tier 1 available):** native `import {}` blocks, `terraform plan -generate-config-out` with the official provider, a self-healing pass driven by `terraform validate -json`, then Python post-processing (references instead of literal IDs without cycles, per-region variables, sensitive values as variables, one file per service).
4. **Validation:** `terraform fmt`, `validate`, `tflint` and `plan`. Success means *N to import, 0 to add, 0 to change, 0 to destroy*.

## Contributing

Issues and pull requests (from a fork) are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md). Security issues: [SECURITY.md](SECURITY.md).

## License

[Apache 2.0](LICENSE). Maintained by [Krypton Cloud](https://krypton-cloud.com).

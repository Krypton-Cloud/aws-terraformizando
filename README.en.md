# aws-terraformizando

[![CI](https://github.com/Krypton-Cloud/aws-terraformizando/actions/workflows/ci.yml/badge.svg)](https://github.com/Krypton-Cloud/aws-terraformizando/actions/workflows/ci.yml)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)

[Português](README.md) · **English**

An interactive CLI (with a non-interactive mode driven by flags) that **reads** an existing AWS account and generates reliable, manageable **Terraform** code from the real environment, with documentation and infrastructure diagrams.

> **Status:** Phase 1 (discovery and coverage report) is done. Phase 2 is in progress: **Tier 1 (networking)** already
> generates Terraform with `tfz generate` (imports, post-processing, per-region variables, validation and a README with a diagram).
> The docs in `docs/` (in Portuguese) are the project's source of truth.

## Quick start

```bash
uv sync
uv run tfz doctor
uv run tfz connect
uv run tfz discover
uv run tfz generate output/<account>/<date>   # Tier 1: VPC, subnets, routes, gateways, SGs, NACLs...
```

Non-interactive mode (every minimum parameter is required; see [03 - CLI](docs/03-cli.md)):

```bash
uv run tfz discover --non-interactive \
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

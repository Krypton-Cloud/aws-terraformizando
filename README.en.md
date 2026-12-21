# Infrascribe

**Infrascribe — your cloud's as-built, in code.**

[![CI](https://github.com/Krypton-Cloud/aws-terraformizando/actions/workflows/ci.yml/badge.svg)](https://github.com/Krypton-Cloud/aws-terraformizando/actions/workflows/ci.yml)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)

[Português](README.md) · **English**

> The project used to be called **aws-terraformizando**. The old `tfz` command and `TFZ_*` variables still work in this release, with a warning; use `iscribe` and `ISCRIBE_*`.

Infrascribe **reads** an existing AWS account and writes the equivalent **Terraform code**, plus a README and infrastructure diagrams. It only reads: it never creates, changes or deletes anything in the account, and never runs `terraform apply`.

> **Status:** **Tier 1 (networking)** already generates validated Terraform (no-changes plan): VPCs, subnets, routes,
> gateways, security groups, NACLs and the like. Every other service is listed in the coverage report, with the reason.
> The docs in `docs/` (in Portuguese) are the project's source of truth.
>
> ⚠️ **Azure and GCP are in testing.** Only **AWS** is supported for client work. Azure already does discovery, not yet
> validated on a real subscription and without code generation; GCP has nothing implemented yet
> ([11 - Multicloud](docs/11-multicloud.md)).

## Step by step: first run on AWS

Everything runs inside a container: you do **not** install Python, Terraform or the AWS CLI. You only need Docker.
The first time takes about 30 minutes; after that it is 3 commands ([Next time](#next-time)).
The tool's prompts and messages are in Portuguese; this guide quotes them as they appear.

### Before you start

- [ ] A **macOS** or **Linux** computer. On **Windows**, use [WSL 2](https://learn.microsoft.com/windows/wsl/install) and run every command in the Ubuntu terminal.
- [ ] **Git** installed (`git --version` should print a version).
- [ ] About **5 GB free** disk space (the image is about 1.6 GB).
- [ ] **Access to the client's AWS account** through **IAM Identity Center (SSO)**, read-only. Ask the account owner for:
  - the **SSO start URL** (something like `https://company.awsapps.com/start`) and the **SSO region** (e.g. `us-east-1`);
  - a read-only **permission set** like the one in [06 - IAM permissions](docs/06-permissoes-iam.md).

### 1. Install and open Docker

Install [Docker Desktop](https://www.docker.com/products/docker-desktop/) (on Linux, Docker Engine) and **open the app**: it must be running whenever you use Infrascribe. To check, open a terminal and run:

```bash
docker version
```

If you see `Cannot connect to the Docker daemon`, Docker is not open.

### 2. Get the project

```bash
git clone https://github.com/Krypton-Cloud/aws-terraformizando.git
```

```bash
cd aws-terraformizando
```

**Run every following command inside this folder.**

### 3. Build the image

The image is a "computer inside your computer" with everything installed, at pinned versions. Build it once (5 to 15 minutes):

```bash
scripts/iscribe-build
```

It should end with `Pronto: ghcr.io/krypton-cloud/infrascribe:aws`. After updating the project (`git pull`), run it again: later builds take seconds.

### 4. Check the environment

```bash
scripts/iscribe-docker doctor
```

It prints a table. Python, Terraform, tflint, Graphviz and AWS CLI should be ✅. The first time, the `~/.aws/config` row may complain the file does not exist: that is expected, the next step creates it.

### 5. Create the account profile (once per account)

A **profile** stores how to reach an account. Pick a short name with no spaces for the client (here, `customer`):

```bash
scripts/iscribe-docker aws configure sso --profile customer --use-device-code
```

Answer the questions:

| Question | Answer |
|---|---|
| `SSO session name` | A name for the session, e.g. `customer` |
| `SSO start URL` | The SSO start URL (e.g. `https://company.awsapps.com/start`) |
| `SSO region` | The SSO region (e.g. `us-east-1`) |
| `SSO registration scopes` | Just press Enter |

A **link** and a **code** appear. Open the link in your browser, check the code matches, sign in and approve. Back in the terminal:

| Question | Answer |
|---|---|
| Account (list) | Pick the client's account with the arrow keys and Enter |
| Role (list) | Pick the **read-only** permission set |
| `Default client Region` | The client's main region (e.g. `sa-east-1`) |
| `CLI default output format` | `json` |

The profile is saved in `~/.aws/config` on your computer and is reused next time.

### 6. Sign in

The SSO sign-in expires (usually after a few hours). Do it before each use:

```bash
scripts/iscribe-docker aws sso login --profile customer --use-device-code
```

As in step 5: open the link, check the code and approve.

### 7. Test the connection

```bash
scripts/iscribe-docker connect --profile customer
```

It should show the **account number**, the **alias**, the **user/role** in use and the enabled regions. **Check it is the right account** before going on.

### 8. Run Infrascribe

```bash
scripts/iscribe-docker run --profile customer
```

The program asks questions and shows progress. Use the arrow keys, the space bar (to tick) and Enter:

1. **`Esta é a conta correta?`** ("Is this the right account?") Check the number and alias; press Enter (yes) only if they are the client's.
2. **`Nome do cliente`** (client name) and **`Nome do operador`** (your name): shown in the generated README.
3. **`Quais regiões processar?`** (which regions?) Pick `Escolher regiões`, tick the client's regions with the space bar and press Enter. (`Todas as regiões habilitadas`, all enabled regions, also works but takes longer.)
4. **Discovery:** it lists everything in the account (a few minutes per region) and shows the **coverage report**.
5. **`Tipos a converter`** (types to convert): everything is ticked. For a first run, just press Enter. Dependencies are added automatically.
6. **`Gerar o código para estes recursos?`** ("Generate code for these resources?") Check the table and press Enter (yes).
7. **Generation and validation:** it writes the Terraform and runs `fmt`, `validate`, `tflint` and `plan`. `plan` is read-only too.

You can cancel at any time with `Ctrl+C`: nothing changes in the account.

### 9. Look at the result

Everything goes to `output/` inside the project folder, one folder per account and per run:

```
output/<account>-<alias>/<date_time>/
├── README.md        ← start here: what was imported, diagram and how to use the code
├── diagrams/        ← infrastructure diagrams (PNG and SVG)
├── inventory/
│   ├── coverage-report.md    ← everything in the account and what was (or was not) converted, with reasons
│   └── validation-report.md  ← fmt/validate/tflint/plan results
├── global/          ← Terraform for global resources
└── regions/<region>/ ← Terraform for each region
```

The generation worked when `validation-report.md` shows, for every region, a plan with **`N to import, 0 to add, 0 to change, 0 to destroy`**: the code describes exactly what already exists.

### Next time

With the image and profile ready, this is all you need (Docker open, inside the project folder):

```bash
scripts/iscribe-docker aws sso login --profile customer --use-device-code
```

```bash
scripts/iscribe-docker run --profile customer
```

If you updated the project with `git pull`, run `scripts/iscribe-build` first.

### Common problems

| Message or symptom | What to do |
|---|---|
| `Cannot connect to the Docker daemon` or `o Docker não está rodando` | Open Docker Desktop and wait for it to finish starting |
| `a imagem ... não existe nesta máquina` (image not found) | Run step 3 (`scripts/iscribe-build`) |
| `permission denied: scripts/iscribe-docker` | Run `chmod +x scripts/*` once, or use `sh scripts/iscribe-docker ...` |
| `Token has expired`, expired SSO session or a request to run `aws sso login` | Repeat step 6 |
| Profile not listed or not found | Check the name used in step 5; `scripts/iscribe-docker doctor` lists what it found in `~/.aws/config` |
| Many 🔒 items (no permission) in the report | The permission set lacks read access; ask for the one in [06 - IAM permissions](docs/06-permissoes-iam.md) |
| Wrong account in step 7 | Stop (`Ctrl+C`). Redo step 5 picking the right account, or create another profile with another name |
| Profile with `role_arn` refused | Cross-account assume-role profiles are refused on purpose; use an SSO profile straight into the account |

Still stuck? Open an issue with the error message (no account numbers or client data).

## Advanced use

- **No prompts (automation):** every minimum parameter becomes a flag. Use `--expected-account-id` so the run aborts on the wrong account. See [03 - CLI](docs/03-cli.md).

  ```bash
  scripts/iscribe-docker discover --non-interactive \
    --profile customer --expected-account-id 123456789012 \
    --regions us-east-1,sa-east-1 \
    --client-name "Company X" --operator-name "Your Name"
  ```

- **Step by step:** `discover` (inventory and report only), then `generate` on the discovery folder and `validate` to re-check. See [03 - CLI](docs/03-cli.md).
- **Azure (in testing):** `scripts/iscribe-build azure`, then `scripts/iscribe-docker az login --use-device-code` and `scripts/iscribe-docker discover --cloud azure`. See [09 - Official image](docs/09-container.md#login-no-azure-em-testes).
- **Without the container** (for working on the project, not for clients: results depend on installed versions): [08 - Development](docs/08-desenvolvimento.md).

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

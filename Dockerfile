# syntax=docker/dockerfile:1.7
#
# Imagem oficial do Infrascribe (docs/09-container.md).
#
# Tudo que a geração usa vem travado aqui: Python, a ferramenta (uv.lock), Terraform, provider AWS
# (espelho local + lock com hashes de todas as plataformas), tflint + plugin AWS, Graphviz e AWS CLI.
# A máquina de quem roda precisa só de Docker: nenhuma CLI de nuvem, Python ou Terraform no host. Os logins
# (aws sso login, az login) rodam dentro do container e gravam num diretório montado.
#
# Uma imagem por nuvem (A-34). Alvos:
#   runtime-base  ferramentas comuns (Terraform, tflint, Graphviz, a aplicação); não é publicado
#   runtime-aws   + provider AWS, plugin AWS do tflint e AWS CLI
#   runtime-azure + SDK e Azure CLI (em testes: só descoberta até a M2)
#   runtime       alias de runtime-aws (padrão do `docker build`)
#   dev           runtime + dependências de desenvolvimento e o código-fonte (CI e devcontainer)
#
# As versões espelham src/infrascribe/versions.toml; tests/test_versions.py falha se divergirem.

ARG PYTHON_IMAGE=python:3.12.16-slim-trixie
ARG UV_VERSION=0.14.0

FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv

# ------------------------------------------------------------------ ferramentas externas
FROM ${PYTHON_IMAGE} AS tools
ARG TARGETARCH
ARG TERRAFORM_VERSION=1.17.3
ARG TFLINT_VERSION=0.66.0
# Chave de assinatura de releases da HashiCorp (https://www.hashicorp.com/security).
ARG HASHICORP_GPG_FINGERPRINT=C874011F0AB405110D02105534365D9472D7468F

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl gnupg unzip \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /build

# Terraform: SHA256SUMS assinado pela HashiCorp; a chave é conferida pela impressão digital.
RUN set -eux; \
    base="https://releases.hashicorp.com/terraform/${TERRAFORM_VERSION}"; \
    zip="terraform_${TERRAFORM_VERSION}_linux_${TARGETARCH}.zip"; \
    curl -fsSLO "${base}/${zip}"; \
    curl -fsSLO "${base}/terraform_${TERRAFORM_VERSION}_SHA256SUMS"; \
    curl -fsSLO "${base}/terraform_${TERRAFORM_VERSION}_SHA256SUMS.sig"; \
    export GNUPGHOME="$(mktemp -d)"; \
    curl -fsSL https://www.hashicorp.com/.well-known/pgp-key.txt | gpg --batch --import; \
    gpg --batch --with-colons --fingerprint | grep -q "fpr:::::::::${HASHICORP_GPG_FINGERPRINT}:"; \
    gpg --batch --verify "terraform_${TERRAFORM_VERSION}_SHA256SUMS.sig" "terraform_${TERRAFORM_VERSION}_SHA256SUMS"; \
    grep " ${zip}\$" "terraform_${TERRAFORM_VERSION}_SHA256SUMS" | sha256sum -c -; \
    unzip -q "${zip}" terraform -d /usr/local/bin; \
    terraform version

# tflint: conferido contra o checksums.txt da release.
RUN set -eux; \
    base="https://github.com/terraform-linters/tflint/releases/download/v${TFLINT_VERSION}"; \
    zip="tflint_linux_${TARGETARCH}.zip"; \
    curl -fsSLO "${base}/${zip}"; \
    curl -fsSLO "${base}/checksums.txt"; \
    grep " ${zip}\$" checksums.txt | sha256sum -c -; \
    unzip -q "${zip}" tflint -d /usr/local/bin; \
    tflint --version

# ------------------------------------------------------------------ ferramentas da AWS
FROM tools AS tools-aws
ARG TARGETARCH
ARG AWS_PROVIDER_VERSION=6.75.0
ARG TFLINT_RULESET_AWS_VERSION=0.50.0
ARG AWS_CLI_VERSION=2.44.5

# Provider AWS: espelho local (só a plataforma da imagem) e lock de referência com hashes h1
# das plataformas da imagem + zh de todas as plataformas publicadas (macOS, Windows...).
COPY docker/provider/versions.tf /build/provider/versions.tf
RUN set -eux; \
    cd /build/provider; \
    sed -i "s/__AWS_PROVIDER_VERSION__/${AWS_PROVIDER_VERSION}/" versions.tf; \
    terraform providers mirror -platform="linux_${TARGETARCH}" /opt/terraform/mirror; \
    terraform providers lock -platform=linux_amd64 -platform=linux_arm64; \
    mkdir -p /opt/terraform/lock; \
    cp .terraform.lock.hcl /opt/terraform/lock/.terraform.lock.hcl; \
    grep -q "version     = \"${AWS_PROVIDER_VERSION}\"" /opt/terraform/lock/.terraform.lock.hcl

# Plugin AWS do tflint: o próprio tflint confere a assinatura do plugin no --init.
COPY docker/tflint/.tflint.hcl /build/tflint/.tflint.hcl
RUN set -eux; \
    cd /build/tflint; \
    sed -i "s/__TFLINT_RULESET_AWS_VERSION__/${TFLINT_RULESET_AWS_VERSION}/" .tflint.hcl; \
    TFLINT_PLUGIN_DIR=/opt/tflint/plugins tflint --init

# AWS CLI v2 (necessária para `aws sso login`, inclusive com --use-device-code dentro do container).
RUN set -eux; \
    case "${TARGETARCH}" in amd64) arch=x86_64 ;; arm64) arch=aarch64 ;; *) exit 1 ;; esac; \
    curl -fsSLo awscli.zip "https://awscli.amazonaws.com/awscli-exe-linux-${arch}-${AWS_CLI_VERSION}.zip"; \
    unzip -q awscli.zip; \
    ./aws/install --install-dir /opt/aws-cli --bin-dir /opt/aws-cli/bin; \
    rm -rf /opt/aws-cli/v2/*/dist/awscli/examples; \
    /opt/aws-cli/bin/aws --version | grep -q "aws-cli/${AWS_CLI_VERSION}"

# ------------------------------------------------------------------ ferramentas do Azure
# Azure CLI num venv próprio (a do sistema é só para ela), versão exata; o login acontece no container.
FROM ${PYTHON_IMAGE} AS tools-azure
ARG AZURE_CLI_VERSION=2.94.1
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
RUN set -eux; \
    uv venv /opt/azure-cli; \
    VIRTUAL_ENV=/opt/azure-cli uv pip install --no-cache "azure-cli==${AZURE_CLI_VERSION}"; \
    /opt/azure-cli/bin/az version --output tsv --query '"azure-cli"' | grep -qx "${AZURE_CLI_VERSION}"

# ------------------------------------------------------------------ aplicação
FROM ${PYTHON_IMAGE} AS app-base
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/opt/iscribe/venv
WORKDIR /src
COPY pyproject.toml uv.lock README.md LICENSE NOTICE ./

FROM app-base AS app
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

FROM app-base AS app-azure
RUN uv sync --locked --no-dev --extra azure --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev --extra azure --no-editable

# ------------------------------------------------------------------ runtime comum
FROM ${PYTHON_IMAGE} AS runtime-base

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates git graphviz less \
 && rm -rf /var/lib/apt/lists/*

COPY --from=tools /usr/local/bin/terraform /usr/local/bin/tflint /usr/local/bin/
COPY docker/entrypoint.sh /usr/local/bin/entrypoint.sh

ENV PATH="/opt/iscribe/venv/bin:${PATH}" \
    TF_IN_AUTOMATION=1 \
    CHECKPOINT_DISABLE=1 \
    TFLINT_PLUGIN_DIR=/opt/tflint/plugins \
    ISCRIBE_STRICT_VERSIONS=1 \
    ISCRIBE_OUTPUT_DIR=/output \
    PYTHONUNBUFFERED=1

# Usuário sem privilégios; as credenciais vêm montadas do host (o SSO precisa gravar o cache do token).
RUN useradd --create-home --uid 1000 --shell /bin/bash iscribe \
 && mkdir -p /output \
 && chown iscribe:iscribe /output
WORKDIR /output
VOLUME ["/output"]

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
CMD ["--help"]

# ------------------------------------------------------------------ runtime da AWS
FROM runtime-base AS runtime-aws
ARG ISCRIBE_IMAGE_VERSION=dev
ARG ISCRIBE_IMAGE_REVISION=
LABEL org.opencontainers.image.title="infrascribe" \
      org.opencontainers.image.description="Infrascribe — o as-built da sua nuvem, em código. Imagem AWS: lê a conta em modo somente leitura e gera Terraform documentado e validado" \
      org.opencontainers.image.source="https://github.com/Krypton-Cloud/aws-terraformizando" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.version="${ISCRIBE_IMAGE_VERSION}" \
      org.opencontainers.image.revision="${ISCRIBE_IMAGE_REVISION}"

COPY --from=app /opt/iscribe/venv /opt/iscribe/venv
COPY --from=tools-aws /opt/terraform /opt/terraform
COPY --from=tools-aws /opt/tflint /opt/tflint
COPY --from=tools-aws /opt/aws-cli /opt/aws-cli
COPY docker/terraformrc /etc/terraformrc
RUN mkdir -p /home/iscribe/.aws && chown iscribe:iscribe /home/iscribe/.aws

ENV PATH="/opt/aws-cli/bin:${PATH}" \
    TF_CLI_CONFIG_FILE=/etc/terraformrc \
    ISCRIBE_TERRAFORM_LOCK_FILE=/opt/terraform/lock/.terraform.lock.hcl \
    ISCRIBE_IMAGE_VERSION=${ISCRIBE_IMAGE_VERSION} \
    ISCRIBE_IMAGE_REVISION=${ISCRIBE_IMAGE_REVISION}

USER iscribe
RUN iscribe --version && terraform version && tflint --version && aws --version && dot -V

# ------------------------------------------------------------------ runtime do Azure (em testes)
FROM runtime-base AS runtime-azure
ARG ISCRIBE_IMAGE_VERSION=dev
ARG ISCRIBE_IMAGE_REVISION=
LABEL org.opencontainers.image.title="infrascribe" \
      org.opencontainers.image.description="Infrascribe — o as-built da sua nuvem, em código. Imagem Azure (em testes): descoberta somente leitura da subscription" \
      org.opencontainers.image.source="https://github.com/Krypton-Cloud/aws-terraformizando" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.version="${ISCRIBE_IMAGE_VERSION}" \
      org.opencontainers.image.revision="${ISCRIBE_IMAGE_REVISION}"

COPY --from=app-azure /opt/iscribe/venv /opt/iscribe/venv
COPY --from=tools-azure /opt/azure-cli /opt/azure-cli
# Só o `az` vai para o PATH: o python do venv da CLI não pode encobrir o da aplicação.
RUN ln -s /opt/azure-cli/bin/az /usr/local/bin/az \
 && mkdir -p /home/iscribe/.azure && chown iscribe:iscribe /home/iscribe/.azure

# O `az` grava o login em /home/iscribe/.azure, montado pelo scripts/iscribe-docker num diretório
# só da ferramenta (nunca o ~/.azure do host).
ENV AZURE_CONFIG_DIR=/home/iscribe/.azure \
    AZURE_CORE_COLLECT_TELEMETRY=no \
    AZURE_CORE_ONLY_SHOW_ERRORS=yes \
    ISCRIBE_CLOUD=azure \
    ISCRIBE_IMAGE_VERSION=${ISCRIBE_IMAGE_VERSION} \
    ISCRIBE_IMAGE_REVISION=${ISCRIBE_IMAGE_REVISION}

USER iscribe
RUN iscribe --version && az version --output tsv --query '"azure-cli"' && dot -V

# Alvo padrão e o usado pelo CI e pela release até as outras nuvens existirem.
FROM runtime-aws AS runtime

# ------------------------------------------------------------------ desenvolvimento / CI
# Mesma base do runtime + dependências de desenvolvimento e o código-fonte (testes rodam aqui).
FROM runtime AS dev
USER root
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/opt/iscribe/dev-venv \
    PATH="/opt/iscribe/dev-venv/bin:/opt/aws-cli/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin" \
    ISCRIBE_STRICT_VERSIONS=
WORKDIR /workspace
COPY pyproject.toml uv.lock README.md LICENSE NOTICE ./
RUN uv sync --locked --all-groups --all-extras --no-install-project && chown -R iscribe:iscribe /opt/iscribe/dev-venv
COPY --chown=iscribe:iscribe src ./src
COPY --chown=iscribe:iscribe tests ./tests
COPY --chown=iscribe:iscribe Dockerfile ./
COPY --chown=iscribe:iscribe docs ./docs
RUN uv sync --locked --all-groups --all-extras && chown -R iscribe:iscribe /opt/iscribe/dev-venv /workspace
USER iscribe
ENTRYPOINT []
CMD ["bash"]

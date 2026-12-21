# 09 - Imagem oficial (ambiente de referência)

A imagem oficial é o jeito recomendado de rodar a ferramenta (A-26). Ela traz tudo que a geração usa, em versões travadas, e a máquina de quem roda precisa só de **Docker** (ou outro runtime compatível) e das **credenciais em `~/.aws`**.

Fora da imagem a ferramenta continua funcionando (`uv run iscribe ...`), mas o resultado depende do que estiver instalado: versão do Terraform, do provider, presença do tflint e do Graphviz.

## O que vem na imagem

| Componente | Origem e verificação |
|---|---|
| Python 3.12 + Infrascribe | Imagem oficial `python:*-slim`; dependências exatas do `uv.lock` |
| Terraform | `releases.hashicorp.com`; `SHA256SUMS` com assinatura GPG da HashiCorp conferida pela impressão digital da chave |
| Provider `hashicorp/aws` | Espelho local em `/opt/terraform/mirror` (só a arquitetura da imagem) e `.terraform.lock.hcl` de referência com hashes `h1:` de `linux_amd64`/`linux_arm64` e `zh:` de todas as plataformas publicadas |
| tflint + plugin `tflint-ruleset-aws` | Binário conferido pelo `checksums.txt` da release; o plugin é instalado pelo `tflint --init`, que confere a assinatura |
| Graphviz | Pacote do Debian (diagramas PNG/SVG) |
| AWS CLI v2 | Instalador oficial (para `aws sso login`). Só na imagem da AWS |
| Azure CLI + SDK do Azure | `azure-cli` em versão exata num venv próprio (`/opt/azure-cli`, só o `az` no PATH) e o extra `azure` do projeto. Só na imagem do Azure (em testes) |

As versões estão em [`src/infrascribe/versions.toml`](../src/infrascribe/versions.toml), a fonte única (ver [07 - Versões](07-versoes.md)). O `Dockerfile` repete os valores nos `ARG`, e `tests/test_versions.py` falha se os dois divergirem.

### Comportamento dentro da imagem

- **Sem download na geração.** O `terraform init` de cada contexto usa o espelho local (`/etc/terraformrc`), e o lock de referência é copiado para o contexto antes do init. A geração funciona sem acesso ao registry; a rede só é usada para falar com a AWS.
- **Versões estritas.** `ISCRIBE_STRICT_VERSIONS=1`: se o Terraform não for o de referência, a geração para. Fora da imagem a divergência vira só um aviso.
- **Rastreabilidade.** O README gerado registra a versão da ferramenta, a tag e a revisão da imagem (`ISCRIBE_IMAGE_VERSION` / `ISCRIBE_IMAGE_REVISION`).
- **Usuário sem privilégios** (`iscribe`, uid 1000), diretório de trabalho e saída em `/output`.

## Como usar

### Com o script (recomendado)

O passo a passo completo, para quem nunca usou a ferramenta, está no [README](../README.md#passo-a-passo-primeira-execução-na-aws).

[`scripts/iscribe-build`](../scripts/iscribe-build) constrói a imagem nesta máquina a partir do repositório (`aws` por padrão, ou `azure`) com a tag que o `iscribe-docker` usa. Enquanto não houver imagem publicada, este é o caminho.

[`scripts/iscribe-docker`](../scripts/iscribe-docker) monta `~/.aws` e `./output`, repassa as variáveis `ISCRIBE_*` e, no Linux, roda com o seu usuário para a saída não mudar de dono. Se a imagem não existir na máquina, tenta baixá-la e, se não conseguir, diz para rodar o `iscribe-build`.

```bash
scripts/iscribe-build               # uma vez, e de novo depois de cada git pull
scripts/iscribe-docker doctor
scripts/iscribe-docker run          # fluxo interativo completo
```

Com imagem publicada, fixe a versão para resultados reproduzíveis: `export ISCRIBE_IMAGE=ghcr.io/krypton-cloud/infrascribe:0.2.0-aws`.

### Login SSO

O login pode ser feito no host (`aws sso login --profile cliente`) ou dentro da imagem, sem navegador no container:

```bash
scripts/iscribe-docker aws sso login --profile cliente --use-device-code
```

O cache do token fica em `~/.aws/sso/cache` do host, montado no container.

### Login no Azure (em testes)

Nada de Azure no host: o `az` vem na imagem `runtime-azure`, e o script escolhe essa imagem quando o comando é `az` ou tem `--cloud azure`.

```bash
scripts/iscribe-docker az login --use-device-code --tenant <tenant-id>
scripts/iscribe-docker discover --cloud azure --subscription-id <subscription-id>
```

O login fica em `~/.infrascribe/azure` no host (`ISCRIBE_HOST_AZURE_DIR` muda o caminho), montado em `/home/iscribe/.azure`. De propósito não é o `~/.azure` do operador, para a ferramenta não depender nem mexer numa instalação local do Azure CLI. Enquanto o Azure estiver em testes a release não publica a imagem; para usar, construa localmente com `scripts/iscribe-build azure`.

### Com `docker run`

```bash
docker run --rm -it \
  -v ~/.aws:/home/iscribe/.aws \
  -v "$PWD/output:/output" \
  ghcr.io/krypton-cloud/infrascribe:0.2.0-aws \
  run --non-interactive --profile cliente --expected-account-id 123456789012 \
      --regions us-east-1 --client-name "Empresa X" --operator-name "Fulano" \
      --selection all --yes
```

- O primeiro argumento é o subcomando do `iscribe` (`run`, `discover`, `generate`, `doctor`...). Qualquer outro comando da imagem também funciona (`aws`, `terraform`, `bash`).
- `~/.aws` precisa ser gravável: o SSO atualiza o cache do token.
- No Linux, acrescente `--user "$(id -u):$(id -g)"` para os arquivos gerados ficarem com o seu usuário.
- A ferramenta continua somente leitura (A-05): a imagem não muda nada disso.

### Usar o código gerado fora da imagem

O código gerado traz o `.terraform.lock.hcl` com hashes de todas as plataformas. Em qualquer máquina, `terraform init` baixa exatamente a versão validada do provider e confere os hashes. Versione o arquivo junto com o código.

## Desenvolvimento

O [devcontainer](../.devcontainer/devcontainer.json) usa o alvo `dev` do mesmo `Dockerfile`: mesmas ferramentas, mais `pytest` e `ruff`. Funciona no VS Code (Dev Containers) e no GitHub Codespaces. O venv fica em `/opt/iscribe/dev-venv`, fora do repositório, o que também resolve o problema do `.pth` oculto em pastas sincronizadas (ver [08 - Desenvolvimento](08-desenvolvimento.md)).

Sem editor, o mesmo ambiente:

```bash
docker build --target dev -t iscribe:dev .
docker run --rm iscribe:dev pytest -q
```

Construir a imagem de execução localmente:

```bash
docker build --target runtime -t iscribe:local .
scripts/smoke-test-image iscribe:local
```

Alvos do `Dockerfile` (uma imagem por nuvem, A-34):

| Alvo | Conteúdo |
|---|---|
| `runtime-base` | Ferramentas comuns: Python, a aplicação, Terraform, tflint, Graphviz. Não é publicado |
| `runtime-aws` | `runtime-base` + provider AWS (espelho e lock), plugin AWS do tflint e AWS CLI |
| `runtime-azure` | `runtime-base` + SDK do Azure (extra `azure`) e Azure CLI. **Em testes**: só descoberta até a M2; o CI constrói e testa, a release ainda não publica |
| `runtime` | Alias de `runtime-aws`; é o padrão do `docker build` e o que o CI e a release usam |
| `dev` | `runtime` + dependências de desenvolvimento, código-fonte e testes |

## CI e publicação

- **CI** (`.github/workflows/ci.yml`): além da suíte no runner, constrói a imagem em `amd64` e `arm64` (runners nativos), roda ruff e pytest **dentro** dela (os testes de diagrama não são pulados) e o [smoke test](../scripts/smoke-test-image): versões, `terraform init` e `tflint` com `--network none`. Constrói também a `runtime-azure` e confere, sem rede, o `az`, o SDK e que a imagem da AWS não carrega o SDK do Azure.
- **Release** (`.github/workflows/release.yml`), numa tag `vX.Y.Z`:
  1. Confere que a tag, `pyproject.toml` e `__version__` têm a mesma versão.
  2. Constrói e testa cada arquitetura num runner nativo e publica por digest.
  3. Junta as duas num manifesto em `ghcr.io/krypton-cloud/infrascribe`, com as tags `X.Y.Z-aws`, `X.Y-aws`, `aws` e `latest` (uma imagem por nuvem, A-34; `latest` é a da AWS), com SBOM e proveniência.
  4. Assina o manifesto com cosign (keyless, identidade OIDC do workflow).

Conferir a assinatura de uma imagem publicada:

```bash
cosign verify ghcr.io/krypton-cloud/infrascribe:0.2.0-aws \
  --certificate-identity-regexp '^https://github.com/Krypton-Cloud/(aws-terraformizando|infrascribe)/\.github/workflows/release\.yml@refs/tags/v' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

Na primeira publicação, confira nas configurações do pacote no GitHub (organização → Packages) se a visibilidade está **pública**; pacotes novos de organização podem nascer privados.

## Atualizar uma versão

1. Mude a versão em `src/infrascribe/versions.toml` **e** no `ARG` correspondente do `Dockerfile`.
2. Rode a suíte na imagem: `docker build --target dev -t iscribe:dev . && docker run --rm iscribe:dev pytest -q`.
3. Para o provider ou o Terraform: gere e valide numa conta de teste com a imagem nova (plan com `0 to add, 0 to change, 0 to destroy`). Versões novas do provider costumam mudar o que o `generate-config-out` escreve, e a autocorreção pode precisar de regras novas.
4. Registre a linha no histórico de [07 - Versões](07-versoes.md), suba a versão do projeto e crie a tag.

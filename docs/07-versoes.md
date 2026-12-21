# 07 - Versões de referência

Regra do projeto (A-03): a documentação registra a **versão mais atual** do Terraform e do provider AWS na data de cada versão do projeto.

**Fonte única:** [`src/infrascribe/versions.toml`](../src/infrascribe/versions.toml) (A-27). Dele leem o código gerado, o `iscribe doctor`, a checagem de versões da geração e o README gerado. O `Dockerfile` repete os valores nos `ARG` e `tests/test_versions.py` falha se divergirem. Cada nuvem tem a sua tabela `[provider.<nuvem>]` (provider Terraform, plugin do tflint e CLI da imagem); hoje só existe `[provider.aws]`, e `azurerm` e `google` entram com as mesmas chaves (fases M2 e M4). Na M1 o Azure tem só a tabela `[azure]`, com a versão do Azure CLI da imagem. O processo de atualização está em [09 - Imagem oficial](09-container.md#atualizar-uma-versão).

## Versões atuais

Verificado em: **2026-12-21**

| Componente | Versão | Fonte |
|---|---|---|
| Terraform CLI | **1.17.3** (02/12/2026); mínimo do código gerado `>= 1.17.1` | [hashicorp/terraform releases](https://github.com/hashicorp/terraform/releases) |
| Provider `hashicorp/aws` | **6.75.0** (03/12/2026), versão exata | [terraform-provider-aws releases](https://github.com/hashicorp/terraform-provider-aws/releases) |
| tflint | **0.66.0** (08/11/2026) | [terraform-linters/tflint](https://github.com/terraform-linters/tflint) |
| Plugin `tflint-ruleset-aws` | **0.50.0** (23/10/2026) | [tflint-ruleset-aws](https://github.com/terraform-linters/tflint-ruleset-aws) |
| AWS CLI | **2.44.5** (necessária para `aws sso login`) | [aws/aws-cli](https://github.com/aws/aws-cli) |
| Azure CLI | **2.94.1** (`az login` dentro da imagem `runtime-azure`; em testes) | [Azure/azure-cli](https://github.com/Azure/azure-cli) |
| Python | **3.12.16** na imagem (`python:3.12.16-slim-trixie`); `>= 3.12` fora dela | — |
| uv (build da imagem) | **0.14.0** | [astral-sh/uv](https://github.com/astral-sh/uv) |
| Graphviz | o do Debian da imagem (requisito da biblioteca `diagrams`) | — |

## Como isso aparece no código gerado

```hcl
terraform {
  required_version = ">= 1.17.1"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "6.75.0"
    }
  }
}
```

- `required_version` fixa o mínimo testado.
- O provider fica na **versão exata** validada (A-27). Com `~> 6.72` o `init` escolhia a mais nova da série, e a 6.75 passou a gerar atributos que a própria validação rejeita: um provider novo mudava o código gerado sem nenhuma mudança na ferramenta.
- O `.terraform.lock.hcl` de referência (gerado no build da imagem, com hashes de todas as plataformas) é copiado para cada contexto. Fora da imagem, o `init` cria o lock na versão exata.
- `.tflint.hcl` habilita o plugin AWS na versão de referência.
- O README gerado registra as versões usadas e onde a geração rodou (imagem e revisão, ou ambiente local).

## Pré-requisitos verificados por `iscribe doctor`

- Python na versão mínima
- `terraform` no PATH: ✅ na versão de referência, ⚠️ em outra versão, ❌ abaixo do mínimo
- `tflint` no PATH, na versão de referência
- `aws` CLI v2 (para perfis SSO)
- Graphviz (`dot`) no PATH
- Lock de referência do provider (presente na imagem)
- Ambiente: imagem oficial (com tag e revisão) ou ambiente local
- Acesso ao `~/.aws/config`

Na imagem oficial, um Terraform diferente do de referência **interrompe** a geração (`ISCRIBE_STRICT_VERSIONS=1`). Fora dela, vira aviso no terminal.

## Histórico

| Data | Terraform | Provider AWS | Observação |
|---|---|---|---|
| 2026-11-09 | 1.17.1 | 6.72.0 | Versões iniciais do projeto |
| 2026-12-05 | 1.17.2 | 6.75.0 | Fase 2: saída do Tier 1 validada com `terraform validate`; `~> 6.72` resolve para 6.75.0 |
| 2026-12-21 | 1.17.3 | 6.75.0 | Imagem oficial (A-26); provider em versão exata (A-27); tflint 0.66.0 + plugin AWS 0.50.0. Plan sem alterações numa conta real, dentro da imagem |

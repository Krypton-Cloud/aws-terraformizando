# 07 - Versões de referência

Regra do projeto (A-03): a documentação registra a **versão mais atual** do Terraform e do provider AWS na data de cada versão do projeto. Ao atualizar, edite esta tabela, registre a data e rode a suíte de testes de conversão.

## Versões atuais

Verificado em: **2026-11-09**

| Componente | Versão | Fonte |
|---|---|---|
| Terraform CLI | **1.17.1** (28/10/2026) | [hashicorp/terraform releases](https://github.com/hashicorp/terraform/releases) |
| Provider `hashicorp/aws` | **6.72.0** (04/11/2026) | [terraform-provider-aws releases](https://github.com/hashicorp/terraform-provider-aws/releases) |
| Python | **≥ 3.12** | — |
| AWS CLI | **v2** (necessária para `aws sso login`) | — |
| tflint + plugin `tflint-ruleset-aws` | versão mais recente na data (a registrar na Fase 2) | [terraform-linters/tflint](https://github.com/terraform-linters/tflint) |
| Graphviz | qualquer versão recente (requisito da biblioteca `diagrams`) | — |

## Como isso aparece no código gerado

```hcl
terraform {
  required_version = ">= 1.17.1"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.72"
    }
  }
}
```

- `required_version` fixa o mínimo testado.
- `~> 6.72` aceita correções e minors da série 6.x a partir da 6.72, sem saltar para uma 7.x com mudanças incompatíveis.
- O README gerado registra as versões exatas usadas na geração.

## Pré-requisitos verificados por `tfz doctor`

- Python na versão mínima
- `terraform` no PATH, na versão mínima
- `aws` CLI v2 (para perfis SSO)
- `tflint` no PATH, com o plugin AWS
- Graphviz (`dot`) no PATH
- Acesso ao `~/.aws/config`

## Histórico

| Data | Terraform | Provider AWS | Observação |
|---|---|---|---|
| 2026-11-09 | 1.17.1 | 6.72.0 | Versões iniciais do projeto |
| 2026-12-05 | 1.17.2 | 6.75.0 | Fase 2: saída do Tier 1 validada com `terraform validate`; `~> 6.72` resolve para 6.75.0 |

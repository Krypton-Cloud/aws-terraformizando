# aws-terraformizando

[![CI](https://github.com/Krypton-Cloud/aws-terraformizando/actions/workflows/ci.yml/badge.svg)](https://github.com/Krypton-Cloud/aws-terraformizando/actions/workflows/ci.yml)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)

**Português** · [English](README.en.md)

CLI interativa (com modo não interativo via flags) que **lê** uma conta AWS existente e gera código **Terraform** confiável e gerenciável a partir do ambiente real, com documentação e diagrama da infraestrutura.

> **Status:** Fase 1 (descoberta e relatório de cobertura) concluída. Fase 2 em andamento: o **Tier 1 (rede)** já gera
> código Terraform com `tfz generate` (imports, pós-processamento, variáveis por região, validação e README com diagrama).
> A documentação em `docs/` é a fonte de verdade do projeto.

## Início rápido

```bash
uv sync
uv run tfz doctor
uv run tfz connect
uv run tfz discover
uv run tfz generate output/<conta>/<data>   # Tier 1: VPC, subnets, rotas, gateways, SGs, NACLs...
```

Modo não interativo (todos os parâmetros mínimos são obrigatórios; ver [03 - CLI](docs/03-cli.md)):

```bash
uv run tfz discover --non-interactive \
  --profile cliente-prod --expected-account-id 123456789012 \
  --regions us-east-1,sa-east-1 \
  --client-name "Empresa X Ltda" --operator-name "Paulo Frugis" \
  --output-dir ./output
```

## Princípios inegociáveis

1. **Somente leitura.** A ferramenta nunca executa `terraform apply`, nunca cria, altera ou apaga nada na conta do cliente.
2. **Sem custo e sem dependência no ambiente do cliente.** A descoberta usa apenas chamadas de leitura via boto3 (as mesmas da AWS CLI). Não exige AWS Config, Resource Explorer ou qualquer serviço que precise ser habilitado ou que cobre por uso.
3. **Nada fica de fora sem aviso.** Todo recurso encontrado aparece no relatório: convertido, convertível ou **não convertível (com motivo)**.
4. **Uma conta por execução**, regiões escolhidas pelo operador, processadas de forma linear, sem duplicar recursos.
5. **Toda geração produz README + diagrama** do ambiente importado.

## Documentação

| Documento | Conteúdo |
|---|---|
| [01 - Especificação](docs/01-especificacao.md) | Requisitos funcionais e regras de negócio |
| [02 - Arquitetura](docs/02-arquitetura.md) | Componentes, motor de descoberta, estrutura do código gerado |
| [03 - CLI](docs/03-cli.md) | Fluxo interativo, flags, parâmetros mínimos obrigatórios |
| [04 - Roadmap](docs/04-roadmap.md) | Fases e tiers de serviços suportados |
| [05 - Decisões e pendências](docs/05-decisoes-e-pendencias.md) | Registro de decisões e itens ainda em aberto |
| [06 - Permissões IAM](docs/06-permissoes-iam.md) | Permissões mínimas de leitura exigidas do cliente |
| [07 - Versões](docs/07-versoes.md) | Versões de Terraform, provider e Python de referência |
| [08 - Desenvolvimento](docs/08-desenvolvimento.md) | Testes, estrutura do código, como adicionar tipos ao catálogo |

## Stack

- **Python** (≥ 3.12) + **boto3**
- **Typer** (comandos e flags) + **Rich** (saída no terminal) + **Questionary** (perguntas interativas)
- **Terraform** (somente Terraform; OpenTofu fora de escopo)

## Contribuindo

Issues e pull requests (a partir de um fork) são bem-vindos. Leia o [CONTRIBUTING.md](CONTRIBUTING.md). Vulnerabilidades: [SECURITY.md](SECURITY.md).

## Licença

[Apache 2.0](LICENSE). Mantido pela [Krypton Cloud](https://krypton-cloud.com).

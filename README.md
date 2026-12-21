# Infrascribe

**Infrascribe — o as-built da sua nuvem, em código.**

[![CI](https://github.com/Krypton-Cloud/aws-terraformizando/actions/workflows/ci.yml/badge.svg)](https://github.com/Krypton-Cloud/aws-terraformizando/actions/workflows/ci.yml)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)

**Português** · [English](README.en.md)

> O projeto se chamava **aws-terraformizando**. O comando antigo `tfz` e as variáveis `TFZ_*` continuam funcionando nesta versão, com aviso; use `iscribe` e `ISCRIBE_*`.

CLI interativa (com modo não interativo via flags) que **lê** uma conta AWS existente (Azure e GCP em testes, ver abaixo) e gera código **Terraform** confiável e gerenciável a partir do ambiente real, com documentação e diagrama da infraestrutura.

> **Status:** Fases 1 e 2 concluídas: o **Tier 1 (rede)** gera código Terraform validado com plan sem alterações
> (imports, pós-processamento, variáveis por região, README e diagramas PNG/SVG).
> A documentação em `docs/` é a fonte de verdade do projeto.

> ⚠️ **Azure e GCP estão em testes.** Só a **AWS** é suportada para uso com clientes.
> O Azure já faz a descoberta (`iscribe discover --cloud azure`: inventário e relatório de cobertura), ainda sem
> validação numa subscription real e sem geração de código; o GCP ainda não tem nada implementado.
> Acompanhe em [11 - Multicloud](docs/11-multicloud.md).

## Início rápido

Com a **imagem oficial** (recomendado): só precisa de Docker e do seu `~/.aws`. Terraform, provider, tflint, Graphviz e AWS CLI
vêm na imagem, em versões travadas ([09 - Imagem oficial](docs/09-container.md)).

```bash
export ISCRIBE_IMAGE=ghcr.io/krypton-cloud/infrascribe:0.2.0-aws
scripts/iscribe-docker aws sso login --profile cliente --use-device-code   # ou aws sso login no host
scripts/iscribe-docker run                                                # descoberta + geração + validação
```

Sem container, com `uv` (o resultado depende das versões instaladas; `iscribe doctor` avisa):

```bash
uv sync --all-extras
uv run iscribe doctor
uv run iscribe connect
uv run iscribe discover
uv run iscribe generate output/<conta>/<data>   # Tier 1: VPC, subnets, rotas, gateways, SGs, NACLs...
```

Modo não interativo (todos os parâmetros mínimos são obrigatórios; ver [03 - CLI](docs/03-cli.md)):

```bash
uv run iscribe discover --non-interactive \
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
| [09 - Imagem oficial](docs/09-container.md) | Ambiente de referência em container, devcontainer, CI e publicação |
| [10 - Cobertura de serviços](docs/10-cobertura.md) | Matriz gerada do catálogo: o que é identificado, o que converte e o que já foi validado (`iscribe catalog`) |
| [11 - GCP e Azure](docs/11-multicloud.md) | Arquitetura multicloud aprovada, fases M0–M4 e decisões A-28 a A-35 |

## Stack

- **Python** (≥ 3.12) + **boto3**
- **Typer** (comandos e flags) + **Rich** (saída no terminal) + **Questionary** (perguntas interativas)
- **Terraform** (somente Terraform; OpenTofu fora de escopo)

## Contribuindo

Issues e pull requests (a partir de um fork) são bem-vindos. Leia o [CONTRIBUTING.md](CONTRIBUTING.md). Vulnerabilidades: [SECURITY.md](SECURITY.md).

## Licença

[Apache 2.0](LICENSE). Mantido pela [Krypton Cloud](https://krypton-cloud.com).

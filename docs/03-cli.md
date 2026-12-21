# 03 - CLI

Comando: `iscribe` (Infrascribe). O nome antigo `tfz` continua funcionando nesta versão, com aviso, e sai na próxima. As variáveis de ambiente são `ISCRIBE_*`; as antigas `TFZ_*` continuam aceitas, e quando as duas existem vale a `ISCRIBE_*`.

A ferramenta funciona em dois modos:

- **Interativo** (padrão): pergunta tudo que faltar, passo a passo.
- **Não interativo** (`--non-interactive`): **não pergunta nada**. Se algum parâmetro mínimo obrigatório faltar, a execução **para antes de chamar a AWS**, lista todos os parâmetros ausentes e sai com código `2`.

## Comandos

| Comando | O que faz | Toca a AWS? | Disponível |
|---|---|---|---|
| `iscribe run` | Pipeline completo: conexão → escopo → descoberta → relatório → seleção → confirmação → conversão → README/diagrama | Leitura* | ✅ Fase 2 |
| `iscribe connect` | Só valida perfil, SSO e identidade; mostra conta, alias e regiões habilitadas | Leitura | ✅ Fase 1 |
| `iscribe discover` | Conexão + escopo + descoberta + relatório de cobertura. Grava `discovery.json` e `coverage-report.md` | Leitura | ✅ Fase 1 |
| `iscribe generate` | Seleção, confirmação, geração e validação do código a partir de um `discovery.json` | Leitura* | ✅ Fase 2 (Tier 1) |
| `iscribe validate` | Reexecuta só a validação (fmt, validate, tflint, plan) num diretório de saída existente | Leitura* | ✅ Fase 2 |
| `iscribe report` | Reexibe o relatório de cobertura de uma execução anterior | Não | ✅ Fase 1 |
| `iscribe doctor` | Verifica pré-requisitos (Python, Terraform, tflint, Graphviz, AWS CLI, lock do provider) contra as versões de referência e diz se roda na imagem oficial | Não | ✅ Fase 1 |
| `iscribe catalog` | Cobertura de serviços: tipos do catálogo, recurso Terraform, escopo e se já converte (`--markdown` gera [10 - Cobertura](10-cobertura.md)) | Não | ✅ |

\* Lê a AWS por meio do `terraform plan` (A-13/A-14), usando o mesmo perfil. Nunca `apply`.

## Fluxo interativo (`iscribe run`)

1. **Perfil** — lista os perfis do `~/.aws/config`; recusa perfis com `role_arn`. Se for SSO e o token estiver expirado, pede `aws sso login --profile <perfil>` e aguarda.
2. **Identidade** — mostra conta, alias e ARN; pede confirmação de que é a conta certa.
3. **Cliente e operador** — nome do cliente (proprietário da conta) e nome do operador.
4. **Regiões** — lista de regiões habilitadas com seleção múltipla (inclui "todas").
5. **Descoberta** — barra de progresso por região/serviço; globais primeiro.
6. **Relatório de cobertura** — tabela com ✅ ⚠️ ❌ 🔒 ❓ e totais.
7. **Seleção** — todos os convertíveis, filtros (região, serviço, tipo, tag, VPC) ou item a item.
8. **Confirmação final** — lista completa do que será convertido; exige confirmação explícita.
9. **Geração** — `imports.tf` → `terraform plan -generate-config-out` → pós-processamento → tfvars por região.
10. **Validação** — fmt, validate, tflint e plan por contexto; tabela com o resultado e divergências.
11. **Documentação** — README (PT-BR) e diagramas (Mermaid + PNG/SVG).
12. **Resumo** — caminho da saída, resultado da validação e próximos passos.

## Flags

### Parâmetros mínimos obrigatórios no modo não interativo

| Comando | Obrigatórios |
|---|---|
| `iscribe connect` | `--profile` (AWS) ou `--subscription-id` (Azure) |
| `iscribe discover` | `--profile` (AWS) ou `--subscription-id` (Azure), `--regions`, `--client-name`, `--operator-name`, `--output-dir` |
| `iscribe generate` | `--selection`, `--yes` (o perfil e a conta vêm do `discovery.json`) |
| `iscribe run` | todos da tabela abaixo |

Cada flag também pode vir da variável de ambiente indicada.

| Flag | Variável de ambiente | Descrição | Exemplo |
|---|---|---|---|
| `--profile` | `ISCRIBE_PROFILE` | Perfil do `~/.aws/config` | `cliente-prod` |
| `--regions` | `ISCRIBE_REGIONS` | Regiões separadas por vírgula, ou `all` | `us-east-1,sa-east-1` |
| `--client-name` | `ISCRIBE_CLIENT_NAME` | Nome do cliente (proprietário da conta) | `"Empresa X Ltda"` |
| `--operator-name` | `ISCRIBE_OPERATOR_NAME` | Nome do operador | `"Paulo Frugis"` |
| `--selection` | `ISCRIBE_SELECTION` | `all` (todos os convertíveis) ou caminho de um `selection.json` | `all` |
| `--output-dir` | `ISCRIBE_OUTPUT_DIR` | Diretório de saída | `./output` |
| `--yes` | — | Confirma a lista final sem perguntar (substitui a etapa 8) | — |

### Opcionais

| Flag | Padrão | Descrição |
|---|---|---|
| `--non-interactive` | desligado | Ativa o modo não interativo |
| `--cloud` (`ISCRIBE_CLOUD`) | `aws` | Nuvem de origem, em `connect`, `discover`, `run` e `catalog`: `aws` ou `azure` (**em testes**: a CLI avisa a cada uso; só a AWS é suportada para clientes) (só descoberta até a M2; `run --cloud azure` e `generate` sobre uma descoberta do Azure terminam com código `2` explicando isso). `gcp` chega nas fases M3–M4 ([11 - Multicloud](11-multicloud.md)). Outro valor termina com código `2` antes de qualquer chamada. `generate`, `report` e `validate` leem a nuvem da execução salva. `--profile` e `--expected-account-id` valem só para `aws` |
| `--expected-account-id` | — | Aborta se a conta do perfil for diferente (proteção contra perfil errado). **Recomendado** em automação |

### Azure (`--cloud azure`)

| Flag | Variável de ambiente | Descrição |
|---|---|---|
| `--subscription-id` | `ISCRIBE_SUBSCRIPTION_ID` | Subscription a ler. No modo interativo, se omitida, a ferramenta lista as subscriptions habilitadas da identidade para escolher |
| `--tenant-id` | `ISCRIBE_TENANT_ID` | Tenant (diretório) do login, quando a identidade tem acesso a vários |
| `--expected-subscription-id` | `ISCRIBE_EXPECTED_SUBSCRIPTION_ID` | Aborta (código `5`) se a subscription for outra. **Recomendado** em automação |
| `--device-code` | — | Login por device code direto pelo SDK, sem a sessão do `az` (vale só para a execução) |

O Azure roda na imagem `runtime-azure` ([09 - Imagem oficial](09-container.md)), que traz o Azure CLI travado: nada de Azure precisa existir no host. Sem `--device-code`, a ferramenta usa a sessão do `az` **de dentro do container** (A-30), feita uma vez com `az login --use-device-code` e gravada em `~/.infrascribe/azure` no host (nunca o `~/.azure` do operador). Uma subscription por execução; as regiões vêm de `GET /subscriptions/{id}/locations` (só as físicas). Resource groups e recursos sem região (DNS, Front Door, alertas) vão para o contexto `global`.

```bash
scripts/iscribe-docker az login --use-device-code --tenant <tenant-id>
scripts/iscribe-docker discover --cloud azure --non-interactive \
  --subscription-id <subscription-id> --expected-subscription-id <subscription-id> \
  --regions brazilsouth,eastus2 --client-name "Empresa X" --operator-name "Fulano" --output-dir ./output
```
| `--include-services` / `--exclude-services` | todos | Filtra serviços (ex.: `ec2,s3`) |
| `--include-tags` | — | Filtra por tag (`Env=prod`) |
| `--max-workers` | `8` | Paralelismo de chamadas dentro de uma região |
| `--log-level` | `info` | `debug`, `info`, `warning`, `error` |
| `--no-diagram` | desligado | **Não permitido**: README e diagrama são obrigatórios. Flag não existe de propósito |

### Exemplo não interativo

```bash
iscribe run --non-interactive \
  --profile cliente-prod \
  --expected-account-id 123456789012 \
  --regions us-east-1,sa-east-1 \
  --client-name "Empresa X Ltda" \
  --operator-name "Paulo Frugis" \
  --selection all \
  --output-dir ./output \
  --yes
```

### Exemplo de parâmetro faltando

```
$ iscribe run --non-interactive --profile cliente-prod
Erro: parâmetros obrigatórios ausentes no modo não interativo:
  --regions        (ou ISCRIBE_REGIONS)
  --client-name    (ou ISCRIBE_CLIENT_NAME)
  --operator-name  (ou ISCRIBE_OPERATOR_NAME)
  --selection      (ou ISCRIBE_SELECTION)
  --output-dir     (ou ISCRIBE_OUTPUT_DIR)
  --yes
Nenhuma chamada à AWS foi feita.
```

## `iscribe generate`

```bash
# interativo: escolhe os tipos, mostra a lista final e pede confirmação
iscribe generate output/123456789012-exemplo/2026-12-05_101500

# não interativo
iscribe generate output/123456789012-exemplo/2026-12-05_101500 --non-interactive \
  --selection aws_vpc,aws_subnet,aws_route_table --yes
```

| Flag | Descrição |
|---|---|
| `--selection` (`ISCRIBE_SELECTION`) | `all`, tipos Terraform separados por vírgula ou caminho de um `selection.json` salvo |
| `--yes` | Confirma a lista final sem perguntar |
| `--contexts` | Só estes contextos (`global`, `us-east-1`...) |
| `--vpc` | Só recursos destas VPCs |
| `--profile` | Outro perfil para o plan (padrão: o da descoberta). A conta precisa ser a mesma da descoberta |
| `--skip-validation` | Não roda fmt/validate/tflint/plan no fim |
| `--git-init` | `git init` + commit inicial no diretório de saída (D-11) |

Dependências entram automaticamente (subnet → VPC, rota → internet gateway) e aparecem como "dependência" na lista final. Associações de route table e de DHCP options são derivadas e aparecem como "associação".

## Códigos de saída

| Código | Significado |
|---|---|
| `0` | Sucesso |
| `1` | Erro inesperado |
| `2` | Parâmetros obrigatórios ausentes ou inválidos |
| `3` | Falha de autenticação (perfil inexistente, SSO expirado, perfil com assume role) |
| `4` | Conta diferente de `--expected-account-id` |
| `5` | Operador cancelou na confirmação |
| `6` | Geração concluída, mas a validação falhou (plan com alterações, erro de validate ou tflint). Ver `inventory/validation-report.md` |

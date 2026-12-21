# 01 - Especificação

## 1. Objetivo

Trazer ambientes AWS já existentes para a gestão do Terraform. A ferramenta lê a conta do cliente, lista **todos** os recursos que for possível listar, deixa o operador escolher o que converter, valida a seleção e gera código Terraform documentado e com diagrama.

## 2. Atores

| Ator | Papel |
|---|---|
| **Operador** | Pessoa que executa a ferramenta e gera o código. Nome registrado no README gerado. |
| **Cliente (proprietário da conta)** | Dono da conta AWS lida. Nome registrado no README gerado. |

## 3. Fluxo funcional

```
[1] Conexão ──> [2] Escopo ──> [3] Descoberta ──> [4] Relatório de cobertura
                                                          │
[8] README + diagrama <── [7] Conversão <── [6] Confirmação final <── [5] Seleção
```

### RF-01 Conexão
- Autenticação **somente** por perfis do `~/.aws/config` (credenciais estáticas do perfil ou **AWS IAM Identity Center / SSO**).
- **Não suportado:** assume role entre contas (perfis com `role_arn` + `source_profile`/`credential_source`). A ferramenta detecta e recusa esses perfis com mensagem clara.
- Perfis SSO: se o token estiver expirado, a ferramenta orienta o operador a rodar `aws sso login --profile <perfil>` e aguarda; ela não armazena tokens nem credenciais.
- Validação inicial com `sts:GetCallerIdentity`: mostra conta, ARN da identidade e alias da conta (`iam:ListAccountAliases`).
- Teste de permissões: chamadas de leitura de amostra; falta de permissão é registrada no relatório, não interrompe a execução.

### RF-02 Escopo
- **Sempre uma única conta** por execução (a do perfil escolhido).
- Lista as regiões habilitadas na conta (`ec2:DescribeRegions`) e o operador escolhe **uma, várias ou todas**.
- Processamento **linear**: primeiro os recursos **globais** (IAM, Route 53, CloudFront, etc.), depois uma região por vez, na ordem escolhida.
- **Sem duplicação**: cada recurso é identificado por ARN (ou chave equivalente) e entra em um único contexto (global ou uma região).

### RF-03 Descoberta
- Cobre **tudo que pode ser listado via boto3 / AWS CLI** com chamadas de leitura (`List*`, `Describe*`, `Get*` de metadados).
- **Proibido** usar serviços que exigem habilitação ou cobram: AWS Config, Resource Explorer, Cloud Control API (ver pendência D-09), Cost Explorer, CloudWatch `GetMetricData`, etc. Ver lista de bloqueio em [02 - Arquitetura](02-arquitetura.md#chamadas-bloqueadas).
- **Nunca** ler valores de segredos (`secretsmanager:GetSecretValue`, `ssm:GetParameter` com descriptografia, `kms:Decrypt`).
- **Verificação cruzada** com a Resource Groups Tagging API (`GetResources`, gratuita e sem habilitação): ARNs que aparecem lá e não foram encontrados pela varredura entram como ❓ não classificado (A-17).
- **Catálogos públicos da AWS** (modelos do Bedrock, controles do Security Hub, localizações do Route 53...) não são recursos da conta: ficam fora do inventário e aparecem contados em "operações ignoradas" (A-19).
- Recursos criados pela própria AWS (VPC default, service-linked roles, chaves KMS gerenciadas pela AWS, etc.) **entram na lista** e são convertidos sempre que o Terraform permitir (ver RF-07).

### RF-04 Relatório de cobertura (terminal + arquivo)
Exibido de forma **explícita no terminal** (tabela Rich) e salvo em `inventory/coverage-report.md`. Cada recurso recebe exatamente um status:

| Status | Significado |
|---|---|
| ✅ **Convertível** | Existe conversor para o tipo; pode ser selecionado. |
| ⚠️ **Somente referência** | Não pode ser gerenciado pelo Terraform (ex.: chave KMS gerenciada pela AWS); será gerado como `data source`. |
| ❌ **Não convertível** | Encontrado na conta, mas sem conversor no tier atual. Mostrado com o motivo. |
| 🔒 **Sem permissão** | A listagem falhou por falta de permissão; o recurso pode existir. |
| ❓ **Não classificado** | Retorno de API encontrado mas ainda não mapeado para um tipo de recurso, ou ARN visto só pela Tagging API. |
| ⏭️ **Fora das regiões selecionadas** | Recurso listado globalmente (ex.: bucket S3) que pertence a uma região não escolhida. |

Totais por status, por serviço e por região aparecem no topo do relatório.

### RF-05 Seleção
- O operador escolhe: **todos os convertíveis**, ou filtra por **região, serviço, tipo, tag, VPC**, ou marca item a item.
- A seleção é salva em `inventory/selection.json` para reexecução (modo não interativo).

### RF-06 Confirmação final (camada de validação)
- Antes de gerar qualquer código, a ferramenta mostra a **lista final** (agrupada por contexto global/região e serviço), com totais e dependências que entraram automaticamente (ex.: subnet selecionada traz a VPC dela; ver pendência D-05).
- O operador precisa confirmar explicitamente. No modo não interativo, a confirmação só ocorre com `--yes`.

### RF-07 Conversão
- Gera código Terraform por contexto: `global/` e `regions/<região>/`.
- **Um `.tfvars` por região** com os valores específicos daquela região, permitindo replicar o ambiente em outra região/conta (detalhes em [02 - Arquitetura](02-arquitetura.md#estrutura-do-código-gerado)).
- Recursos padrão da AWS usam os recursos `aws_default_*` do provider (`aws_default_vpc`, `aws_default_subnet`, `aws_default_security_group`, `aws_default_route_table`, `aws_default_network_acl`); service-linked roles usam `aws_iam_service_linked_role`; o que não for gerenciável vira `data`.
- Método de conversão (A-13): blocos `import {}` + `terraform plan -generate-config-out` + pós-processamento em Python. Detalhes em [02 - Arquitetura](02-arquitetura.md#pipeline-de-conversão).

### RF-07a Validação pós-geração (A-14)
- Para cada contexto (global e cada região): `terraform init`, `terraform fmt -check`, `terraform validate`, `tflint` e `terraform plan`.
- **Nunca** `terraform apply`.
- **Critério de sucesso:** o plan mostra apenas importações (`N to import, 0 to add, 0 to change, 0 to destroy`).
- Qualquer diferença vai para `inventory/validation-report.md` (recurso, atributo, valor no código x valor real) e aparece no terminal; a execução termina com código 6. O código gerado é mantido para revisão.

### RF-08 Documentação gerada (obrigatória)
Toda geração cria um `README.md` na raiz da saída contendo, no mínimo:
- Data e hora da geração (UTC e fuso local)
- Nome do **cliente (proprietário da conta)**, ID e alias da conta
- Nome do **operador**
- Versões de ferramenta, Terraform e provider usados
- Regiões processadas
- Lista de recursos gerenciados (por contexto e serviço) e lista de recursos **não convertidos com motivo**
- Documentação minuciosa por recurso: identificação, configurações relevantes, dependências, tags
- Como usar o código (init, plan, replicação via tfvars)
- Resultado da validação (RF-07a)

Origem dos campos (A-15):

| Campo | Origem |
|---|---|
| Nome do cliente | Digitado pelo operador ou `--client-name` (obrigatório) |
| Nome do operador | Digitado pelo operador ou `--operator-name` (obrigatório) |
| ID da conta | `sts:GetCallerIdentity` |
| Alias da conta | `iam:ListAccountAliases` (se existir) |
| Identidade usada | ARN do `GetCallerIdentity` |
| Data/hora, versões | Ambiente local no momento da geração |

Idioma: **PT-BR**.

### RF-09 Diagrama (obrigatório, A-16)
- **Mermaid** dentro do README: visão geral por região (VPCs, subnets por AZ, principais recursos e conexões). Renderiza no GitHub/GitLab e fica versionado junto com o código.
- **PNG e SVG** com ícones oficiais AWS em `diagrams/`, um arquivo por VPC e um de visão geral por região, gerados com a biblioteca `diagrams` (requer Graphviz).
- Recursos sem VPC (S3, IAM, Lambda fora de VPC, etc.) aparecem em um grupo próprio por serviço.
- Contas grandes: os diagramas são divididos por VPC/região para continuarem legíveis.

## 4. Requisitos não funcionais

| ID | Requisito |
|---|---|
| RNF-01 | Somente leitura na AWS. Nenhum código de escrita (`Create*`, `Put*`, `Update*`, `Delete*`, `Modify*`...) pode existir no projeto; verificação automatizada no CI do projeto. |
| RNF-02 | Nenhuma credencial, token ou valor de segredo gravado em disco ou log. |
| RNF-03 | Tolerância a throttling: retries com backoff (`botocore` modo `adaptive`) e paralelismo controlado. |
| RNF-04 | Execução reproduzível: `selection.json` + flags reproduzem a mesma geração. |
| RNF-05 | Log de auditoria por execução em `inventory/run.log` (sem dados sensíveis). |
| RNF-06 | Documentação de uso completa e sempre atualizada com as flags reais. |

## 5. Fora de escopo (por enquanto)

- Importação de templates CloudFormation → [Roadmap](04-roadmap.md#futuro)
- Multi-conta / AWS Organizations / assume role
- OpenTofu
- Qualquer execução de `apply`

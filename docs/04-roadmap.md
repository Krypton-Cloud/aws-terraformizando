# 04 - Roadmap

A **descoberta** cobre tudo que for listável desde a Fase 1. Os **tiers** definem em que ordem os **conversores** (descoberto → Terraform) são construídos. Recurso sem conversor aparece como ❌ **Não convertível** no relatório até seu tier ser entregue.

## Fases

| Fase | Entrega | Critério de pronto |
|---|---|---|
| **0 - Especificação** | Esta documentação | ✅ Concluída em 2026-11-09 (decisões A-01 a A-16) |
| **1 - Fundação** ✅ | `iscribe doctor`, `connect`, autenticação (perfil + SSO), escolha de regiões, motor de descoberta genérico, lista de bloqueio, deduplicação, relatório de cobertura, `discovery.json` | `iscribe discover` lista a conta inteira sem nenhuma chamada fora da lista permitida |
| **2 - Seleção e geração base** ✅ | Seleção, confirmação final, `selection.json`, estrutura de saída, `imports.tf`, pipeline `generate-config-out` + pós-processamento, tfvars por região, validação completa com plan, README PT-BR, diagramas Mermaid + PNG/SVG | Execução ponta a ponta com o Tier 1 terminando em plan sem alterações |
| **3+ - Tiers de conversores** | Um tier por entrega (tabela abaixo) | Cada tipo do tier com teste de conversão e validação com plan sem alterações (A-14) |

### Andamento da Fase 2 (2026-12-21)

| Item | Status |
|---|---|
| `iscribe generate` / `iscribe validate`, seleção, dependências, `selection.json` | ✅ |
| Estrutura de saída, `imports.tf`, `versions.tf`, `providers.tf`, `backend.tf` comentado | ✅ |
| Pipeline `generate-config-out` + autocorreção + pós-processamento | ✅ |
| Variáveis por região (zonas, CIDRs) e sensíveis | ✅ |
| Validação fmt/validate/tflint/plan + `validation-report.md` | ✅ |
| README PT-BR com Mermaid | ✅ |
| Conversores do Tier 1 | ✅ código e testes; validado com `terraform validate` real sobre saída de referência |
| Plan sem alterações numa conta real | ✅ 2026-12-21, conta real de teste (us-east-1): 39 recursos de rede, `39 to import, 0 to add, 0 to change, 0 to destroy` |
| Diagramas PNG/SVG (biblioteca `diagrams`) | ✅ visão geral por região + uma por VPC, SVG portátil |
| `iscribe run` (pipeline completo num comando) | ✅ |
| Imagem oficial: ambiente reproduzível, provider travado, tflint e Graphviz sempre presentes (A-26, A-27, [09](09-container.md)) | ✅ 2026-12-21; plan sem alterações na conta real dentro da imagem |

## Tiers de conversores

### Tier 1 — Rede
VPC (incl. `aws_default_vpc`), subnets (incl. default), route tables e associações, internet gateway, egress-only IGW, NAT gateway, Elastic IP, security groups e regras, network ACLs, VPC endpoints, VPC peering, DHCP options, prefix lists, flow logs.

### Tier 2 — Computação
EC2 instances, EBS volumes e attachments, key pairs, launch templates, Auto Scaling groups e políticas, placement groups, ELB (ALB/NLB/GWLB/Classic), target groups e listeners/regras.

### Tier 3 — Identidade e segurança
IAM: roles, policies gerenciadas pelo cliente, attachments, users, groups, instance profiles, service-linked roles, OIDC/SAML providers. KMS (chaves do cliente e aliases; chaves AWS como `data`), ACM, Secrets Manager e SSM Parameter Store (**somente metadados**, valores como variável `sensitive`), WAFv2.

### Tier 4 — Dados e armazenamento
S3 (bucket e sub-recursos: versionamento, criptografia, policy, lifecycle, CORS, public access block, logging, replicação), RDS/Aurora (instâncias, clusters, subnet groups, parameter groups), DynamoDB, ElastiCache, EFS, Backup.

### Tier 5 — Serverless e integração
Lambda (funções, layers, permissões, event source mappings, aliases), API Gateway (REST e HTTP), SQS, SNS, EventBridge (barramentos, regras, targets, scheduler), Step Functions.

### Tier 6 — Containers
ECR, ECS (clusters, serviços, task definitions, capacity providers), EKS (cluster, node groups, add-ons, access entries).

### Tier 7 — DNS e borda
Route 53 (zonas, registros, health checks, resolver), CloudFront (distribuições, OAC, cache/response policies, functions).

### Tier 8 — Observabilidade e governança
CloudWatch (log groups, alarmes, dashboards), CloudTrail, SSM (documentos, associações), Budgets — **bloqueado** (A-18): a API pode cobrar por chamada.

### Tiers seguintes
Definidos a partir do relatório de cobertura de clientes reais: os tipos que mais aparecem como ❌ sobem de prioridade.

## Futuro

| Item | Descrição | Observação |
|---|---|---|
| **Importação de CloudFormation** | Ler o template do cliente e convertê-lo em Terraform | Se a stack já existir, CloudFormation e Terraform passariam a disputar os mesmos recursos (drift). Antes de implementar, definir o processo de migração (ex.: `DeletionPolicy: Retain` + remoção da stack). Inclui nested stacks, StackSets e templates gerados por CDK/SAM |
| **GCP e Azure** | Mesma ferramenta para projetos GCP e subscriptions Azure | Aprovado em 2026-12-21 (A-28 a A-35): [11 - GCP e Azure](11-multicloud.md), fases M0–M4. M0 (núcleo comum) ✅ em 2026-12-21; M1 (Azure, descoberta) implementada, aguardando validação numa subscription real |
| Multi-conta | Várias contas por execução / AWS Organizations | Exigiria assume role, hoje fora de escopo |
| Detecção de importação parcial | Reexecutar numa conta já parcialmente gerenciada sem duplicar | Depende de D-06 |

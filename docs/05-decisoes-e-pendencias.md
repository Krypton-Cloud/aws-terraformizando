# 05 - Decisões e pendências

## Decisões tomadas

| ID | Data | Decisão |
|---|---|---|
| A-01 | 2026-11-09 | Stack: Python + boto3 + Typer + Rich + Questionary. |
| A-02 | 2026-11-09 | CLI interativa e modo não interativo por flags; no modo não interativo todos os parâmetros mínimos são obrigatórios e validados antes de qualquer chamada à AWS. |
| A-03 | 2026-11-09 | Somente Terraform (sem OpenTofu). A documentação registra a versão mais atual do Terraform e do provider AWS na data de cada versão do projeto ([07 - Versões](07-versoes.md)). |
| A-04 | 2026-11-09 | Autenticação somente por `~/.aws/config` (perfil e SSO). Assume role entre contas não é suportado. |
| A-05 | 2026-11-09 | A ferramenta é somente leitura: nunca executa `apply` nem qualquer escrita na AWS. |
| A-06 | 2026-11-09 | Uma conta por execução; o operador escolhe as regiões; processamento linear (globais primeiro, depois região por região), sem duplicar recursos. |
| A-07 | 2026-11-09 | Um `.tfvars` por região, permitindo replicar o ambiente. |
| A-08 | 2026-11-09 | Descoberta apenas com listagens via boto3/AWS CLI. Sem AWS Config, Resource Explorer ou Cloud Control, para não gerar custo nem depender de nada habilitado na conta do cliente. |
| A-09 | 2026-11-09 | Relatório de cobertura explícito no terminal, com convertidos/convertíveis e não convertíveis existentes na conta. |
| A-10 | 2026-11-09 | Recursos criados pela AWS (VPC default, service-linked roles, etc.) entram na lista e são convertidos. |
| A-11 | 2026-11-09 | Conversores entregues em tiers; toda a documentação do que será construído existe antes do início do código. |
| A-12 | 2026-11-09 | Importação de CloudFormation vai para o roadmap futuro. |
| A-13 | 2026-11-09 | (era D-01) Conversão: a ferramenta gera blocos `import {}` a partir do inventário, roda `terraform plan -generate-config-out` (provider oficial, somente leitura) e pós-processa o HCL em Python: remove atributos computados, troca IDs por referências, extrai variáveis para o tfvars da região e separa em um arquivo por serviço. Terraformer não será usado. |
| A-14 | 2026-11-09 | (era D-07) Validação completa dentro da ferramenta: `terraform fmt`, `terraform validate`, `tflint` e `terraform plan` (nunca `apply`). Sucesso = plan com 0 para adicionar, alterar ou destruir, apenas importações. Divergências vão para `inventory/validation-report.md` e a saída é o código 6. |
| A-15 | 2026-11-09 | (era D-08) Nome do cliente e do operador sempre informados pelo operador (tela ou flag); ID e alias da conta lidos da AWS; README gerado em PT-BR. |
| A-16 | 2026-11-09 | (era D-10) Diagrama em Mermaid dentro do README e PNG/SVG com ícones AWS por VPC/região (biblioteca `diagrams`, depende de Graphviz). |
| A-17 | 2026-11-09 | Descoberta usa a Resource Groups Tagging API (`GetResources`, sem custo, sem habilitação) como verificação cruzada: ARNs não encontrados pela varredura entram como "não classificado". **Proposta na Fase 1, confirmar.** |
| A-18 | 2026-11-09 | Budgets bloqueado na descoberta até confirmar se a API cobra por chamada. Contatos da conta (`account:GetContactInformation`) nunca são lidos (dados pessoais). |
| A-19 | 2026-11-09 | Catálogos públicos da AWS (ARN com conta `aws` ou sem conta com região, e operações de referência listadas em `aws/policy.py`) não entram no inventário; aparecem contados em "operações ignoradas". Motivo: na primeira conta real eram 94% dos itens e escondiam os recursos do cliente. **Proposta, confirmar.** |

## Pendências

Nenhuma pendência bloqueante restante. As abaixo têm proposta inicial e podem ser decididas durante a Fase 2.

| ID | Tema | Pergunta | Proposta inicial | Bloqueia |
|---|---|---|---|---|
| D-02 | Organização dos `.tf` | Um arquivo por serviço (proposto) ou módulos por camada (rede, compute, dados)? | Arquivo por serviço na v1; módulos em versão posterior | Fase 2 |
| D-03 | Nomes no Terraform | Como nomear os recursos (`aws_vpc.<nome>`)? | Tag `Name` normalizada em snake_case; sem tag, tipo + ID curto | Fase 2 |
| D-04 | Referência global ↔ regional | Como uma região referencia recursos do contexto `global` (ex.: role IAM)? | Variáveis no tfvars da região (simples, replicável); `terraform_remote_state` como opção | Fase 2 |
| D-05 | Dependências na seleção | Selecionar um recurso traz automaticamente as dependências (subnet → VPC)? | Sim, marcadas como "incluída por dependência" na confirmação final, com opção de trocar por variável | Fase 2 |
| D-06 | Backend do state | State local ou S3? Quem cria o bucket? | Gerar `backend.tf` comentado com exemplo S3 + lock nativo (`use_lockfile`); padrão local. A ferramenta não cria o bucket (somente leitura) | Fase 2 |
| D-09 | Cloud Control API | A Cloud Control API não precisa ser habilitada e, pela página de preços da AWS, não cobra para tipos nativos (só para extensões de terceiros); o acesso é por boto3. Reavaliar como fonte complementar de descoberta? | Manter bloqueada (A-08) até confirmação | — |
| D-11 | Versionamento da saída | Rodar `git init` + commit inicial no diretório de saída? | Opcional via flag `--git-init` | Fase 2 |
| D-12 | Segredos no código | Confirmar: valores sensíveis (senha mestre RDS, valores de segredos, variáveis de ambiente marcadas como sensíveis) viram variáveis `sensitive` sem valor no tfvars | Sim | Fase 2 |

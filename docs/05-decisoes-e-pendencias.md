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
| A-17 | 2026-11-09 | Descoberta usa a Resource Groups Tagging API (`GetResources`, sem custo, sem habilitação) como verificação cruzada: ARNs não encontrados pela varredura entram como "não classificado". Confirmada em 2026-12-21. |
| A-18 | 2026-11-09 | Budgets bloqueado na descoberta (a API pode cobrar por chamada); só será liberado com confirmação de preço documentada. Contatos da conta (`account:GetContactInformation`) nunca são lidos (dados pessoais). Confirmada em 2026-12-21. |
| A-19 | 2026-11-09 | Catálogos públicos da AWS (ARN com conta `aws` ou sem conta com região, e operações de referência listadas em `aws/policy.py`) não entram no inventário; aparecem contados em "operações ignoradas". Motivo: na primeira conta real eram 94% dos itens e escondiam os recursos do cliente. Confirmada em 2026-12-21. |
| A-20 | 2026-12-05 | (era D-02) Um arquivo por serviço; o Tier 1 de rede fica em `vpc.tf`. Módulos por camada ficam para uma versão posterior. |
| A-21 | 2026-12-05 | (era D-03) Nome Terraform = tag `Name` em snake_case; sem tag, o nome do catálogo; sem nenhum, `<tipo>_<fim do ID>`. Recursos padrão: `default`, `default_<zona>`, e SG/NACL/route table padrão com o nome da VPC. Colisões ganham `_2`, `_3`. |
| A-22 | 2026-12-05 | (era D-05) Dependências entram automaticamente: qualquer ID de outro recurso convertível do mesmo contexto citado na resposta da API. Aparecem como "dependência" na confirmação final. |
| A-23 | 2026-12-05 | (era D-06) State local por padrão; `backend.tf` com exemplo S3 + `use_lockfile` comentado. A ferramenta não cria bucket. |
| A-24 | 2026-12-05 | (era D-11) `--git-init` opcional faz `git init` + commit inicial na saída. |
| A-25 | 2026-12-05 | (era D-12) Valores sensíveis viram variáveis `sensitive` com `default = null` e ficam comentados no tfvars. |
| A-26 | 2026-12-21 | A imagem oficial (`ghcr.io/krypton-cloud/aws-terraformizando`) é o ambiente de referência: Python, Terraform, provider AWS (espelho local + lock), tflint com plugin AWS, Graphviz e AWS CLI em versões travadas e verificadas. Do host só vêm o Docker e o `~/.aws`. O devcontainer e o CI usam a mesma imagem. Ver [09 - Imagem oficial](09-container.md). |
| A-27 | 2026-12-21 | Versões numa fonte única (`versions.toml`) e provider AWS em **versão exata** no código gerado (substitui o `~>` de A-03): o código que o `generate-config-out` escreve muda entre versões do provider. Atualizar é um processo explícito: suíte + plan sem alterações numa conta de teste antes de publicar a imagem. |
| A-28 | 2026-12-21 | (era D-13) Um pacote só com `--cloud aws\|azure\|gcp` e núcleo comum. Nome do produto: **Infrascribe** (pacote `infrascribe`, comando `iscribe`, repositório `Krypton-Cloud/infrascribe`, imagem `ghcr.io/krypton-cloud/infrascribe`); o GitHub redireciona o nome antigo. Motivos: "Terraform" é marca da HashiCorp e prende o produto a uma ferramenta; o nome comunica o que entrega (registrar fielmente a infraestrutura existente) em qualquer nuvem. Livre no PyPI em 2026-12-21; domínio e INPI a conferir. |
| A-29 | 2026-12-21 | (era D-14) GCP: autenticação só pelo ADC do usuário (`gcloud auth application-default login`). Impersonação de service account fica fora, como o assume role na AWS. |
| A-30 | 2026-12-21 | (era D-15) Azure: `az login` (credencial do Azure CLI), com device code como alternativa; um tenant e uma subscription por execução, ambos explícitos, com `--expected-subscription-id`. |
| A-31 | 2026-12-21 | (era D-16) GCP: descoberta pelo Cloud Asset Inventory usando o projeto do operador como projeto de cota (`--quota-project`), sem habilitar nada no cliente. Sem projeto de cota, varre só as APIs já habilitadas no projeto do cliente (lista do Service Usage). |
| A-32 | 2026-12-21 | (era D-17) Azure: descoberta pelo Resource Graph (gratuito, sem habilitação, papel Reader) e `GET` do ARM por recurso quando precisar de detalhes. |
| A-33 | 2026-12-21 | (era D-18) Contextos: no GCP, redes, rotas e firewall ficam no contexto `global`; no Azure, os resource groups ficam no contexto `global` e as regiões os referenciam por variáveis. |
| A-34 | 2026-12-21 | (era D-19) Uma imagem por nuvem a partir da mesma base (`:aws`, `:azure`, `:gcp`); `latest` continua sendo a da AWS. |
| A-35 | 2026-12-21 | (era D-20) Ordem: Fase M0 (núcleo comum), Azure (M1–M2), depois GCP (M3–M4). |

## Pendências

Nenhuma pendência bloqueante restante. As abaixo têm proposta inicial e podem ser decididas durante a Fase 2.

| ID | Tema | Pergunta | Proposta inicial | Bloqueia |
|---|---|---|---|---|
| D-04 | Referência global ↔ regional | Como uma região referencia recursos do contexto `global` (ex.: role IAM)? | Variáveis no tfvars da região (simples, replicável); `terraform_remote_state` como opção | Fase 2 |
| D-09 | Cloud Control API | A Cloud Control API não precisa ser habilitada e, pela página de preços da AWS, não cobra para tipos nativos (só para extensões de terceiros); o acesso é por boto3. Reavaliar como fonte complementar de descoberta? | Manter bloqueada (A-08) até confirmação | — |

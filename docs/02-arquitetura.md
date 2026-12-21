# 02 - Arquitetura

## Visão geral dos componentes

O código tem um **núcleo comum**, que não conhece nenhuma nuvem, e uma **camada por nuvem** em `clouds/<nuvem>/` ([11 - Multicloud](11-multicloud.md)). O que o núcleo precisa saber de uma nuvem chega por um `CloudRules` (`cloud.py`), obtido com `get_rules(nuvem)`. Hoje existem `clouds/aws/` (descoberta e geração) e `clouds/azure/` (só descoberta, M1).

```
src/infrascribe/
├── __init__.py         # versão, nome do produto e endereço do repositório
├── env.py              # variáveis ISCRIBE_* (aceita as antigas TFZ_*)
├── cloud.py            # contrato núcleo ↔ nuvem (CloudRules, TerraformProvider), get_rules;
│                       #   DISCOVERY_CLOUDS e GENERATION_CLOUDS
├── errors.py           # erros comuns às nuvens: ReadOnlyViolation, AuthError, ScopeMismatchError
├── versions.toml       # fonte única de versões: Terraform, tflint, imagem e [provider.<nuvem>] (A-27)
├── doctor.py           # pré-requisitos e versões de referência
├── cli/
│   ├── app.py          # Typer: doctor, catalog, connect, discover, report, generate, run, validate (--cloud)
│   └── params.py       # parâmetros mínimos obrigatórios, códigos de saída, regiões
├── ui/report.py        # relatório de cobertura no terminal (Rich)
├── inventory/
│   ├── models.py       # InventoryItem, CallRecord, DiscoveryResult (pydantic; cloud, scope_id)
│   ├── coverage.py     # status de cobertura e agregações; tiers implementados por nuvem
│   ├── matrix.py       # matriz de cobertura (iscribe catalog, docs/10)
│   └── store.py        # diretório de saída, discovery.json, coverage-report.md
├── generate/           # núcleo da geração (abaixo)
└── clouds/
    ├── aws/
    │   ├── __init__.py     # configuração do boto3 (user agent, retries)
    │   ├── auth/
    │   │   ├── profiles.py     # perfis ~/.aws/config e credentials, classificação, recusa de assume role
    │   │   └── connection.py   # sessão + guarda, GetCallerIdentity, alias, regiões habilitadas
    │   ├── policy.py       # regras de segurança (deny_reason) e de relevância (discovery_skip_reason)
    │   ├── guard.py        # guarda de somente leitura instalado na sessão boto3
    │   ├── discovery/
    │   │   ├── engine.py       # motor: global → regiões, catálogo, genérico, Tagging API, deduplicação
    │   │   ├── catalog.py      # modelo e carregamento do catálogo
    │   │   ├── extract.py      # extração de itens/IDs/tags das respostas
    │   │   ├── sanitize.py     # remoção de valores sensíveis antes de gravar
    │   │   ├── scopes.py       # serviços globais e região de endpoint
    │   │   └── runner.py       # monta o motor a partir da conexão e produz o DiscoveryResult
    │   ├── catalog/*.yaml  # catálogo de tipos (um arquivo por serviço, Tiers 1–8)
    │   ├── rules.py        # CloudRules da AWS: ordem, VPC de cada item, IDs de importação, derivados,
    │   │                   #   nomes padrão, arquivos por serviço, provider/backend/tflint, textos do README
    │   └── diagram.py      # topologia AWS dos diagramas PNG/SVG e do Mermaid do README
    └── azure/
        ├── auth.py         # az da imagem ou device code, subscription, identidade, regiões
        ├── guard.py        # trava de somente leitura (política do pipeline do azure-core)
        ├── http.py         # cliente do ARM: retry, paginação, Resource Graph
        ├── catalog.yaml    # tipos do ARM → azurerm, tier, escopo (catalog.py carrega)
        ├── discovery.py    # Resource Graph → InventoryItem; contextos e itens criados pelo Azure
        └── sanitize.py     # remoção de valores sensíveis antes de gravar
```

Núcleo da geração, em `generate/` (recebe a nuvem da seleção e usa as regras dela):

```
generate/
├── selection.py    # seleção, dependências automáticas (D-05), selection.json
├── naming.py       # nomes Terraform (D-03); nomes de recursos padrão vêm da nuvem
├── versions.py     # lê versions.toml (PROVIDERS por nuvem); checagem do Terraform e ambiente (imagem/local)
├── scaffold.py     # versions.tf, providers.tf, backend.tf (D-06), imports.tf, .tflint.hcl, lock de referência
├── terraform.py    # execução do Terraform com trava de somente leitura
├── hcl.py          # leitura e edição do HCL gerado (strings, interpolações, heredocs)
├── postprocess.py  # limpeza, referências, variáveis, sensíveis (D-12), um arquivo por serviço
├── validate.py     # fmt, validate, tflint, plan + validation-report.md
├── readme.py       # README PT-BR com diagrama Mermaid por região
├── diagram.py      # orquestra os diagramas PNG/SVG (Graphviz, SVG portátil); o desenho é da nuvem
└── pipeline.py     # orquestra tudo por contexto
```

`terraform.py` só executa `version`, `init`, `plan`, `show`, `validate`, `fmt` e `providers`, recusa `-auto-approve`, `-destroy` e `-refresh-only`, e remove credenciais estáticas do ambiente para que o Terraform use apenas o perfil validado.

Somente `clouds/aws/auth` cria a sessão boto3, sempre com o guarda de somente leitura instalado antes de qualquer cliente; os demais módulos recebem a conexão já validada.

## Motor de descoberta

### Por que um motor genérico + catálogo
Para cumprir "listar TODOS os recursos" sem AWS Config / Resource Explorer, a descoberta acontece em duas camadas:

1. **Varredura genérica (cobertura máxima).** O motor percorre os modelos de serviço que já vêm no `botocore` (`session.get_available_services()`) e executa toda operação de leitura que:
   - começa com `List`, `Describe` ou `Get` (só metadados);
   - **não tem parâmetros obrigatórios**;
   - não está na lista de bloqueio.
   Usa paginadores quando existirem. Tudo que retornar vira um item bruto no inventário.

2. **Catálogo de tipos (precisão).** Arquivos `src/infrascribe/clouds/aws/catalog/<serviço>.yaml`. Arquivos YAML por serviço que dizem, para cada tipo de recurso:
   - qual operação lista o tipo (inclusive listagens dependentes, ex.: `ListTargetsByRule` precisa do nome da regra);
   - qual campo é o identificador e como montar o ARN;
   - se o tipo é **global** ou **regional**;
   - o tipo Terraform correspondente e o formato do ID de importação;
   - o tier em que o conversor existe;
   - quando o recurso é criado pela AWS (`aws_managed_when`) e qual tipo `aws_default_*` usar.

Itens da varredura genérica que não casam com o catálogo aparecem como **❓ Não classificado** no relatório. Assim nada é escondido e o catálogo cresce com o roadmap.

3. **Verificação cruzada (Tagging API).** Ao fim de cada região, `resourcegroupstaggingapi:GetResources` (gratuita, sem habilitação) lista os ARNs com tag. Os que não foram encontrados pelas camadas anteriores entram como ❓ não classificado, indicando lacunas do catálogo.

### Guarda de somente leitura
`aws/guard.py` registra um handler no evento `before-parameter-build` do botocore em **toda** a sessão. Ele roda antes de a requisição ser montada e assinada; se a operação não passar em `policy.deny_reason`, levanta `ReadOnlyViolation` e nada sai da máquina. Um teste varre os modelos do botocore de todos os serviços do catálogo e garante que nenhuma operação de escrita passa pela política.

### Global x regional e deduplicação
- Serviços globais (IAM, Route 53, CloudFront, Organizations-leitura, WAF Classic global, etc.) são varridos **uma única vez** e vão para o contexto `global`.
- Casos especiais: S3 lista todos os buckets globalmente, mas cada bucket é atribuído à **sua região** (`GetBucketLocation`).
- O registro de deduplicação usa o ARN como chave; o primeiro contexto que registra o recurso é o dono dele.

### Chamadas bloqueadas
Bloqueadas por custo, por exigirem habilitação ou por exporem segredos:

| Categoria | Exemplos |
|---|---|
| Serviços que exigem habilitação ou cobram | `config:*`, `resource-explorer-2:*`, `cloudcontrol:*` (ver D-09), `ce:*` (Cost Explorer), `cur:*` |
| Leitura cobrada por chamada | `cloudwatch:GetMetricData`, `cloudwatch:GetMetricStatistics`, `logs:StartQuery`, `athena:StartQueryExecution` |
| Segredos | `secretsmanager:GetSecretValue`, `ssm:GetParameter*` com `WithDecryption`, `kms:Decrypt`, `kms:GenerateDataKey` |
| Escrita (qualquer) | todo verbo que não seja `List`/`Describe`/`Get` |

A lista é código versionado e testado; um teste falha se o motor tentar qualquer operação fora da lista permitida.

### Catálogos públicos da AWS (A-19)
Muitas operações sem parâmetros devolvem catálogos da própria AWS (modelos do Bedrock, controles do Security Hub, localizações do Route 53, políticas SSL...). Não são recursos da conta e, na primeira execução real, eram 94% dos itens. Por isso:
- itens cujo ARN tem conta `aws`, ou conta vazia com região preenchida (`arn:aws:bedrock:us-east-1::foundation-model/...`), não entram no inventário; a operação aparece em `skipped_operations` com a contagem. ARNs com conta **e** região vazias (S3, Route 53) continuam, porque são do cliente;
- operações de catálogo sem ARN ficam em `REFERENCE_OPERATIONS` (`aws/policy.py`), e um teste confirma que todas existem no botocore;
- operações que misturam recursos da AWS e do cliente recebem filtro em `GENERIC_PARAM_OVERRIDES` (AMIs `Owners=self`, imagens AppStream `PRIVATE`, inference profiles `APPLICATION`...).

### Resiliência e tempo
- `botocore` config: `retries={"mode": "adaptive", "max_attempts": 5}`, `connect_timeout=3`, `read_timeout=30`.
- Paralelismo limitado por serviço dentro da região; regiões sempre em sequência (processamento linear).
- Endpoint inexistente/inacessível ou 503 após os retries na primeira operação de um serviço: as demais operações do serviço naquela região são puladas (antes, cada uma esperava timeout + retries).
- Erros classificados: `AccessDenied` → 🔒; `OptInRequired*`, `UninitializedAccount`, serviço descontinuado ou endpoint inexistente → serviço não disponível (registrado, sem erro); "exige identificador" → operação que precisa de parâmetro.
- `run.log` registra, por contexto, total de chamadas, duração e os 10 serviços mais lentos, além de toda chamada acima de 15 s. Cada chamada guarda `seconds` no `discovery.json`.
- Campos binários das respostas são gravados como `<binário: N bytes>`.

Medição em conta real (us-east-1 + globais, 2026-11-09): 18 min → 4 min 19 s após esses ajustes; 792 itens, dos quais 404 não classificados.

## Modelo de inventário

```json
{
  "arn": "arn:aws:ec2:us-east-1:123456789012:vpc/vpc-0abc",
  "service": "ec2",
  "type": "vpc",
  "terraform_type": "aws_vpc",
  "context": "us-east-1",
  "id": "vpc-0abc",
  "name": "prod-vpc",
  "tags": {"Name": "prod-vpc"},
  "aws_managed": false,
  "status": "convertible",
  "reason": null,
  "depends_on": [],
  "raw": { "...": "resposta da API, sem segredos" }
}
```

## Estrutura do código gerado

```
output/<account-id>-<alias>/<AAAA-MM-DD_HHMMSS>/
├── README.md                  # documentação obrigatória (RF-08)
├── diagrams/                  # diagrama(s) da infraestrutura (RF-09)
├── inventory/
│   ├── discovery.json         # tudo que foi encontrado
│   ├── coverage-report.md     # relatório de cobertura
│   ├── selection.json         # seleção confirmada pelo operador
│   ├── validation-report.md   # resultado de fmt/validate/tflint/plan
│   └── run.log                # log de auditoria
├── global/
│   ├── versions.tf            # required_version + required_providers
│   ├── providers.tf
│   ├── variables.tf
│   ├── global.tfvars
│   ├── imports.tf             # blocos import {} (ver abaixo)
│   ├── iam.tf, route53.tf ... # um arquivo por serviço
│   └── outputs.tf
└── regions/
    └── us-east-1/
        ├── versions.tf
        ├── providers.tf       # provider aws { region = var.region }
        ├── variables.tf
        ├── us-east-1.tfvars   # valores desta região
        ├── imports.tf
        ├── vpc.tf, ec2.tf ... # um arquivo por serviço
        └── outputs.tf
```

### Um tfvars por região e replicação
- Os `.tf` de cada região são **parametrizados**: região, CIDRs, nomes, prefixos, AMIs, tamanhos de instância, etc. viram variáveis.
- `regions/<região>/<região>.tfvars` contém os valores reais daquela região.
- **Replicar o ambiente:** copiar o diretório da região, criar um novo `.tfvars` com os valores do destino, **remover `imports.tf`** (as importações só valem para o ambiente de origem) e usar um **state separado**.
- Nomes que precisam ser únicos globalmente (ex.: buckets S3) recebem variável de prefixo/sufixo para não colidir na replicação.
- Referências entre global e regional (ex.: role IAM usada por uma instância) via `terraform_remote_state` ou variável. Ver pendência D-04.

### `imports.tf`
Usa blocos `import {}` nativos do Terraform, separados dos recursos, para que o operador rode `terraform plan` e confirme que o código representa o ambiente sem precisar mexer no state manualmente. **A ferramenta nunca executa `apply`.**

## Pipeline de conversão

Decisão A-13. Executado por contexto (`global`, depois cada região), sempre com `AWS_PROFILE` do perfil validado e em diretório de trabalho temporário.

```
inventário selecionado
   │
   ├─1─> imports.tf          import { to = aws_vpc.prod_vpc  id = "vpc-0abc" } ...
   ├─2─> versions.tf / providers.tf
   ├─3─> terraform init
   ├─4─> terraform plan -generate-config-out=generated.tf   (somente leitura)
   ├─5─> pós-processamento (Python)
   │       ├─ remove atributos computados/somente leitura e valores default
   │       ├─ troca IDs literais por referências (subnet_id = aws_subnet.x.id)
   │       ├─ extrai valores específicos da região para variables.tf + <região>.tfvars
   │       ├─ valores sensíveis viram variáveis `sensitive` sem valor (D-12)
   │       └─ separa em um arquivo por serviço (vpc.tf, ec2.tf, ...)
   ├─6─> validação (A-14): fmt -check, validate, tflint, plan
   └─7─> README + diagramas
```

- O HCL vem do próprio provider oficial na versão de referência, então os atributos acompanham o provider sem defasagem.
- O pós-processamento trabalha sobre o HCL parseado (não por substituição de texto) e é coberto por testes por tipo de recurso.
- **Autocorreção:** antes do pós-processamento, `terraform validate -json` aponta argumentos que o gerador escreveu errado. Conflitos (`availability_zone` + `availability_zone_id`) mantêm um lado: sai o valor vazio e, entre os restantes, fica o nome mais curto. "Missing required argument" e "Not enough list items" só removem o atributo apontado se o valor for vazio (`ipv6_netmask_length = 0`, `private_dns_specified_domains = []`). Até 5 rodadas.
  - Atributos que não podem estar no código ("Value for unconfigurable attribute", "Invalid or unknown key", como o `id` que o provider 6.7x passou a gerar) são removidos um a um, **nunca agrupados com conflitos**: no mesmo recurso, `id` "venceria" `subnet_id` por ter o nome mais curto.
  - Validação de formato que falha num valor vazio (`"" is not a valid CIDR block`, `... got 0`, `... got ` ) remove o atributo vazio; valores preenchidos nunca são removidos.
  - Blocos que o gerador já escreve aninhados (`egress { ... }` em `aws_default_network_acl`) também perdem os campos vazios no pós-processamento.
- **IDs de importação especiais:** `aws_default_route_table` é importado pelo ID da VPC (com o `rtb-...` o provider devolve "empty result" e nada é gerado). Ver `_IMPORT_ID_FIELDS` em `generate/selection.py`.
- **Listas de objetos viram blocos:** rotas e regras de SG/NACL saem do gerador como `route = [{...}]` com todos os campos, inclusive `ipv6_cidr_block = ""`, que o provider rejeita no plan. Viram blocos `route { ... }` sem os campos vazios. `egress = []` continua como atributo (significa "sem regras").
- **Argumento `region` por recurso** (provider 6.x): removido quando igual à região do contexto, para permitir replicar o diretório.
- **Ciclos:** um ID só vira referência se não fechar um ciclo (SG A ↔ SG B); auto-referências ficam literais.
- Recursos que o `generate-config-out` não consegue gerar corretamente recebem correção específica no conversor do tipo, registrada no catálogo.

## Validação

Decisão A-14. Após o pós-processamento, para cada contexto:

| Etapa | Falha significa |
|---|---|
| `terraform fmt -check` | Erro no gerador (formatação) |
| `terraform validate` | HCL inválido |
| `tflint` (plugin AWS) | Valor inválido ou prática ruim detectável |
| `terraform plan` | Código não representa o ambiente real |

Resultado esperado do plan: `N to import, 0 to add, 0 to change, 0 to destroy`. Divergências são listadas em `inventory/validation-report.md`.

## Diagramas

Decisão A-16. Gerados a partir do inventário (não do HCL), usando as relações já resolvidas no pós-processamento:

- `README.md` → bloco Mermaid por região (VPC → subnets por AZ → recursos).
- `diagrams/<região>-overview.png|svg` e `diagrams/<região>-<vpc>.png|svg` → biblioteca `diagrams` com ícones AWS (requer Graphviz).
  - Visão geral: VPCs da região (CIDR, total de subnets e SGs), gateways e peerings, e um grupo "Sem VPC".
  - Por VPC: zonas com subnets (pública = tabela de rota explícita ou principal com rota para `igw-*`), tabelas de rota, NACLs, security groups, endpoints e flow logs; gateways ligados às subnets públicas, NAT à sua subnet.
  - Associações e regras não viram nó; grupos com mais de 12 itens são resumidos ("+N").
  - O SVG traz os ícones embutidos em base64 (o Graphviz apontaria para o `site-packages` local).
  - Sem Graphviz, os diagramas são pulados com aviso e o README mantém o Mermaid; a geração nunca falha por causa do diagrama.

# 11 - GCP e Azure

> **Status (2026-12-21):** proposta aprovada; as decisões D-13 a D-20 foram confirmadas como A-28 a A-35.
> ⚠️ **Azure e GCP estão em testes**: só a AWS é suportada para uso com clientes.
>
> A Fase M0 (núcleo comum) foi concluída em 2026-12-21. A M1 (Azure, descoberta) está implementada e testada com transporte HTTP falso; falta a validação numa subscription real (seção "Fase M1" no fim deste documento). Nada de GCP está implementado.

## Objetivo

Levar a mesma ferramenta para **Google Cloud** e **Microsoft Azure**: ler um projeto GCP ou uma subscription Azure em modo somente leitura, listar tudo, deixar o operador escolher, gerar Terraform validado com plan sem alterações, README e diagramas.

Todos os princípios valem igual nas três nuvens:
- **somente leitura**, nunca `apply` (A-05);
- **sem custo e sem habilitar nada no ambiente do cliente** (A-08);
- **nunca ler valores de segredos**;
- **um escopo por execução**, regiões escolhidas pelo operador, processamento linear (A-06);
- **um tfvars por região** (A-07);
- **recursos criados pela nuvem também convertidos** (A-10);
- **validação completa** (A-14);
- **imagem oficial** (A-26).

## O que torna isso viável

O coração da conversão já é independente de nuvem. Os blocos `import {}`, o `terraform plan -generate-config-out`, a autocorreção pelo `validate -json`, o pós-processamento de HCL e a validação com plan são recursos do **Terraform**, não da AWS. O Terraform pede ao provider os atributos de cada recurso importável ([HashiCorp](https://developer.hashicorp.com/terraform/language/import/generating-configuration)). O Google documenta exatamente esse fluxo para o provider `google` ([Google Cloud](https://docs.cloud.google.com/docs/terraform/resource-management/import)).

O que muda por nuvem é a **descoberta** (que API lista tudo sem custo) e o **conhecimento de cada tipo** (ID de importação, dependências, recursos padrão, regras de autocorreção, ícones).

### Descoberta sem custo

| | AWS (hoje) | Azure | GCP |
|---|---|---|---|
| Listar tudo | Varredura genérica de todas as APIs do boto3 + catálogo | **Azure Resource Graph**: gratuito, só com limite de taxa (15 consultas a cada 5 s por usuário) ([Microsoft](https://learn.microsoft.com/azure/governance/resource-graph/overview), [limites](https://learn.microsoft.com/azure/governance/resource-graph/concepts/guidance-for-throttled-requests)) | **Cloud Asset Inventory** `searchAllResources`: gratuito ([preços](https://cloud.google.com/asset-inventory/pricing)) |
| Precisa habilitar algo? | Não | Não: o Resource Graph faz parte do ARM | A API precisa estar habilitada **no projeto de onde a chamada sai** ([guia](https://docs.cloud.google.com/asset-inventory/docs/search-resources)), que pode ser o projeto do operador (D-16) |
| Permissão no cliente | Leitura (docs/06) | Papel `Reader` na subscription | `cloudasset.assets.searchAllResources` no projeto (papel `roles/cloudasset.viewer`) + leitura de cada serviço para o `generate-config-out` |
| ID de importação | Varia por tipo (ARN, ID, ID da VPC...) | Quase sempre o **ID do ARM** devolvido pelo Resource Graph | Derivado do nome do asset (`//compute.googleapis.com/projects/p/global/networks/n` → `projects/p/global/networks/n`) |

## Arquitetura proposta: núcleo comum + uma camada por nuvem

Medi as referências a AWS em cada módulo atual (cerca de 5.200 linhas). A divisão fica assim:

| Camada | Módulos de hoje | O que acontece |
|---|---|---|
| **Núcleo (sem nuvem)** | `generate/hcl.py`, `generate/validate.py`, `generate/terraform.py`, `generate/pipeline.py`, `inventory/store.py`, `inventory/coverage.py`, `ui/`, `cli/params.py`, imagem | Sem mudança ou com ajustes pequenos |
| **Núcleo com contrato por nuvem** | `inventory/models.py` (`account_id`, `arn` → `scope_id`, `resource_id`), `generate/selection.py`, `generate/naming.py`, `generate/postprocess.py`, `generate/readme.py`, `generate/diagram.py`, `generate/scaffold.py`, `cli/app.py` | A lógica geral fica; o que é da AWS (dependências da VPC, recursos derivados, IDs de importação, regras de ID para referência, ícones, bloco `provider`) vira regra da nuvem |
| **Por nuvem** | `auth/`, `aws/guard.py`, `aws/policy.py`, `discovery/*`, `catalog/*.yaml` | Reescrito para cada nuvem, com a mesma interface |

Estrutura depois da M0 (o núcleo ficou nos pacotes que já existiam, sem um diretório `core/`; detalhes em [02 - Arquitetura](02-arquitetura.md)):

```
src/infrascribe/
├── cloud.py         # contrato núcleo ↔ nuvem (CloudRules), get_rules
├── generate/        # núcleo: seleção, HCL, pós-processamento, validação, README, diagramas, pipeline
├── inventory/ ui/ cli/
└── clouds/
    ├── aws/         # o código atual: boto3, guard, policy, catálogo, regras do provider aws
    ├── azure/       # Resource Graph + ARM (azure-identity, azure-mgmt-resourcegraph)
    └── gcp/         # Cloud Asset Inventory + APIs de cada serviço (google-auth)
```

Cada nuvem implementa o mesmo contrato:
- conectar e identificar o escopo (conta, subscription ou projeto);
- listar regiões;
- trava de somente leitura;
- descoberta para o inventário comum;
- catálogo (tipo → recurso Terraform, ID de importação, escopo);
- dependências e recursos derivados;
- regras de autocorreção do provider;
- regras de ID → referência;
- ícones e topologia do diagrama;
- versão do provider em `versions.toml`.

### Trava de somente leitura por nuvem

- **AWS (hoje):** hook no boto3 que bloqueia qualquer operação fora da lista de leitura antes de assinar.
- **Azure:** política no pipeline HTTP do SDK. Libera só `GET` e o `POST` de consulta do Resource Graph. Bloqueia `PUT`, `PATCH` e `DELETE`, e também os `POST` de ação, como `listKeys`, que devolve segredos.
- **GCP:** filtro no transporte do `google-auth`. Libera só `GET` e as consultas do Asset Inventory. Bloqueia qualquer `:access` do Secret Manager.

### Diferenças de modelo que afetam A-06 e A-07

| Conceito | AWS | Azure | GCP |
|---|---|---|---|
| Escopo da execução | Conta | Subscription (+ tenant) | Projeto |
| Rede | VPC **regional** | VNet **regional**, dentro de um resource group | VPC network **global**; subnets regionais |
| Firewall | Security group (VPC) | NSG (regional) | Firewall rules (**globais**, por rede) |
| Rotas | Route table | Route table | Routes (**globais**, por rede) |
| Saída para a internet | IGW + NAT gateway | Implícita + NAT Gateway | Implícita + Cloud NAT (no Cloud Router) |
| Recurso "padrão" da nuvem | VPC/subnets/SG/NACL default | — (resource groups gerenciados, como `NetworkWatcherRG`) | Rede `default` e suas regras de firewall |
| Container obrigatório | — | **Resource group** (todo recurso tem um) | Projeto |

Em GCP, rede, rotas e firewall vão para o contexto `global` e as subnets ficam por região. Em Azure, falta decidir onde fica o resource group quando ele e seus recursos estão em regiões diferentes (D-18).

## Fases propostas

| Fase | Entrega | Critério de pronto |
|---|---|---|
| **M0 - Núcleo comum** ✅ | Separar núcleo e `clouds/aws` sem mudar comportamento; `--cloud aws` como padrão | Suíte inteira verde e o mesmo plan sem alterações na conta real (39 importações). Concluída em 2026-12-21 |
| **M1 - Azure, descoberta** 🚧 | Login, escolha de subscription e regiões, trava de leitura, Resource Graph, relatório de cobertura | `iscribe discover --cloud azure` lista a subscription inteira só com chamadas de leitura |
| **M2 - Azure, Tier 1 (rede)** | Resource groups, VNets, subnets, NSGs e regras, route tables, public IPs, NAT gateway, peerings, private endpoints, diagramas | Plan sem alterações numa subscription real |
| **M3 - GCP, descoberta** | ADC, projeto e regiões, trava de leitura, Asset Inventory | `iscribe discover --cloud gcp` lista o projeto inteiro |
| **M4 - GCP, Tier 1 (rede)** | Redes, subnets, firewall, rotas, Cloud Router/NAT, endereços, peering, rede `default` | Plan sem alterações num projeto real |
| Depois | Tiers 2+ de cada nuvem, guiados pelo relatório de cobertura de clientes reais | Como na AWS |

Proponho começar pelo Azure: o Resource Graph lista tudo sem habilitar nada e o ID de importação é quase sempre o próprio ID do ARM. No GCP há a questão do projeto de cota (D-16) e da rede global.

## Decisões

Confirmadas em 2026-12-21 (registro em [05 - Decisões](05-decisoes-e-pendencias.md)).

| ID | Tema | Pergunta | Decisão |
|---|---|---|---|
| A-28 (era D-13) | Produto | Um pacote com `--cloud aws\|azure\|gcp`, ou uma ferramenta por nuvem? O repositório continua `aws-terraformizando`? | Um pacote só, com núcleo comum. Nome: **Infrascribe** (pacote `infrascribe`, comando `iscribe`, repositório `Krypton-Cloud/infrascribe`); o GitHub redireciona o nome antigo |
| A-29 (era D-14) | Autenticação GCP | Só o ADC do usuário (`gcloud auth application-default login`) ou também impersonação de service account? | Só ADC do usuário, no espírito de "sem assume role". Impersonação fica fora, como o assume role na AWS |
| A-30 (era D-15) | Autenticação Azure | `az login` ou login por device code embutido? Um tenant e uma subscription por execução? | `az login` (credencial do Azure CLI), com device code como alternativa. Tenant e subscription explícitos, com `--expected-subscription-id`, como `--expected-account-id` |
| A-31 (era D-16) | Descoberta GCP | Asset Inventory exige a API habilitada no projeto de onde sai a chamada. Usar o projeto do operador como projeto de cota (nada habilitado no cliente) ou pedir ao cliente? | Projeto de cota do operador (`--quota-project`). Se não houver, varrer só as APIs já habilitadas no projeto do cliente (lista do Service Usage, que é leitura) |
| A-32 (era D-17) | Descoberta Azure | Resource Graph para listar tudo + `GET` do ARM por recurso quando precisar de detalhes? | Sim. Atende A-08 sem exceção |
| A-33 (era D-18) | Contextos | GCP: rede, rotas e firewall no contexto `global`? Azure: o resource group vai para o contexto da sua região ou para um contexto próprio? | GCP: sim. Azure: resource groups no contexto `global`, referenciados pelas regiões como variáveis (mesma solução de D-04) |
| A-34 (era D-19) | Imagem | Uma imagem com as três CLIs (az e gcloud somam centenas de MB) ou uma por nuvem? | Uma imagem por nuvem a partir da mesma base: `:aws`, `:azure`, `:gcp`, e `latest` = AWS |
| A-35 (era D-20) | Ordem | Azure ou GCP primeiro? | Azure (M1–M2), depois GCP (M3–M4) |

## Riscos

- **`-generate-config-out` é experimental** no Terraform ([HashiCorp](https://developer.hashicorp.com/terraform/language/import/generating-configuration)). Os providers `azurerm` e `google` vão ter armadilhas próprias, como as do `aws` 6.7x, e cada tipo novo precisa de plan real (A-14). A imagem travando o provider (A-27) é o que torna isso administrável.
- **Mapeamento de tipos:** não existe tabela oficial completa de tipo do ARM → `azurerm_*` nem de tipo de asset → `google_*`. Cada catálogo é construído e testado tipo a tipo, como o da AWS.
- **Contas de teste:** cada fase precisa de uma subscription Azure e de um projeto GCP reais, com recursos do tier, para validar o plan.

## Fase M0 — plano detalhado

**Objetivo:** separar o núcleo comum e a camada da AWS sem nenhuma mudança de comportamento. Ao final, adicionar Azure (M1) é criar `clouds/azure/` implementando o contrato, sem tocar no núcleo.

**Critério de pronto:**
- suíte inteira verde;
- `docs/10-cobertura.md` regenerado sem diferença;
- na conta real de referência, pela imagem: `39 to import, 0 to add, 0 to change, 0 to destroy`;
- os `.tf` e `.tfvars` gerados **idênticos byte a byte** aos de antes da M0 (só os metadados do README podem mudar).

### Contrato de cada nuvem (`cloud.py`)

| Parte | O que a nuvem fornece | Hoje, na AWS |
|---|---|---|
| Identidade | `name`, provider Terraform (source, versão, bloco `provider`, plugin do tflint), região dos recursos globais | `scaffold.py`, `versions.py` |
| Conexão | conectar, validar o escopo esperado, listar regiões | `auth/connection.py`, `auth/profiles.py` |
| Descoberta | trava de leitura + varredura → `DiscoveryResult` comum | `aws/guard.py`, `aws/policy.py`, `discovery/*` |
| Catálogo | por tipo: recurso Terraform, tier, escopo, observação (o formato interno de cada nuvem fica com ela) | `catalog/*.yaml`, `discovery/catalog.py` |
| Seleção | rede a que o item pertence, ID de importação, recursos derivados, ordem, dica de nome | `_vpc_of`, `import_id_for`, `_derived`, `_ORDER`, `name_hint` |
| Pós-processamento | arquivo por serviço, atributos computados, atributos que viram blocos, tipos com CIDR em variável | constantes de `postprocess.py` |
| Autocorreção | regras específicas do provider, além das genéricas do Terraform | hoje todas são genéricas; ficam no núcleo |
| Diagramas e README | ícones, tipos de rede/subnet/firewall, arestas, regra de subnet pública | constantes e funções de `diagram.py` e `readme.py` |

### Passos (um commit cada, suíte verde em todos)

1. **Modelos neutros, compatíveis com o que já existe.** `DiscoveryMeta` e `Selection` ganham `cloud` (padrão `aws`). `account_id`/`account_alias` viram `scope_id`/`scope_alias`, ainda aceitando os nomes antigos. Teste lendo um `discovery.json` e um `selection.json` de antes da mudança.
2. **Mover a AWS para `clouds/aws/`.** Vão para lá `auth/`, `aws/`, `discovery/` e `catalog/`, com os imports atualizados e sem mudança de lógica.
3. **Extrair as regras da AWS do `generate/`** para `clouds/aws/rules.py`. O núcleo (`selection`, `naming`, `postprocess`, `diagram`, `readme`, `scaffold`) recebe a nuvem por parâmetro.
4. **Versões por provider:** `versions.toml` com `[provider.aws]`, pronto para `azurerm` e `google`. O Dockerfile ganha o alvo `runtime-aws` (A-34), e o `runtime` continua apontando para ele.
5. **CLI com `--cloud`** (padrão `aws`, `TFZ_CLOUD`). Opções da AWS (`--profile`, `--expected-account-id`) só são exigidas quando a nuvem é `aws`. `tfz catalog --cloud`.
6. **Nome do produto (A-28): Infrascribe.** Pacote `infrascribe`, comando `iscribe` (com `tfz` mantido como alias por uma versão, avisando que vai sair), variáveis `ISCRIBE_*` aceitando as `TFZ_*` antigas, imagem `ghcr.io/krypton-cloud/infrascribe` com tags `X.Y.Z-aws` e `aws`, READMEs e docs com a frase "Infrascribe — o as-built da sua nuvem, em código". Como nenhuma imagem foi publicada ainda, o nome muda sem quebrar ninguém. A renomeação do repositório no GitHub é feita pelo dono da organização, com aviso a quem já clonou.
7. **Validação final** pelo critério de pronto acima, com a comparação byte a byte contra uma geração de referência feita antes do passo 1.

### Resultado (2026-12-21)

Os sete passos viraram um commit cada, com a suíte verde em todos. Na conta real de referência, gerando pela imagem a partir da mesma descoberta:

- `39 to import, 0 to add, 0 to change, 0 to destroy`, com fmt, validate e tflint ✅;
- `.tf`, `.tfvars`, `.tflint.hcl` e `.terraform.lock.hcl` **idênticos byte a byte** à geração de referência; o README muda só no nome do produto e na data;
- `docs/10-cobertura.md` igual, exceto o comando citado no cabeçalho (`iscribe catalog`).

A comparação revelou um defeito anterior à M0: duas gerações seguidas da mesma descoberta podiam diferir, porque o `generate-config-out` muda a ordem dos recursos a cada execução e o pós-processamento seguia essa ordem (num ciclo de referências entre dois security groups, o lado que ficava literal mudava, e também a ordem das variáveis). Corrigido num commit à parte: o pós-processamento segue a ordem da seleção, e a referência da comparação foi gerada pelo código de antes da M0 com só essa correção aplicada.

## Fase M1 — Azure, descoberta

Implementada em `src/infrascribe/clouds/azure/`:

| Arquivo | O que faz |
|---|---|
| `auth.py` | Login pelo Azure CLI **da imagem** `runtime-azure` (`AzureCliCredential`) ou device code; nada de Azure no host; identidade lida do token; lista e valida a subscription (`--expected-subscription-id`), que precisa estar `Enabled`; regiões físicas da subscription |
| `guard.py` | Trava de somente leitura: primeira política do pipeline do azure-core, antes do token. Só passam `GET`/`HEAD` para `https://management.azure.com` e o `POST` de consulta do Resource Graph; `PUT`, `PATCH`, `DELETE`, ações `POST` (`listKeys`, `appsettings/list`...) e outros hosts levantam `ReadOnlyViolation` sem sair da máquina |
| `http.py` | Cliente mínimo do ARM sobre o azure-core (retry, paginação por `nextLink` e `$skipToken`, erros com código do ARM). Só depende de `azure-identity` |
| `catalog.yaml` / `catalog.py` | 95 tipos do ARM → recurso `azurerm`, tier (mesmos da AWS), escopo e se é criado pelo Azure |
| `discovery.py` | Duas consultas ao Resource Graph (`resources` e os resource groups de `resourcecontainers`) cobrem a subscription inteira, sem habilitar nada. Contexto = região do recurso; resource groups e recursos globais em `global` (A-33); regiões não escolhidas ficam como fora do escopo |
| `sanitize.py` | Troca valores sensíveis de `properties` por `***REDACTED***` antes de gravar |

Itens criados pelo Azure (Network Watcher, `NetworkWatcherRG`, `DefaultResourceGroup-*`, `MC_*` do AKS, banco `master` do SQL, recursos com `managedBy`) aparecem como gerenciados, como a VPC default na AWS. Tipos fora do catálogo aparecem como não classificados, com o tipo do ARM no motivo, para guiar a expansão do catálogo.

Na M1 nenhum tier do Azure converte: o relatório mostra o que existe e qual recurso `azurerm` vai cobrir cada tipo. `iscribe run --cloud azure` e `generate` sobre uma descoberta do Azure terminam com código `2` dizendo que a geração chega na M2.

Tudo roda na imagem `runtime-azure` (A-34): Azure CLI 2.94.1 travado, SDK do Azure só nessa imagem (extra `azure`), login com `scripts/iscribe-docker az login --use-device-code` gravado em `~/.infrascribe/azure` no host. A máquina de quem executa precisa só de Docker.

**Falta:** rodar `iscribe discover --cloud azure` numa subscription real (papel Reader) e conferir o critério de pronto; os testes cobrem o fluxo de ponta a ponta com transporte falso e verificam que só saem `GET` e o `POST` do Resource Graph.

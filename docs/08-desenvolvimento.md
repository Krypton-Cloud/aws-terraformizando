# 08 - Desenvolvimento

## Ambiente

O ambiente recomendado é o **devcontainer** (VS Code / Codespaces), que usa a imagem oficial com as mesmas versões de Terraform, tflint, Graphviz e AWS CLI da execução real. Ver [09 - Imagem oficial](09-container.md#desenvolvimento).

Sem container, com o `uv` local:

```bash
uv sync --all-extras    # cria .venv e instala dependências (pytest, ruff e o SDK do Azure dos testes)
uv run iscribe --help
uv run pytest           # suíte completa, sem rede e sem credenciais reais
uv run ruff check src tests
uv run ruff format src tests
```

Os testes isolam `~/.aws` (variáveis `AWS_CONFIG_FILE` / `AWS_SHARED_CREDENTIALS_FILE` apontam para arquivos temporários) e usam clientes falsos baseados nos modelos reais do botocore (`tests/fakes.py`). Nenhum teste chama a AWS.

## O que os testes garantem

| Arquivo | Garantia |
|---|---|
| `test_policy.py` | Escrita, segredos, serviços cobrados/que exigem habilitação são negados; leituras relevantes passam |
| `test_guard.py` | O guarda bloqueia escrita e leitura de segredo **antes** do envio; nenhuma operação de escrita de nenhum serviço do catálogo passa pela política |
| `test_catalog.py` | Toda operação do catálogo existe no botocore, é de leitura e tem os parâmetros obrigatórios preenchidos; todos os tiers têm entradas |
| `test_engine.py` | Ordem global → regiões; S3 atribuído à região do bucket; recursos da AWS mantidos e mapeados para `aws_default_*`; sem duplicar globais; listagens dependentes; Tagging API só adiciona ARNs desconhecidos; sem permissão registrado |
| `test_profiles.py` | Classificação de perfis, recusa de assume role, nenhuma credencial exposta |
| `test_sanitize.py` | Valores de variáveis de ambiente e chaves sensíveis removidos antes de gravar |
| `test_generate.py` | Nomes, seleção com dependências e associações, leitura do HCL (heredocs, strings escapadas), referências sem ciclo, variáveis, sensíveis, listas de objetos → blocos, autocorreção, trava do Terraform, resumo do plan |
| `test_pipeline.py` | Pipeline completo e `iscribe generate` com um Terraform falso (`tests/fixtures/fake_terraform.py`): estrutura de saída, README, validação, perfil e conta da descoberta |
| `test_cli.py` | Modo não interativo aborta com código 2 **sem chamar a AWS** quando falta parâmetro; variáveis de ambiente valem como flags |

## Adicionar um tipo de recurso ao catálogo

1. Abra (ou crie) `src/infrascribe/clouds/aws/catalog/<serviço>.yaml`, onde `<serviço>` é o nome do cliente boto3.
2. Adicione a entrada:

```yaml
  - type: vpc                        # nome curto, único no serviço
    operation: DescribeVpcs          # operação de leitura (nome da API)
    params: {}                       # parâmetros fixos (opcional)
    items: Vpcs[]                    # JMESPath que extrai a lista de itens da resposta
    id: VpcId                        # JMESPath do identificador (ID de importação, quando possível)
    name: GroupName                  # opcional; padrão: tag Name, depois o fim do ID
    arn: SubnetArn                   # JMESPath do ARN, ou:
    arn_template: "arn:{partition}:ec2:{region}:{account}:vpc/{id}"   # {id_last} = trecho final do ID
    tags: TagSet                     # opcional; padrão: Tags/TagList/TagSet/tags
    terraform_type: aws_vpc
    aws_managed_when: IsDefault      # JMESPath: verdadeiro quando criado pela AWS
    aws_managed_terraform_type: aws_default_vpc   # sem isso, o recurso da AWS vira "somente referência"
    region_from: BucketRegion        # opcional: define a região pelo campo do item
    scope: global                    # opcional: consulta uma vez, em us-east-1
    parent:                          # opcional: listagem dependente
      type: load_balancer
      params: {LoadBalancerArn: _parent.LoadBalancerArn}
    tier: 1
```

3. Rode `uv run pytest tests/test_catalog.py`: o teste confirma que a operação existe, é permitida e recebe os parâmetros obrigatórios.

Em listagens dependentes, o item tem a chave `_parent` com o item pai. Itens que são texto simples (URLs de fila, ARNs de cluster) viram `{"_value": "..."}`.

## Marcar um tier como implementado

Quando os conversores de um tier existirem (Fase 2+), inclua o número em `IMPLEMENTED_TIERS` em `src/infrascribe/inventory/coverage.py`. Os recursos desse tier passam de ❌ para ✅ no relatório.

## Problemas conhecidos do ambiente

### `ModuleNotFoundError: No module named 'infrascribe'` no macOS

No devcontainer isso não acontece: o venv fica fora do repositório.

O Python 3.12+ ignora arquivos `.pth` marcados como ocultos, e pastas sincronizadas pelo iCloud (como `Documentos`) podem marcar os arquivos do `.venv` assim. O `pytest` continua passando (usa `pythonpath`), mas o comando `iscribe` falha. Correção:

```bash
chflags nohidden .venv/lib/python3.*/site-packages/*.pth
```

Se a pasta do projeto mudar de lugar, recrie o ambiente (`uv venv --clear && uv sync --all-groups --all-extras`): os executáveis do `.venv` guardam o caminho antigo.

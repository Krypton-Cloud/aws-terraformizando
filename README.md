# Infrascribe

**Infrascribe — o as-built da sua nuvem, em código.**

[![CI](https://github.com/Krypton-Cloud/aws-terraformizando/actions/workflows/ci.yml/badge.svg)](https://github.com/Krypton-Cloud/aws-terraformizando/actions/workflows/ci.yml)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)

**Português** · [English](README.en.md)

> O projeto se chamava **aws-terraformizando**. O comando antigo `tfz` e as variáveis `TFZ_*` continuam funcionando nesta versão, com aviso; use `iscribe` e `ISCRIBE_*`.

O Infrascribe **lê** uma conta AWS que já existe e escreve o **código Terraform** equivalente, com um README e diagramas da infraestrutura. Ele só lê: nunca cria, altera ou apaga nada na conta, e nunca roda `terraform apply`.

> **Status:** o **Tier 1 (rede)** já gera Terraform validado (plan sem alterações): VPCs, subnets, rotas, gateways,
> security groups, NACLs e afins. Os demais serviços são listados no relatório de cobertura, com o motivo.
>
> ⚠️ **Azure e GCP estão em testes.** Só a **AWS** é suportada para uso com clientes. O Azure já faz a descoberta,
> ainda sem validação numa subscription real e sem geração de código; o GCP ainda não tem nada implementado
> ([11 - Multicloud](docs/11-multicloud.md)).

## Passo a passo: primeira execução na AWS

Tudo roda dentro de um container: você **não** instala Python, Terraform nem AWS CLI. Só precisa do Docker.
A primeira vez leva uns 30 minutos; das próximas, são 3 comandos ([Da próxima vez](#da-próxima-vez)).

### Antes de começar

- [ ] Um computador com **macOS** ou **Linux**. No **Windows**, use o [WSL 2](https://learn.microsoft.com/pt-br/windows/wsl/install) e rode todos os comandos dentro do terminal do Ubuntu.
- [ ] **Git** instalado (`git --version` deve mostrar uma versão).
- [ ] Uns **5 GB livres** em disco (a imagem tem cerca de 1,6 GB).
- [ ] **Acesso à conta AWS** do cliente pelo **IAM Identity Center (SSO)**, com permissão só de leitura. Peça ao responsável pela conta:
  - a **URL de início do SSO** (algo como `https://empresa.awsapps.com/start`) e a **região do SSO** (ex.: `us-east-1`);
  - um **permission set** de leitura, como o descrito em [06 - Permissões IAM](docs/06-permissoes-iam.md).

### 1. Instale e abra o Docker

Instale o [Docker Desktop](https://www.docker.com/products/docker-desktop/) (no Linux, o Docker Engine) e **abra o aplicativo**: ele precisa estar rodando sempre que você usar o Infrascribe. Para conferir, abra um terminal e rode:

```bash
docker version
```

Se aparecer `Cannot connect to the Docker daemon`, o Docker não está aberto.

### 2. Baixe o projeto

```bash
git clone https://github.com/Krypton-Cloud/aws-terraformizando.git
```

```bash
cd aws-terraformizando
```

**Todos os comandos a seguir são rodados dentro desta pasta.**

### 3. Construa a imagem

A imagem é o "computador dentro do computador" que tem tudo instalado, em versões travadas. Construa uma vez (leva de 5 a 15 minutos):

```bash
scripts/iscribe-build
```

No fim deve aparecer `Pronto: ghcr.io/krypton-cloud/infrascribe:aws`. Depois de atualizar o projeto (`git pull`), rode de novo: as próximas vezes levam segundos.

### 4. Confira o ambiente

```bash
scripts/iscribe-docker doctor
```

Mostra uma tabela. Python, Terraform, tflint, Graphviz e AWS CLI devem estar ✅. Na primeira vez, a linha do `~/.aws/config` pode reclamar que o arquivo não existe: é normal, o próximo passo o cria.

### 5. Crie o perfil de acesso à conta (só na primeira vez por conta)

Um **perfil** guarda como chegar a uma conta. Escolha um nome curto, sem espaços, para o cliente (aqui, `cliente`):

```bash
scripts/iscribe-docker aws configure sso --profile cliente --use-device-code
```

Responda às perguntas:

| Pergunta | O que responder |
|---|---|
| `SSO session name` | Um nome para a sessão, ex.: `cliente` |
| `SSO start URL` | A URL de início do SSO (ex.: `https://empresa.awsapps.com/start`) |
| `SSO region` | A região do SSO (ex.: `us-east-1`) |
| `SSO registration scopes` | Só aperte Enter |

Aparecem um **link** e um **código**. Abra o link no seu navegador, confira que o código é o mesmo, faça login e autorize. Volte ao terminal e continue:

| Pergunta | O que responder |
|---|---|
| Conta (lista) | Escolha a conta do cliente com as setas e Enter |
| Papel / role (lista) | Escolha o permission set **de leitura** |
| `Default client Region` | A região principal do cliente (ex.: `sa-east-1`) |
| `CLI default output format` | `json` |

O perfil fica salvo em `~/.aws/config` no seu computador e vale para as próximas vezes.

### 6. Faça login

O login do SSO expira (normalmente em algumas horas). Faça antes de cada uso:

```bash
scripts/iscribe-docker aws sso login --profile cliente --use-device-code
```

Como no passo 5: abra o link, confira o código e autorize.

### 7. Teste a conexão

```bash
scripts/iscribe-docker connect --profile cliente
```

Deve mostrar o **número da conta**, o **alias** e o **usuário/papel** usados, e as regiões habilitadas. **Confira que é a conta certa** antes de seguir.

### 8. Rode o Infrascribe

```bash
scripts/iscribe-docker run --profile cliente
```

O programa faz perguntas e mostra o progresso. Use as setas, a barra de espaço (para marcar) e Enter:

1. **`Esta é a conta correta?`** Confira o número e o alias mostrados; aperte Enter (sim) só se forem os do cliente.
2. **`Nome do cliente`** e **`Nome do operador`** (o seu nome): aparecem no README gerado.
3. **`Quais regiões processar?`** Escolha `Escolher regiões`, marque com a barra de espaço as regiões onde o cliente tem recursos e aperte Enter. (`Todas as regiões habilitadas` também funciona, mas demora mais.)
4. **Descoberta:** ele lista tudo que existe na conta (alguns minutos por região) e mostra o **relatório de cobertura**.
5. **`Tipos a converter`:** já vem tudo marcado. Para a primeira vez, só aperte Enter. As dependências entram sozinhas.
6. **`Gerar o código para estes recursos?`** Confira a tabela com tudo que será gerado e aperte Enter (sim).
7. **Geração e validação:** ele escreve o Terraform e roda `fmt`, `validate`, `tflint` e `plan`. O `plan` também é só leitura.

Pode cancelar a qualquer momento com `Ctrl+C`: nada é alterado na conta.

### 9. Veja o resultado

Tudo fica em `output/` dentro da pasta do projeto, numa pasta por conta e por execução:

```
output/<conta>-<alias>/<data_hora>/
├── README.md        ← comece por aqui: o que foi importado, diagrama e como usar o código
├── diagrams/        ← diagramas da infraestrutura (PNG e SVG)
├── inventory/
│   ├── coverage-report.md    ← tudo que existe na conta e o que foi (ou não) convertido, com motivo
│   └── validation-report.md  ← resultado do fmt/validate/tflint/plan
├── global/          ← Terraform dos recursos globais
└── regions/<região>/ ← Terraform de cada região
```

A geração deu certo quando o `validation-report.md` mostra, em cada região, o plan com **`N to import, 0 to add, 0 to change, 0 to destroy`**: o código descreve exatamente o que já existe.

### Da próxima vez

Com a imagem e o perfil prontos, só precisa disto (com o Docker aberto, dentro da pasta do projeto):

```bash
scripts/iscribe-docker aws sso login --profile cliente --use-device-code
```

```bash
scripts/iscribe-docker run --profile cliente
```

Se você atualizou o projeto com `git pull`, rode `scripts/iscribe-build` antes.

### Problemas comuns

| Mensagem ou sintoma | O que fazer |
|---|---|
| `Cannot connect to the Docker daemon` ou `o Docker não está rodando` | Abra o Docker Desktop e espere ele terminar de iniciar |
| `a imagem ... não existe nesta máquina` | Rode o passo 3 (`scripts/iscribe-build`) |
| `permission denied: scripts/iscribe-docker` | Rode `chmod +x scripts/*` uma vez, ou use `sh scripts/iscribe-docker ...` |
| `Token has expired`, `sessão SSO expirada` ou pedido de `aws sso login` | Repita o passo 6 |
| Perfil não aparece ou `perfil não encontrado` | Confira o nome usado no passo 5; `scripts/iscribe-docker doctor` lista o que achou no `~/.aws/config` |
| Muitos itens 🔒 **Sem permissão** no relatório | O permission set não tem leitura suficiente; peça o descrito em [06 - Permissões IAM](docs/06-permissoes-iam.md) |
| Conta errada no passo 7 | Pare (`Ctrl+C`). Refaça o passo 5 escolhendo a conta certa, ou crie outro perfil com outro nome |
| Recusa de perfil com `role_arn` | Perfis com assume role entre contas não são aceitos de propósito; use um perfil SSO direto na conta |

Ainda travado? Abra uma issue com a mensagem de erro (sem números de conta nem dados do cliente).

## Uso avançado

- **Sem perguntas (automação):** todos os parâmetros mínimos viram flags. Use `--expected-account-id` para a execução abortar se a conta for outra. Veja [03 - CLI](docs/03-cli.md).

  ```bash
  scripts/iscribe-docker discover --non-interactive \
    --profile cliente --expected-account-id 123456789012 \
    --regions us-east-1,sa-east-1 \
    --client-name "Empresa X Ltda" --operator-name "Seu Nome"
  ```

- **Por partes:** `discover` (só inventário e relatório), depois `generate` sobre a pasta da descoberta e `validate` para revalidar. Veja [03 - CLI](docs/03-cli.md).
- **Azure (em testes):** `scripts/iscribe-build azure`, depois `scripts/iscribe-docker az login --use-device-code` e `scripts/iscribe-docker discover --cloud azure`. Veja [09 - Imagem oficial](docs/09-container.md#login-no-azure-em-testes).
- **Sem container** (para desenvolver no projeto, não para clientes: o resultado depende das versões instaladas): [08 - Desenvolvimento](docs/08-desenvolvimento.md).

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

# 06 - Permissões IAM

A identidade usada pelo operador (usuário do perfil ou **permission set** do IAM Identity Center/SSO) precisa apenas de **leitura de metadados**.

## Recomendação

1. Política gerenciada pela AWS **`ReadOnlyAccess`** (cobre os `List*`/`Describe*`/`Get*` dos serviços).
2. **Mais** uma política de negação explícita para leitura de **dados e segredos**, que a `ReadOnlyAccess` permite e a ferramenta nunca usa:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "InfrascribeDenyDataAndSecrets",
      "Effect": "Deny",
      "Action": [
        "s3:GetObject",
        "s3:GetObjectVersion",
        "secretsmanager:GetSecretValue",
        "ssm:GetParameter",
        "ssm:GetParameters",
        "ssm:GetParametersByPath",
        "kms:Decrypt",
        "kms:GenerateDataKey*",
        "dynamodb:GetItem",
        "dynamodb:BatchGetItem",
        "dynamodb:Query",
        "dynamodb:Scan",
        "sqs:ReceiveMessage",
        "kinesis:GetRecords",
        "logs:GetLogEvents",
        "logs:FilterLogEvents",
        "athena:StartQueryExecution",
        "ce:*",
        "cloudwatch:GetMetricData",
        "cloudwatch:GetMetricStatistics"
      ],
      "Resource": "*"
    }
  ]
}
```

> `ssm:GetParameter*` está negado porque não há como permitir só a leitura sem descriptografia. Os metadados dos parâmetros vêm de `ssm:DescribeParameters`, que continua permitido.

## Como a ferramenta usa as permissões

- Faz somente chamadas de leitura; a lista permitida é código versionado e testado ([02 - Arquitetura](02-arquitetura.md#chamadas-bloqueadas)).
- Falta de permissão não interrompe a execução: o item aparece como 🔒 **Sem permissão** no relatório, para o operador saber o que pode ter ficado de fora.
- `iscribe connect` faz um teste de amostra e avisa antes da descoberta se as permissões parecem insuficientes.

## Azure

Papel **Reader** na subscription (atribuído à pessoa, grupo ou service principal que faz o login). Ele cobre o Resource Graph e os `GET` do ARM, e não permite ler chaves nem segredos: `listKeys`, `listSecrets` e afins são `POST`, fora do papel e bloqueados pela trava da ferramenta, que só deixa sair `GET`/`HEAD` para `management.azure.com` e o `POST` de consulta do Resource Graph. Nada de Azure Policy, Defender ou qualquer serviço que precise ser habilitado.

Alguns tipos devolvem valores sensíveis dentro de `properties` (como a connection string do Application Insights); esses valores são trocados por `***REDACTED***` antes de qualquer gravação em disco.

## Fora de escopo

- `sts:AssumeRole` entre contas (A-04).
- Qualquer permissão de escrita.

# Segurança / Security

## Reportar uma vulnerabilidade / Reporting a vulnerability

**Não abra issue pública.** Use o [reporte privado do GitHub](https://github.com/Krypton-Cloud/aws-terraformizando/security/advisories/new) ou escreva para contato@krypton-cloud.com.

**Do not open a public issue.** Use [GitHub private vulnerability reporting](https://github.com/Krypton-Cloud/aws-terraformizando/security/advisories/new) or email contato@krypton-cloud.com.

Respondemos em até 5 dias úteis. / We reply within 5 business days.

## O que é considerado vulnerabilidade / What counts

- Qualquer caminho em que a ferramenta faça uma chamada de **escrita** na AWS, ou uma leitura de **segredo** (`GetSecretValue`, `GetParameter` com descriptografia, `kms:Decrypt`...).
- Segredos ou credenciais gravados em `discovery.json`, `run.log`, código gerado ou saída do terminal.
- Any path where the tool makes an AWS **write** call or reads a **secret**.
- Secrets or credentials written to `discovery.json`, `run.log`, generated code or terminal output.

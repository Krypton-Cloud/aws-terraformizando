# Contribuindo / Contributing

[Português](#português) · [English](#english)

## Português

Obrigado pelo interesse! O projeto é mantido pela [Krypton Cloud](https://krypton-cloud.com).

- **Issues são bem-vindas:** bugs, tipos de recurso que faltam no catálogo, conversores que geram `plan` com diferenças, ideias. Use os modelos.
- **Pull requests** vêm de um fork. A branch `main` é protegida: toda mudança entra por PR, com a CI verde, e só mantenedores mesclam. Para mudanças grandes, abra uma issue antes para alinharmos.
- **Nunca publique dados reais** de uma conta AWS (IDs de conta, ARNs, nomes, `discovery.json`) em issues, PRs ou testes. Os testes usam clientes falsos (`tests/fakes.py`).

### Ambiente

```bash
uv sync
uv run pytest
uv run ruff check src tests
uv run ruff format src tests
```

Leia [docs/08-desenvolvimento.md](docs/08-desenvolvimento.md) para adicionar tipos ao catálogo e [docs/02-arquitetura.md](docs/02-arquitetura.md) para entender o motor e o pipeline de conversão.

### Regras que não mudam

1. A ferramenta é **somente leitura**: nada de `terraform apply` nem chamadas de escrita na AWS. O guarda em `aws/guard.py` e os testes de `test_guard.py` garantem isso.
2. Nada fica de fora sem aviso: todo recurso aparece no relatório de cobertura.
3. Toda mudança de comportamento atualiza a documentação em `docs/`.

Ao contribuir, você concorda que sua contribuição é licenciada sob a [Apache 2.0](LICENSE).

## English

Thanks for your interest! The project is maintained by [Krypton Cloud](https://krypton-cloud.com).

- **Issues are welcome:** bugs, resource types missing from the catalog, converters whose `plan` shows changes, ideas. Please use the templates.
- **Pull requests** come from a fork. `main` is protected: every change goes through a PR with green CI, and only maintainers merge. For larger changes, open an issue first so we can align.
- **Never publish real AWS account data** (account IDs, ARNs, names, `discovery.json`) in issues, PRs or tests. Tests use fake clients (`tests/fakes.py`).

Setup: `uv sync`, then `uv run pytest` and `uv run ruff check src tests`. The docs in `docs/` are in Portuguese and are the project's source of truth.

The tool is **read-only** by design: no `terraform apply` and no AWS write calls, ever.

By contributing, you agree that your contribution is licensed under [Apache 2.0](LICENSE).

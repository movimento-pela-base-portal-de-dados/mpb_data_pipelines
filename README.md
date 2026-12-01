# mpb-data-pipelines

Pipelines de aquisição, tratamento, validação e publicação de dados do Portal de Dados Movimento pela Base.

## Escopo
Fluxo esperado: fonte -> extração -> `S3/raw` -> validação/transformação -> `S3/processed` -> `S3/published` -> API CKAN.

A aplicação CKAN possui ciclo de vida independente. Este repositório não deve conter infraestrutura AWS nem código da aplicação CKAN.

## Estrutura
- `tests`: testes automatizados.
- `docs`: contratos e decisões técnicas.

## Repositórios relacionados
- `mpb-infra`: infraestrutura AWS/Terraform.
- `mpb-ckan`: aplicação e API CKAN.

## Início rápido

Requer Python 3.11+ e [uv](https://docs.astral.sh/uv/).

```bash
uv sync                      # cria .venv com dependências de desenvolvimento
uv run pre-commit install    # instala os hooks de commit e push
```

Os hooks executam o Ruff (lint e formatação):
- `git commit`: corrige os arquivos em stage. Se algo mudar, o commit é bloqueado; revise, faça `git add` e repita.
- `git push`: verifica o repositório inteiro.

Para executar manualmente: `uv run pre-commit run --all-files`.

## Preparação de engenharia

O desenvolvimento segue branches curtas com Pull Requests para `main`. Consulte
`CONTRIBUTING.md` e `.github/BRANCH_PROTECTION.md` para a validação e a proteção
da branch.

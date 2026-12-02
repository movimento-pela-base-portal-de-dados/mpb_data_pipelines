# Contribuição

O repositório tem uma branch permanente e protegida, a `main`, que recebe os
Pull Requests das branches curtas:

```
feature/* fix/* chore/* docs/*  --PR-->  main
```

## Branches

Crie a branch a partir de `main` com `feature/<descricao>`, `fix/<descricao>`,
`chore/<descricao>` ou `docs/<descricao>`. Abra o Pull Request para `main`.
Mantenha a branch pequena, atualize-a com `main` quando necessário e remova-a
após o merge.

## Validação local

Use [uv](https://docs.astral.sh/uv/). O arquivo `.python-version` fixa o Python
3.11, e o uv baixa essa versão automaticamente.

Os comandos abaixo repetem os checks do CI (`.github/workflows/_checks.yml`), que
roda o lint e os testes em todo Pull Request para `main` e em todo push na `main`:

```bash
uv sync --locked
uv run pre-commit install
uv run ruff check .
uv run ruff format --check .
uv run pyrefly check
uv run pytest -q
```

As constantes de cada pacote ficam no `constants.py` do próprio diretório
(veja `CLAUDE.md`).

`pre-commit install` instala dois hooks Git. No `git commit`, o Ruff corrige e
formata os arquivos em stage; se houver mudança, o commit é bloqueado para
revisão e novo `git add`. No `git push`, o Ruff verifica o repositório inteiro e o
Pyrefly checa os tipos.
`--no-verify` ignora os hooks.

Novas dependências entram com `uv add` (ou `uv add --dev`); o `uv.lock` é
versionado e `uv sync --locked` falha se ele estiver desatualizado.

Segredos, `.env` e dados sensíveis nunca são versionados. Mudanças de schema e
contratos devem ser explícitas no PR; mudanças em decisões arquiteturais
existentes exigem ADR.

Pull Requests abertos pelo Dependabot seguem a mesma revisão; não há merge
automático de atualizações.

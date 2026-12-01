# Proteção recomendada para `main`

O repositório tem uma branch permanente, a `main`. Aplicar uma ruleset para ela:

- Pull Request obrigatório, com uma aprovação de qualquer pessoa com acesso de
  escrita;
- conversas resolvidas antes do merge;
- aprovação anterior descartada quando novos commits alterarem o PR;
- bloqueio de force push e de deleção da branch;
- nenhuma exceção permanente para push direto.

O repositório não tem workflows do GitHub Actions, então a ruleset não deve
exigir checks de status: um check obrigatório que nunca roda bloqueia o merge.
A validação (lint, formatação e testes) é local; veja `CONTRIBUTING.md`.

A revisão pelos owners de `.github/CODEOWNERS` não é obrigatória. O GitHub
apenas solicita a revisão deles de forma automática. A aprovação extra para
commits sem atribuição (por exemplo, coautoria de agentes) fica desativada.
Assim, uma única aprovação de qualquer revisor é suficiente.

As rulesets dependem de permissão administrativa no GitHub e devem ser
conferidas em **Settings → Rules → Rulesets** após sua aplicação.

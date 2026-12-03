# ADR 0003: Scripts manuais no lugar do Prefect

- Status: aceita
- Data: 2026-12-02
- Substitui: [ADR 0001](0001-prefect-self-hosted-ec2.md) e [ADR 0002](0002-ci-cd.md)

## Contexto

As ADRs 0001 e 0002 previam um orquestrador Prefect self-hosted na EC2, com imagens no ECR e
deploy automático. O único flow implementado era o `healthcheck`.

A necessidade atual é outra: pessoas da equipe publicam pesquisas no CKAN do portal de forma
pontual. Os metadados precisam obedecer ao schema `pesquisa` do mpb-ckan.

## Decisão

- O repositório deixa de usar o Prefect. Saem:
  - o orquestrador (`orchestrator/`, `prefect.yaml`, `Dockerfile`);
  - os workflows de imagem e deploy;
  - o pacote `mpb_data_pipelines`.
- A publicação passa a ser feita pela biblioteca `ckan_mpb`, chamada em código Python ou pelos
  scripts `scripts.validate` e `scripts.publish`, executados manualmente.
- **Validação antes do envio.** O modelo `Research` usa enums com as opções do schema. Antes da
  primeira escrita, o cliente compara o modelo com o schema que o CKAN está rodando, e uma
  divergência bloqueia o envio.
- **CI.** Fica só com lint (Ruff e Pyrefly) e testes. A branch `staging` deixa de existir; os
  PRs vão direto para a `main`.

## Alternativas consideradas

- **Manter o Prefect:** exige operar a EC2, o Postgres, o ECR e o CD para flows que não existem.
- **Prefect Cloud:** remove a operação do servidor, mas mantém a dependência e o custo de um
  orquestrador.

## Consequências

- Não há execuções agendadas: cada publicação é disparada por uma pessoa.
- A EC2, o ECR e as roles de OIDC do orquestrador podem ser desativados no `mpb-infra`.
- O check `checks / Image / Image build and integration` sai da ruleset da `main`. Os
  obrigatórios passam a ser `Python lint` e `Python tests`.
- Se surgir uma ingestão recorrente (por exemplo, de uma fonte externa), a orquestração volta a
  ser discutida em uma nova ADR.

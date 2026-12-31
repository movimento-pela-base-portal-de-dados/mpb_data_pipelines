# mpb-data-pipelines

Pipelines de aquisição, tratamento, validação e publicação de dados do Portal de Dados Movimento pela Base.

## Escopo

A aplicação CKAN possui ciclo de vida independente. Este repositório não deve conter infraestrutura AWS nem código da aplicação CKAN.

## Estrutura
- `src/ckan_mpb`: biblioteca para publicar pesquisas no CKAN (modelo `Research`, enums do schema
  e cliente `CKAN_MPB`).
- `src/scripts`: scripts executados manualmente (veja as seções 5 e 6 de "Enviar uma pesquisa
  para o CKAN"):
  - `scripts.extractor`: lê a planilha de pesquisas e grava um YAML no formato de
    `examples/research.yaml` (o download dos arquivos fica em `scripts/download.py`);
  - `scripts.validate`: valida um YAML de pesquisas e compara o modelo com o schema do CKAN;
  - `scripts.publish`: publica no CKAN as pesquisas de um YAML;
  - `python -m scripts`: roda os três em sequência.
- `examples`: arquivos de entrada de exemplo.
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

Os hooks executam o Ruff (lint e formatação) e o Pyrefly (tipos):
- `git commit`: corrige os arquivos em stage. Se algo mudar, o commit é bloqueado; revise, faça `git add` e repita.
- `git push`: verifica o repositório inteiro e roda o Pyrefly (checagem de tipos).

Para executar manualmente: `uv run pre-commit run --all-files`.

## Enviar uma pesquisa para o CKAN

O pacote `ckan_mpb` cria pesquisas (conjuntos de dados do tipo `pesquisa`) no CKAN do portal.
Os metadados são validados duas vezes antes de qualquer envio:

1. Ao montar a pesquisa: cada campo é conferido pelo modelo `Research` (campos obrigatórios,
   opções de cada campo de escolha, formato do slug e das tags, arquivos que existem).
2. Antes da primeira escrita: o cliente compara o modelo com o schema que o CKAN está rodando.
   Se um campo ou uma opção mudou no CKAN, nada é enviado.

`create_research` nunca sobrescreve: se já existe uma pesquisa com o mesmo `name`, o envio falha
e o CKAN não muda. Para alterar uma pesquisa existente, use `update_research`.

### 1. Configurar o acesso

Copie `.env.example` para `.env` e preencha:

| Variável | O que é |
|---|---|
| `CKAN_URL` | Endereço do CKAN, por exemplo `http://localhost:5000`. |
| `CKAN_API_KEY` | Token de API do seu usuário no CKAN: no portal, **Perfil → Tokens de API**. |
| `CKAN_OWNER_ORG` | `name` da organização que recebe as pesquisas. |

O `.env` não é versionado. Nunca coloque o token no código.

### 2. Uso básico

```python
from ckan_mpb import (
    CKAN_MPB,
    DocumentType,
    EducationStage,
    File,
    Link,
    Research,
    ResearchAlreadyExistsError,
    ThematicGroup,
)

# Monte a pesquisa. Os campos são validados aqui: um valor inválido levanta
# `pydantic.ValidationError` antes de qualquer acesso ao CKAN.
research = Research(
    name="minha-pesquisa",  # slug da URL (/pesquisa/minha-pesquisa): minúsculas, números, - e _
    title="Minha pesquisa",  # obrigatório
    keywords=["BNCC", "currículo"],  # opcional
    # Campos de escolha usam enums, com as opções do schema do CKAN.
    thematic_group=ThematicGroup.IMPLEMENTACAO_BNCC,
    education_stages=[EducationStage.ENSINO_FUNDAMENTAL, EducationStage.ENSINO_MEDIO],
    year=2025,
    summary="Resumo da pesquisa, em Markdown.",
    private=True,  # True: só membros da organização veem a pesquisa
    # Arquivos locais, enviados por upload. O nome do recurso é o nome do arquivo, a menos
    # que `name` seja informado.
    files=[
        File("caminho/para/relatorio.pdf", name="Relatório", document_type=DocumentType.RELATORIO)
    ],
    # Recursos que apontam para uma URL, sem upload.
    links=[Link(url="https://example.org/pesquisa.pdf", name="Documento")],
)

# Sem argumentos, o cliente lê CKAN_URL, CKAN_API_KEY e CKAN_OWNER_ORG do .env.
with CKAN_MPB() as ckan_mpb:
    try:
        # Confere o modelo com o schema do CKAN, cria a pesquisa e envia os recursos.
        created = ckan_mpb.create_research(research)
        print("Criada:", created["name"])
    except ResearchAlreadyExistsError:
        # Já existe uma pesquisa com esse `name`: nada foi alterado.
        print("A pesquisa já existe.")
```

### 3. Consultar, atualizar e apagar pesquisas

```python
from ckan_mpb import CKAN_MPB, File, ResearchNotFoundError, ThematicGroup

with CKAN_MPB() as ckan_mpb:
    # Nomes de todas as pesquisas, inclusive as privadas, em ordem alfabética.
    print(ckan_mpb.list_research())

    # Lê uma pesquisa como `Research` (ou `None` se ela não existe). Os recursos não são
    # carregados: `files` e `links` vêm vazios.
    research = ckan_mpb.get_research("minha-pesquisa")

    # Altere só o que precisa. Cada valor é validado na atribuição.
    research.year = 2025
    research.thematic_group = ThematicGroup.ENSINO_APRENDIZAGEM
    # Recursos são comparados pelo nome: "Relatório" já existe e é substituído pelo novo
    # arquivo; um nome novo cria um recurso; os recursos não listados continuam lá.
    research.files = [File("caminho/para/relatorio-v2.pdf", name="Relatório")]

    # Grava no CKAN. Os metadados passam a ser exatamente os do objeto.
    ckan_mpb.update_research(research)

    try:
        # Move a pesquisa para a lixeira do CKAN. Ela some do portal e o `name` pode ser
        # usado de novo por `create_research`.
        ckan_mpb.delete_research("minha-pesquisa")
    except ResearchNotFoundError:
        print("A pesquisa não existe.")
```

`update_research` grava todos os metadados do objeto: um campo vazio no objeto é apagado no
CKAN. Por isso, para alterar poucos campos, parta de `get_research`. O que ele não muda:
- a organização da pesquisa;
- a visibilidade, se `private` não for passado ao montar o `Research`. Uma pesquisa privada não
  fica pública por esquecimento; para mudar, passe `private=True` ou `private=False`;
- os recursos que não estão em `files` ou `links`.

`get_research` levanta `pydantic.ValidationError` se os metadados no CKAN não passam na validação
do modelo (por exemplo, uma pesquisa sem tags). Nesse caso, monte o `Research` completo e use
`update_research`.

`delete_research` não apaga de vez: a pesquisa fica na lixeira e só um sysadmin pode
removê-la definitivamente (**Admin → Lixeira**).

### 4. Campos da pesquisa

| Campo em `Research` | Campo no CKAN | Tipo | Obrigatório |
|---|---|---|---|
| `name` | `name` (URL) | texto (slug) | sim |
| `title` | `title` | texto | sim |
| `keywords` | `tag_string` | lista de textos | |
| `thematic_group` | `tema` | `ThematicGroup` | |
| `levers` | `alavanca` | lista de `Lever` | |
| `education_stages` | `etapa` | lista de `EducationStage` | |
| `study_type` | `tipo_estudo` | `StudyType` | |
| `year` | `ano` | número inteiro | |
| `observatory` | `observatorio` | `Observatory` | |
| `audience` | `publico` | lista de textos | |
| `topics` | `topico` | lista de textos | |
| `objective` | `objetivo` | texto | |
| `support` | `apoio` | lista de textos | |
| `conducted_by` | `realizacao` | lista de textos | |
| `scopes` | `recorte` | lista de `Scope` | |
| `summary` | `notes` (Resumo) | texto (Markdown) | |
| `alternative_title` | `titulo_alternativo` | texto | |
| `search_terms` | `termos_busca` | lista de textos | |
| `license` | `license_id` | `License` | |
| `private` | `private` | `True` ou `False` (padrão `False`) | |
| `files` | recursos com upload | lista de `File` | |
| `links` | recursos com URL | lista de `Link` | |

`File` e `Link` recebem `name`, `document_type` (`DocumentType`, padrão `DOCUMENTO`) e `format`
(por exemplo `PDF`). Os nomes dos recursos não podem se repetir na mesma pesquisa.

As opções de cada enum são os `value`s do schema `pesquisa` do mpb-ckan
(`src/ckanext-mpb/ckanext/mpb/schemas/pesquisa.yaml`), definidos em `src/ckan_mpb/models.py`.

### 5. Enviar várias pesquisas por arquivo

Para enviar sem escrever código, descreva as pesquisas em YAML ou JSON, com os mesmos campos de
`Research`, como em `examples/research.yaml`. Caminhos em `files` são relativos ao arquivo.

```bash
# Valida as pesquisas e compara o modelo com o schema do CKAN em CKAN_URL.
uv run python -m scripts.validate examples/research.yaml

# Valida, mostra o que seria enviado e avisa quais pesquisas já existem. Não envia nada.
uv run python -m scripts.publish examples/research.yaml --dry-run

# Envia. Se alguma pesquisa for inválida, nada é enviado.
uv run python -m scripts.publish examples/research.yaml
```

Sem acesso ao CKAN, `scripts.validate --schema <pesquisa.yaml do mpb-ckan>` valida contra o
arquivo do schema.

### 6. Publicar as pesquisas da planilha do observatório

Um comando roda os três scripts em sequência: `scripts.extractor` (planilha -> YAML),
`scripts.validate` e `scripts.publish`. Se um passo falha, os seguintes não rodam.

```bash
uv run playwright install chromium   # uma vez, para baixar os arquivos do SharePoint
```

```bash
# Mostra o que seria enviado, sem publicar.
uv run python -m scripts --dry-run

# Publica.
uv run python -m scripts
```

Os passos também podem rodar separados:

```bash
uv run python -m scripts.extractor [--planilha input/input.xlsx] [--sem-download]
uv run python -m scripts.validate output/pesquisas.yaml [--schema tests/fixtures/pesquisa.yaml]
uv run python -m scripts.publish output/pesquisas.yaml [--dry-run]
```

| Opção | Efeito |
|---|---|
| `--planilha PATH` | Planilha lida. Padrão: `input/input.xlsx`. |
| `--saida-dir DIR` | Onde ficam o YAML e os arquivos baixados. Padrão: `output/`. |
| `--sem-download` | Não baixa os arquivos: usa os que uma execução anterior deixou em `--saida-dir`. |
| `--dry-run` | Só em `python -m scripts`; passado ao `publish`: valida e mostra o que seria enviado, sem publicar. |

O `scripts.extractor`:

1. lê as abas de `ABAS` em `src/scripts/constants.py`, uma por período (ignora a `Metadados`);
2. baixa os arquivos das colunas de link para `output/arquivos/<aba>/<linha>/<tipo>/`. Os links
   do SharePoint são baixados com o Playwright, logado com a conta do `.env`. Quando o
   `Link acesso` não é um arquivo (uma página, um vídeo do YouTube), ele vai como link externo
   (`links` no YAML); nas outras colunas de link, o recurso só é publicado com o arquivo;
3. limpa e normaliza as colunas (erros de digitação, marcadores de vazio, caixa alta,
   separadores) e converte as opções (tema, alavanca, etapa...) para os enums do `ckan_mpb`;
4. valida cada pesquisa com o modelo `Research` e grava `output/pesquisas.yaml`.

No YAML, um comentário antes de cada pesquisa diz de que aba e linha ela veio e lista os avisos
da limpeza (o que não coube no schema). Uma pesquisa inválida fica comentada, com os erros, porque
o `publish` não envia nada se alguma entrada do arquivo for inválida. Para corrigir, altere a
planilha e gere o YAML de novo.

Regras da planilha:

- Toda pesquisa vai com `private: true`, sem exceção: no CKAN, só membros da organização a veem.
- `Não publicar` em `Palavras chave`: não vira tag; se a célula só tiver isso, a pesquisa vai sem
  palavras-chave.
- `Não divulgar` em `Formato do arquivo` ou nas colunas de link: o arquivo é publicado mesmo assim;
  a marca fica como aviso no YAML.
- Alavanca: `Todas` ou `Todos` viram todas as alavancas (Avaliação, Currículo, Formação Docente e
  Material Didático).
- Etapa de ensino: `Todas` ou `Todos` viram Educação Infantil, Ensino Fundamental e Ensino Médio.
  EJA e Ensino Superior são opções à parte e só entram quando escritas na célula.

`src/scripts/constants.py` tem as regras de limpeza (`CORRECOES`, `SINONIMOS`, `SIGLAS`, apelidos
das opções) e as configurações do download.

Além das variáveis do CKAN (seção 1), o `.env` precisa de `SHAREPOINT_USER` e
`SHAREPOINT_PASSWORD` para baixar os arquivos do SharePoint; variáveis definidas no ambiente têm
precedência. O login é feito sem janela do navegador, então a conta não pode exigir MFA. A sessão
fica em `.sharepoint_state.json` (não versionado) e é reaproveitada nas próximas execuções.

O `publish` só cria pesquisas. Por isso, depois da primeira publicação, as pesquisas que já
existem no CKAN aparecem como erro, e o comando termina com código 1 mesmo quando as novas foram
criadas. Para mudar uma pesquisa que já foi publicada, use `update_research` (seção 3).

### 7. Erros comuns

| Erro | Causa | O que fazer |
|---|---|---|
| `pydantic.ValidationError` | Campo obrigatório vazio, opção inválida, slug ou tag fora do formato, arquivo inexistente. | Corrija o campo indicado na mensagem. |
| `ResearchAlreadyExistsError` | Já existe uma pesquisa com o mesmo `name`. | Use outro `name` ou altere a pesquisa existente pelo portal. |
| `SchemaMismatchError` | O schema do CKAN mudou (campo ou opção nova, removida ou que passou a ser obrigatória). | Atualize `src/ckan_mpb/models.py` e a cópia em `tests/fixtures/pesquisa.yaml`. |
| `ResearchNotFoundError` | `update_research` ou `delete_research` com um `name` que não existe (ou que está na lixeira). | Confira o `name`; para criar, use `create_research`. |
| `ResourceUploadError` | A pesquisa foi criada ou atualizada, mas o envio de um recurso falhou. | Rode `update_research` de novo: o recurso com o mesmo nome é substituído. |
| `ConfigurationError` | Falta `CKAN_URL` ou `CKAN_OWNER_ORG`. | Preencha o `.env`. |
| `CKANAPIError` | O CKAN recusou a ação, por exemplo por token inválido ou sem permissão. | Confira o token e se o usuário é membro da organização. |

## Preparação de engenharia

O desenvolvimento segue branches curtas com Pull Requests para `main`. Consulte
`CONTRIBUTING.md` e `.github/BRANCH_PROTECTION.md` para a validação e a proteção
da branch.

# Planilha de pesquisas

`planilha_para_yaml.py` lê a planilha do observatório e grava `output/pesquisas.yaml`, no formato
de `examples/research.yaml`. A validação e a publicação ficam com os scripts `scripts.validate` e
`scripts.publish` (veja o `README.md` da raiz).

Para rodar tudo (planilha, validação e publicação) de uma vez:

```sh
uv run playwright install chromium   # uma vez, para o download do SharePoint
uv run python -m scripts.pesquisas [--sem-download] [--dry-run]
```

Se um passo falha, os seguintes não rodam. Os passos também podem rodar separados:

```sh
uv run python -m scripts.pesquisas.planilha_para_yaml [--sem-download]
uv run python -m scripts.validate output/pesquisas.yaml
uv run python -m scripts.publish output/pesquisas.yaml [--dry-run]
```

O script:

1. lê as abas `2022`, `2023`, `2024` e `2025-2026` (ignora a `Metadados`);
2. baixa os arquivos das colunas de link para `output/arquivos/<aba>/<linha>/<tipo>/`. Os links
   do SharePoint são baixados com o Playwright, logado com a conta do `.env`. Com
   `--sem-download`, usa os arquivos que uma execução anterior baixou;
3. limpa e normaliza as colunas (erros de digitação, marcadores de vazio, caixa alta,
   separadores) e converte as opções (tema, alavanca, etapa...) para os enums do `ckan_mpb`;
4. valida cada pesquisa com o modelo `Research` e grava o YAML.

No YAML, um comentário antes de cada pesquisa diz de que aba e linha ela veio e lista os avisos
da limpeza (o que não coube no schema). Uma pesquisa inválida fica comentada, com os erros, porque
o `publish` não envia nada se alguma entrada do arquivo for inválida. Para corrigir, altere a
planilha e gere o YAML de novo.

Instruções na planilha:

- `Não publicar` em `Palavras chave`: a pesquisa fica sem tags e, por isso, inválida e comentada.
- `Não divulgar` em `Formato do arquivo` ou nas colunas de link: a pesquisa vai com
  `private: true`, com o arquivo.

O `publish` só cria pesquisas: uma pesquisa que já existe no CKAN é informada como erro e não é
alterada.

`constants.py` tem as regras de limpeza (`CORRECOES`, `SINONIMOS`, `SIGLAS`, apelidos das
opções) e as configurações do download, que fica em `download.py`.

O download usa `SHAREPOINT_USER` e `SHAREPOINT_PASSWORD` do `.env` na raiz do repositório (não
versionado); variáveis definidas no ambiente têm precedência. O login da Microsoft é feito uma vez
e a sessão fica em `.sharepoint_state.json` (não versionado). O login é automático, sem janela
do navegador: a conta não pode exigir MFA.

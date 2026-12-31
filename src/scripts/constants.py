"""Constants of the scripts (`extractor`, `download`, `validate`, `publish`)."""

from pathlib import Path

from ckan_mpb import DocumentType, EducationStage, Lever, ThematicGroup

# --------------------------------------------------------------------------------------------
# validate and publish
# --------------------------------------------------------------------------------------------

# Keys of the input file (the `Research` field names).
KEY_NAME = "name"
KEY_FILES = "files"
KEY_PATH = "path"

# Printed by `publish` when a dataset was created but a resource failed: running `publish` again
# would only report that the dataset already exists.
RESOURCE_RETRY_HINT = (
    "  The research was created without all its resources, and running publish again will "
    "report that it already exists. Send the resources with `CKAN_MPB.update_research` (see "
    "the README) or through the portal."
)

# --------------------------------------------------------------------------------------------
# Arquivos
# --------------------------------------------------------------------------------------------

DEFAULT_PLANILHA = Path("input/input.xlsx")
# Diretório de saída: recebe o YAML e os arquivos baixados. Os `path` de `files` no YAML são
# relativos a este diretório.
DEFAULT_SAIDA_DIR = Path("output")
YAML_NOME = "pesquisas.yaml"  # entrada de `scripts.validate` e `scripts.publish`
YAML_LARGURA = 100  # largura das linhas do YAML, como no Ruff
ARQUIVOS_SUBDIR = "arquivos"

# --------------------------------------------------------------------------------------------
# Planilha
# --------------------------------------------------------------------------------------------

# Abas lidas, uma por período. A aba `Metadados` (consolidado) é ignorada. Todas precisam ter o
# mesmo cabeçalho.
ABAS = (
    "2014",
    "2015",
    "2016",
    "2017",
    "2018",
    "2019",
    "2020",
    "2021",
    "2022",
    "2023",
    "2024",
    "2025-2026",
)
LINHA_CABECALHO = 1

# Cabeçalhos das colunas, sem os espaços nas pontas (`Título da Pesquisa ` tem um no fim).
COL_TITULO = "Título da Pesquisa"
COL_LINK = "Link acesso"
COL_TEMA = "Grupo temático"
COL_ALAVANCA = "Alavanca"
COL_ETAPA = "Etapa de ensino"
COL_PALAVRAS_CHAVE = "Palavras chave"
COL_TIPO_ESTUDO = "Tipo de estudo"
COL_FORMATO = "Formato do arquivo"
COL_ANO = "Ano"
COL_OBSERVATORIO = "Observatório"
COL_PUBLICO = "Público"
COL_TOPICO = "Tópico"
COL_OBJETIVO = "Objetivo"
COL_APOIO = "Apoio"
COL_REALIZACAO = "Realização"
COL_RECORTE = "Recorte"
# A planilha repete o cabeçalho `Resumo` (colunas Q e U); só a primeira (Q) é extraída.
COL_RESUMO = "Resumo"
COL_TRADUCAO = "Tradução"
COL_RELATORIO = "Relatório"
COL_SUMARIO = "Sumário"
COL_FICHA_SITE = "Ficha site"
COL_OBS = "OBS"

# Colunas com o link de um recurso: cabeçalho -> `tipo_documento` do recurso.
COLUNAS_LINK = {
    COL_LINK: DocumentType.DOCUMENTO,
    COL_RELATORIO: DocumentType.RELATORIO,
    COL_SUMARIO: DocumentType.SUMARIO_EXECUTIVO,
    COL_FICHA_SITE: DocumentType.FICHA_SITE,
}
# Colunas cujo link vira um recurso de link externo (`links` no YAML) quando não é um arquivo
# (página, vídeo do YouTube...). Nas outras, o recurso só é publicado com o arquivo.
COLUNAS_LINK_EXTERNO = (COL_LINK,)
# Nome do recurso de link externo no CKAN.
NOME_LINK_EXTERNO = "Link de acesso"

# --------------------------------------------------------------------------------------------
# Limpeza
# --------------------------------------------------------------------------------------------

# Valores que a planilha usa para "sem valor": VLOOKUP com célula de origem vazia (0), erros de
# fórmula do Excel (`#N/A` = título não encontrado na `Planilha3`) e marcações manuais.
VALORES_NULOS = frozenset(
    {"0", "-", "N/a", "N/A", "#N/A", "#REF!", "#VALUE!", "#DIV/0!", "#NAME?", "#NUM!", "#NULL!"}
)

# Espaço de largura zero e afins: aparecem em títulos copiados de outros documentos.
CARACTERES_INVISIVEIS = ("​", "‌", "‍", "⁠", "﻿")
RE_ESPACOS = r"[ \t ]+"
RE_ESPACO_ANTES_PONTUACAO = r"[ \t]+([.,;:])(?=\s|$)"
RE_LINHAS_EM_BRANCO = r"\n{3,}"

# Erros de digitação encontrados na planilha (regex -> correção), aplicados em todas as colunas.
CORRECOES = {
    r"\bEudcação\b": "Educação",
    r"\bencaminahmento\b": "encaminhamento",
    r"\bcoletânia\b": "coletânea",
    r"\bColetânia\b": "Coletânea",
    r"\bterrotório\b": "território",
    r"\bdatransição\b": "da transição",
    r"\bahabilidades\b": "habilidades",
    r"\bldieranças\b": "lideranças",
    r"\binduçao\b": "indução",
    r"\bcarga horário\b": "carga horária",
    r"\banos anos\b": "anos",
    r"\bbem sucedidas\b": "bem-sucedidas",
    r"\bMunicipios vulneraveis\b": "Municípios vulneráveis",
    r"\bSintese\b": "Síntese",
    r"\bAvamec\b": "AvaMEC",
}

# Títulos: `Continuada_ Uma síntese` vem de nome de arquivo, em que `:` vira `_`.
RE_TITULO_SUBLINHADO = r"_\s+"
TITULO_SUBLINHADO_POR = ": "
# Palavras em maiúsculas viram minúsculas quando o título está quase todo em maiúsculas (mais
# que esta proporção de letras) ou quando têm pelo menos este tamanho. Siglas são mantidas.
PROPORCAO_MAIUSCULAS = 0.6
TAMANHO_MIN_PALAVRA_MAIUSCULA = 7
SIGLAS = frozenset(
    {
        "BNC", "BNCC", "CNE", "DCN", "DF", "EF", "EI", "EJA", "EM", "ENEM", "EPT", "ERER",
        "FUNDEB", "MEC", "MPB", "SAEB", "UF",
    }
)  # fmt: skip
# Nomes próprios com grafia fixa em títulos e palavras-chave (os mais longos primeiro).
TERMOS_PROPRIOS = (
    "Base Nacional Comum Curricular",
    "Novo Ensino Médio",
    "BNC-Computação",
    "Novo Fundeb",
    "AvaMEC",
    "Fundeb",
    "Ideb",
    "Saeb",
)

# Resumo: `//` separa partes do texto (viram parágrafos) e `[Nome: ...]` é comentário interno.
SEPARADOR_PARTES_RESUMO = "//"
PARAGRAFO = "\n\n"
RE_COMENTARIO_INTERNO = r"\s*\[[A-ZÀ-Ú][\wÀ-ú]*:[^\]]*\]"
PONTUACAO_FINAL = ".!?"

# Separadores das colunas com vários valores. `dividir` não divide dentro de parênteses.
SEPARADORES_ETAPA = (",", ";", " e ", "//", "\n")
SEPARADORES_ALAVANCA = (",", ";", " e ", "//", "\n")
SEPARADORES_PALAVRAS_CHAVE = (",", ";", "//", "\n")
SEPARADORES_RECORTE = (",", ";", "//", "\n")
SEPARADORES_LISTAS = {
    COL_PUBLICO: (";",),
    COL_TOPICO: (";", ","),
    COL_APOIO: (";", ","),
    COL_REALIZACAO: (";", ",", " e "),
}
# Grafias diferentes do mesmo valor nas colunas de lista. Diferenças só de maiúsculas e
# minúsculas são resolvidas pela grafia mais comum na coluna.
SINONIMOS = {
    "Análise de Políticas Públicas": "Analistas de Políticas Públicas",
    "MPB": "Movimento pela Base",
}
# Valores digitados na coluna errada: são descartados com aviso.
VALORES_FORA_DO_LUGAR = {
    COL_OBJETIVO: ("Análise",),
}
# Marca de dúvida deixada por quem preencheu (`Não?`, `MPB?`): o valor é usado, com aviso.
MARCA_DUVIDA = "?"

# Toda pesquisa é publicada como privada (`private: true`), sem exceção: só membros da
# organização no CKAN a veem.
PESQUISA_PRIVADA = True
# Instrução na coluna `Palavras chave`: sai das tags e fica registrada como aviso no YAML.
MARCAS_NAO_PUBLICAR = ("não publicar", "nao publicar")
# Instrução na coluna `Formato do arquivo` (ou nas colunas de link): o arquivo é baixado e
# publicado; fica registrada como aviso no YAML.
MARCAS_NAO_DIVULGAR = ("não divulgar", "nao divulgar", "nao_divulgar")

# `Formato do arquivo` (slug) -> formato do recurso, usado quando o arquivo não tem extensão.
FORMATOS_ARQUIVO = {"pdf": "PDF", "word": "DOCX", "ppt": "PPTX", "excel": "XLSX"}

# Tradução: seções `Título:`, `Palavras-chave:` e `Termos e frases para otimização de busca:`,
# separadas por quebra de linha ou por `//`. Texto sem seção é um título alternativo.
SEPARADOR_SECOES_TRADUCAO = "//"
RE_SECAO_TRADUCAO = (
    r"(?im)^[ \t]*(t[íi]tulo|palavras[- ]chave|termos e frases para otimiza[çc][ãa]o de busca)"
    r"[ \t]*:"
)
SECAO_TITULO = "titulo"
SECAO_PALAVRAS_CHAVE = "palavras_chave"
SEPARADORES_PALAVRAS_CHAVE_TRADUCAO = (",", ";", "\n")
SEPARADORES_TERMOS_BUSCA = (";", "\n")
ASPAS = "\"'“”"

# Tamanho máximo do slug antes do sufixo de desempate (o CKAN aceita até 100 caracteres).
SLUG_MAX_LEN = 90

# --------------------------------------------------------------------------------------------
# Schema `pesquisa` do CKAN
# --------------------------------------------------------------------------------------------
# As opções de cada campo são os enums do `ckan_mpb` (`ThematicGroup`, `Lever`...), e o modelo
# `Research` valida cada pesquisa. Aqui ficam só os textos da planilha que não são as opções.

# Os rótulos do schema, que são os textos da planilha.
APELIDOS_TEMA = {
    "Conteúdos e competências": (ThematicGroup.CONTEUDOS_COMPETENCIAS,),
    "Implementação da BNCC": (ThematicGroup.IMPLEMENTACAO_BNCC,),
    "Revisão de política curricular": (ThematicGroup.REVISAO_POLITICA_CURRICULAR,),
    "Políticas Educacionais": (ThematicGroup.POLITICAS_EDUCACIONAIS,),
    "Ensino e Aprendizagem": (ThematicGroup.ENSINO_APRENDIZAGEM,),
}
# Os textos de alavanca (`Formação docente`, `Material didático`...), tipo de estudo,
# observatório e recorte já são as opções, sem acento. `Todas`/`Todos` em alavanca viram todas.
APELIDOS_ALAVANCA = {
    "Todas": tuple(Lever),
    "Todos": tuple(Lever),
}
# `Todas`/`Todos`: infantil, fundamental e médio. EJA e ensino superior só quando escritos.
ETAPAS_TODAS = (
    EducationStage.EDUCACAO_INFANTIL,
    EducationStage.ENSINO_FUNDAMENTAL,
    EducationStage.ENSINO_MEDIO,
)
APELIDOS_ETAPA = {
    "Todas": ETAPAS_TODAS,
    "Todos": ETAPAS_TODAS,
    "Educação de Jovens e Adultos": (EducationStage.EJA,),
}

# Caracteres que o CKAN não aceita nas tags (`ckan_mpb.constants.TAG_PATTERN`): trocados por
# espaço antes da validação.
RE_TAG_CARACTERES_INVALIDOS = r"[^\w \-.]"

# --------------------------------------------------------------------------------------------
# Download
# --------------------------------------------------------------------------------------------

# Status do download de cada recurso. `pulado`: `--sem-download` sem arquivo já baixado.
DOWNLOAD_OK = "baixado"
DOWNLOAD_SEM_LINK = "sem_link"
DOWNLOAD_REQUER_AUTENTICACAO = "requer_autenticacao"
DOWNLOAD_NAO_E_ARQUIVO = "nao_e_arquivo"
DOWNLOAD_ERRO = "erro"
DOWNLOAD_PULADO = "pulado"

USER_AGENT = "mpb-data-pipelines/0.1"
DOWNLOAD_TIMEOUT_SECONDS = 60.0
DOWNLOAD_CHUNK_BYTES = 1024 * 1024
DOWNLOAD_MAX_BYTES = 300 * 1024 * 1024

# Hosts que exigem login (o download anônimo devolve a página de login). Os arquivos são
# baixados com uma sessão do Playwright logada no SharePoint (veja abaixo).
HOSTS_AUTENTICADOS = ("sharepoint.com",)

# --------------------------------------------------------------------------------------------
# SharePoint (login com Playwright)
# --------------------------------------------------------------------------------------------

ENV_SHAREPOINT_USUARIO = "SHAREPOINT_USER"
ENV_SHAREPOINT_SENHA = "SHAREPOINT_PASSWORD"
# Página aberta para disparar o login da Microsoft.
SHAREPOINT_SITE_URL = "https://movimentopelabase.sharepoint.com/sites/PortalMovimentopelaBase"
# Cookies da sessão logada, reaproveitados entre execuções para não repetir o login.
# Contém credenciais de sessão: não versionar.
SHAREPOINT_ESTADO = Path(".sharepoint_state.json")
SHAREPOINT_ESTADO_PERMISSAO = 0o600
# Download direto de um arquivo, por caminho (`SourceUrl`) ou por id (`UniqueId`).
SHAREPOINT_DOWNLOAD_PATH = "/_layouts/15/download.aspx"
SHAREPOINT_LAYOUTS = "/_layouts/"
# `/:w:/r/sites/...`: prefixo de redirecionamento dos links do Office, antes do caminho do site.
RE_SHAREPOINT_PREFIXO_REDIRECIONAMENTO = r"^/:\w+:/r(?=/)"
SHAREPOINT_PARAM_CAMINHO = "id"  # `AllItems.aspx?id=<caminho do arquivo>`
SHAREPOINT_PARAM_DOCUMENTO = "sourcedoc"  # `Doc.aspx?sourcedoc={<id>}`
SHAREPOINT_PARAM_DOWNLOAD = "download=1"  # links de compartilhamento (`/:w:/s/...`)
# Tela de login da Microsoft.
SELETOR_EMAIL = "input[type=email]"
SELETOR_SENHA = "input[type=password]"
SELETOR_ENVIAR = "input[type=submit], button[type=submit]"
# "Continuar conectado?" depois da senha.
SELETOR_MANTER_CONECTADO = "#KmsiCheckboxField, [data-testid=kmsiVideo]"
# Tempo para concluir o login (redirecionamentos da Microsoft até o SharePoint).
SHAREPOINT_LOGIN_TIMEOUT_SECONDS = 300
SHAREPOINT_LOGIN_INTERVALO_MS = 1000
SHAREPOINT_PASSO_TIMEOUT_MS = 30_000
SHAREPOINT_ESPERA_PAGINA = "domcontentloaded"

GOOGLE_DRIVE_HOST = "drive.google.com"
GOOGLE_DOCS_HOST = "docs.google.com"
GOOGLE_DRIVE_DOWNLOAD_URL = "https://drive.usercontent.google.com/download"
GOOGLE_DOCS_EXPORT_FORMATS = {"document": "docx", "spreadsheets": "xlsx", "presentation": "pptx"}

# Extensões aceitas como arquivo de pesquisa e o mimetype de cada uma.
EXTENSOES_ACEITAS = {
    "pdf": "application/pdf",
    "doc": "application/msword",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "odt": "application/vnd.oasis.opendocument.text",
    "ppt": "application/vnd.ms-powerpoint",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "odp": "application/vnd.oasis.opendocument.presentation",
    "xls": "application/vnd.ms-excel",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "ods": "application/vnd.oasis.opendocument.spreadsheet",
    "csv": "text/csv",
}
NOME_ARQUIVO_PADRAO = "arquivo"

# --------------------------------------------------------------------------------------------
# Ambiente
# --------------------------------------------------------------------------------------------

# Arquivo com as variáveis do SharePoint (não versionado). Variáveis já definidas no
# ambiente têm precedência sobre o arquivo.
ENV_ARQUIVO = Path(".env")

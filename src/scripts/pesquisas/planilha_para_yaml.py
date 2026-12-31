"""Lê as pesquisas da planilha do observatório e grava um YAML para `scripts.publish`.

Uso:

    uv run python -m scripts.pesquisas.planilha_para_yaml [--planilha PATH] [--saida-dir DIR]
        [--sem-download]

Saída (em `--saida-dir`, padrão `output/`):

    pesquisas.yaml                          as pesquisas no formato de `examples/research.yaml`
    arquivos/<aba>/<linha>/<tipo>/<arq>     arquivo baixado de cada recurso

O YAML é a entrada de `scripts.validate` e `scripts.publish`, que validam e publicam:

    uv run python -m scripts.validate output/pesquisas.yaml
    uv run python -m scripts.publish output/pesquisas.yaml [--dry-run]

Antes de cada pesquisa, um comentário diz de que aba e linha ela veio e lista os avisos da
limpeza (o que não coube no schema). Uma pesquisa que não passa no modelo `ckan_mpb.Research`
fica comentada no YAML, com os erros, para não bloquear a publicação das outras.

Passos:

1. Lê as abas de `ABAS` em `constants.py`, uma por período (a aba `Metadados` é ignorada).
2. Baixa os arquivos das colunas de recurso (`Link acesso`, `Relatório`, `Sumário`,
   `Ficha site`), pelo texto da célula, se ele for uma URL, ou pelo hiperlink (veja
   `download.py`). Com `--sem-download`, usa os arquivos já baixados por uma execução anterior.
3. Limpa e normaliza cada coluna:
   - todas: tira caracteres invisíveis e espaços repetidos, corrige erros de digitação
     (`CORRECOES`) e troca os marcadores de vazio (`0`, `#N/A`, `#REF!`, `-`, `N/a`) por nada;
   - título: tira a caixa alta, mantendo siglas e nomes próprios;
   - colunas com opções no schema (tema, alavanca, etapa, tipo de estudo, observatório,
     recorte): convertidas para os enums do `ckan_mpb`, por apelido ou pelo texto; `Todas`
     em alavanca vira todas as alavancas;
   - colunas de lista (público, tópico, apoio, realização): divididas, com grafias unificadas;
   - palavras-chave: tags válidas do CKAN, em minúsculas (menos siglas e nomes próprios);
   - resumo: partes separadas por `//` viram parágrafos e comentários `[Nome: ...]` saem;
   - tradução: separada em título alternativo e termos de busca.
4. Marca toda pesquisa como privada (`private: true`), valida cada uma com o modelo `Research`
   e grava o YAML.
"""

import argparse
import re
import sys
import unicodedata
import warnings
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Any, TypeGuard
from urllib.parse import urlparse

import openpyxl
import yaml
from dotenv import load_dotenv
from openpyxl.cell import Cell, MergedCell
from openpyxl.utils.cell import coordinate_from_string

from ckan_mpb import EducationStage, Lever, Observatory, Research, Scope, StudyType, ThematicGroup
from ckan_mpb.constants import TAG_PATTERN

from ..common import validate_entry
from .constants import (
    ABAS,
    APELIDOS_ALAVANCA,
    APELIDOS_ETAPA,
    APELIDOS_TEMA,
    ASPAS,
    CARACTERES_INVISIVEIS,
    COL_ALAVANCA,
    COL_ANO,
    COL_APOIO,
    COL_ETAPA,
    COL_FICHA_SITE,
    COL_FORMATO,
    COL_OBJETIVO,
    COL_OBS,
    COL_OBSERVATORIO,
    COL_PALAVRAS_CHAVE,
    COL_PUBLICO,
    COL_REALIZACAO,
    COL_RECORTE,
    COL_RELATORIO,
    COL_RESUMO,
    COL_SUMARIO,
    COL_TEMA,
    COL_TIPO_ESTUDO,
    COL_TITULO,
    COL_TOPICO,
    COL_TRADUCAO,
    COLUNAS_LINK,
    COLUNAS_LINK_EXTERNO,
    CORRECOES,
    DEFAULT_PLANILHA,
    DEFAULT_SAIDA_DIR,
    DOWNLOAD_NAO_E_ARQUIVO,
    DOWNLOAD_PULADO,
    DOWNLOAD_SEM_LINK,
    ENV_ARQUIVO,
    FORMATOS_ARQUIVO,
    HOSTS_AUTENTICADOS,
    LINHA_CABECALHO,
    MARCA_DUVIDA,
    MARCAS_NAO_DIVULGAR,
    MARCAS_NAO_PUBLICAR,
    NOME_LINK_EXTERNO,
    PARAGRAFO,
    PESQUISA_PRIVADA,
    PONTUACAO_FINAL,
    PROPORCAO_MAIUSCULAS,
    RE_COMENTARIO_INTERNO,
    RE_ESPACO_ANTES_PONTUACAO,
    RE_ESPACOS,
    RE_LINHAS_EM_BRANCO,
    RE_SECAO_TRADUCAO,
    RE_TAG_CARACTERES_INVALIDOS,
    RE_TITULO_SUBLINHADO,
    SECAO_PALAVRAS_CHAVE,
    SECAO_TITULO,
    SEPARADOR_PARTES_RESUMO,
    SEPARADOR_SECOES_TRADUCAO,
    SEPARADORES_ALAVANCA,
    SEPARADORES_ETAPA,
    SEPARADORES_LISTAS,
    SEPARADORES_PALAVRAS_CHAVE,
    SEPARADORES_PALAVRAS_CHAVE_TRADUCAO,
    SEPARADORES_RECORTE,
    SEPARADORES_TERMOS_BUSCA,
    SIGLAS,
    SINONIMOS,
    SLUG_MAX_LEN,
    TAMANHO_MIN_PALAVRA_MAIUSCULA,
    TERMOS_PROPRIOS,
    TITULO_SUBLINHADO_POR,
    VALORES_FORA_DO_LUGAR,
    VALORES_NULOS,
    YAML_LARGURA,
    YAML_NOME,
)
from .download import baixar_arquivos, usar_arquivos_existentes

# --------------------------------------------------------------------------------------------
# Leitura da planilha
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Coluna:
    letra: str
    cabecalho: str  # como está na planilha

    @property
    def nome(self) -> str:
        """Cabeçalho sem os espaços nas pontas, como nas constantes `COL_*`."""
        return self.cabecalho.strip()

    @property
    def tipo_documento(self) -> str | None:
        return COLUNAS_LINK.get(self.nome)


def ler_colunas(cabecalhos: Iterable[Cell | MergedCell]) -> list[Coluna]:
    """Colunas com cabeçalho. Cabeçalho repetido (`Resumo`, em Q e U): só a primeira coluna."""
    colunas: dict[str, Coluna] = {}
    for cell in cabecalhos:
        if cell.value is not None:
            coluna = Coluna(letra_da_coluna(cell), str(cell.value))
            colunas.setdefault(coluna.nome, coluna)
    return list(colunas.values())


def letra_da_coluna(cell: Cell | MergedCell) -> str:
    # Uma célula mesclada (`MergedCell`) não tem `column_letter`; a letra sai da coordenada.
    return coordinate_from_string(cell.coordinate)[0]


def vazia(valor: object) -> bool:
    return valor is None or (isinstance(valor, str) and not valor.strip())


def is_url(valor: object) -> TypeGuard[str]:
    return isinstance(valor, str) and valor.strip().lower().startswith(("http://", "https://"))


def links_da_celula(cell: Cell | MergedCell) -> list[str]:
    """O texto da célula, se for URL; senão, o destino do hiperlink.

    O texto é o que quem preenche a planilha vê e corrige. O hiperlink pode ficar desatualizado
    ao colar um link novo por cima: em algumas linhas ele aponta para o arquivo da linha vizinha.
    Por isso o hiperlink só é usado quando o texto não é um link.
    """
    hiperlink = cell.hyperlink.target.strip() if cell.hyperlink and cell.hyperlink.target else None
    if is_url(cell.value):
        texto = cell.value.strip()
        if is_url(hiperlink) and hiperlink != texto:
            print(
                f"aviso: {cell.parent.title}!{cell.coordinate}: o hiperlink é diferente do texto;"
                " usado o texto",
                file=sys.stderr,
            )
        return [texto]
    return [hiperlink] if is_url(hiperlink) else []


def extrair(planilha: Path) -> list[dict]:
    """Uma pesquisa por linha: origem, valor bruto de cada coluna e links de cada recurso."""
    with warnings.catch_warnings():
        # A planilha usa uma extensão de validação de dados que o openpyxl não lê.
        warnings.simplefilter("ignore", UserWarning)
        # `data_only` lê o valor calculado das fórmulas (VLOOKUP), não a fórmula.
        workbook = openpyxl.load_workbook(planilha, data_only=True)
    colunas: list[Coluna] = []
    pesquisas: list[dict] = []
    for aba in ABAS:
        sheet = workbook[aba]
        colunas_aba = ler_colunas(sheet[LINHA_CABECALHO])
        if not colunas:
            colunas = colunas_aba
        elif colunas_aba != colunas:
            raise ValueError(f"aba {aba!r}: cabeçalho diferente da aba {ABAS[0]!r}")
        titulo = next(c for c in colunas if c.nome == COL_TITULO)

        for row in sheet.iter_rows(min_row=LINHA_CABECALHO + 1):
            cells = {letra_da_coluna(cell): cell for cell in row}
            # Linhas sem título (a aba `2023` tem linhas vazias formatadas no fim) são puladas.
            if vazia(cells[titulo.letra].value):
                continue
            pesquisas.append(
                {
                    "aba": aba,
                    "linha": row[0].row,
                    "valores": {c.nome: cells[c.letra].value for c in colunas},
                    "recursos": [
                        {
                            "tipo_documento": c.tipo_documento,
                            "links": links_da_celula(cells[c.letra]),
                        }
                        for c in colunas
                        if c.tipo_documento
                    ],
                }
            )
    return pesquisas


# --------------------------------------------------------------------------------------------
# Funções de limpeza
# --------------------------------------------------------------------------------------------


def slugify(texto: str, separador: str = "-") -> str:
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", separador, texto.lower()).strip(separador)


def limpar(valor: object) -> str | None:
    """Texto sem caracteres invisíveis, espaços repetidos e erros de digitação; None se vazio."""
    texto = "" if valor is None else str(valor)
    for caractere in CARACTERES_INVISIVEIS:
        texto = texto.replace(caractere, "")
    # Mantém as quebras de linha: separam valores em `Recorte` e seções em `Tradução`.
    texto = "\n".join(re.sub(RE_ESPACOS, " ", linha).strip() for linha in texto.splitlines())
    texto = re.sub(RE_LINHAS_EM_BRANCO, PARAGRAFO, texto).strip()
    texto = re.sub(RE_ESPACO_ANTES_PONTUACAO, r"\1", texto)
    if not texto or texto in VALORES_NULOS:
        return None
    for errado, certo in CORRECOES.items():
        texto = re.sub(errado, certo, texto)
    return texto


def dividir(texto: str | None, separadores: tuple[str, ...]) -> list[str]:
    """Partes sem repetição, divididas nos separadores, exceto dentro de parênteses."""
    partes: list[str] = []
    atual = ""
    nivel = 0
    i = 0
    while texto and i < len(texto):
        separador = next((s for s in separadores if texto.startswith(s, i)), None)
        if separador and nivel == 0:
            partes.append(atual)
            atual = ""
            i += len(separador)
            continue
        nivel += {"(": 1, ")": -1}.get(texto[i], 0)
        nivel = max(nivel, 0)
        atual += texto[i]
        i += 1
    partes.append(atual)
    vistos: set[str] = set()
    resultado = []
    for parte in partes:
        parte = parte.strip().rstrip(".;,").strip()
        if parte and parte.casefold() not in vistos and parte not in VALORES_NULOS:
            vistos.add(parte.casefold())
            resultado.append(parte)
    return resultado


def para_opcoes(
    texto: str, enum: type[StrEnum], apelidos: dict, separadores: tuple[str, ...] = ()
) -> tuple[list[str], list[str]]:
    """Opções do enum para o texto (por apelido ou pelo próprio texto) e trechos sem opção."""
    opcoes = [opcao.value for opcao in enum]
    apelidos = {slugify(apelido, "_"): valores for apelido, valores in apelidos.items()}
    inteiro = slugify(texto, "_")
    partes = [texto] if inteiro in apelidos or inteiro in opcoes else dividir(texto, separadores)
    escolhidas: list[str] = []
    sem_opcao: list[str] = []
    for parte in partes:
        slug = slugify(parte, "_")
        if slug in apelidos:
            escolhidas.extend(str(valor) for valor in apelidos[slug])
        elif slug in opcoes:
            escolhidas.append(slug)
        else:
            sem_opcao.append(parte)
    # Na ordem do schema.
    return [o for o in opcoes if o in escolhidas], sem_opcao


def link_externo(recurso: dict) -> str | None:
    """O link do recurso, se ele não é um arquivo e deve ser publicado como link externo.

    `nao_e_arquivo`: o download achou uma página, não um arquivo. `pulado` (`--sem-download`, sem
    arquivo de uma execução anterior): o mesmo, menos no SharePoint, onde a falta do arquivo é
    falha de download, não uma página.
    """
    links = [link for link in recurso["links"] if is_url(link)]
    if not links:
        return None
    if recurso["status"] == DOWNLOAD_NAO_E_ARQUIVO:
        return links[0]
    if recurso["status"] == DOWNLOAD_PULADO:
        return next(
            (
                link
                for link in links
                if not urlparse(link).netloc.lower().endswith(HOSTS_AUTENTICADOS)
            ),
            None,
        )
    return None


def com_termos_proprios(texto: str) -> str:
    for termo in TERMOS_PROPRIOS:
        texto = re.sub(rf"\b{re.escape(termo)}\b", termo, texto, flags=re.IGNORECASE)
    return texto


def listas_unificadas(linhas: list[dict[str, str | None]]) -> dict[str, list[list[str]]]:
    """Colunas de lista, por linha: divididas, com sinônimos trocados e cada valor na grafia
    mais comum da coluna (`Formação de Professores` e `Formação de professores` viram a mesma).
    """
    listas: dict[str, list[list[str]]] = {}
    for coluna, separadores in SEPARADORES_LISTAS.items():
        itens = [
            [SINONIMOS.get(i, i) for i in dividir(linha[coluna], separadores)] for linha in linhas
        ]
        grafias: dict[str, str] = {}
        for item, _ in Counter(i for lista in itens for i in lista).most_common():
            grafias.setdefault(item.casefold(), item)
        listas[coluna] = [
            list(dict.fromkeys(grafias[i.casefold()] for i in lista)) for lista in itens
        ]
    return listas


# --------------------------------------------------------------------------------------------
# Uma pesquisa por linha
# --------------------------------------------------------------------------------------------


def limpar_pesquisas(pesquisas: list[dict], saida_dir: Path) -> list[dict[str, Any]]:
    """Cada pesquisa no formato do `Research`, com os avisos da limpeza e os erros do modelo."""
    linhas = [{coluna: limpar(v) for coluna, v in p["valores"].items()} for p in pesquisas]
    listas = listas_unificadas(linhas)
    tipos_documento = list(dict.fromkeys(COLUNAS_LINK.values()))

    resultado: list[dict[str, Any]] = []
    nomes_usados: set[str] = set()
    # Título e ano -> primeira linha com eles, para avisar de linhas repetidas na planilha.
    primeira_linha: dict[tuple[str, str | None], str] = {}
    for i, (pesquisa, linha) in enumerate(zip(pesquisas, linhas, strict=True)):
        recursos = {r["tipo_documento"]: r for r in pesquisa["recursos"]}
        # Campos do modelo `ckan_mpb.Research`.
        research: dict[str, Any] = {}
        avisos: list[str] = []

        # Título: `_ ` de nome de arquivo vira `: `; caixa alta vira minúscula, menos siglas.
        titulo = re.sub(RE_TITULO_SUBLINHADO, TITULO_SUBLINHADO_POR, linha[COL_TITULO] or "")
        letras = [c for c in titulo if c.isalpha()]
        em_maiusculas = sum(c.isupper() for c in letras) / max(len(letras), 1)
        em_maiusculas = em_maiusculas > PROPORCAO_MAIUSCULAS
        palavras = re.split(r"(\w+)", titulo)
        for j, palavra in enumerate(palavras):
            maiuscula = palavra.isupper() and palavra not in SIGLAS
            if maiuscula and (em_maiusculas or len(palavra) >= TAMANHO_MIN_PALAVRA_MAIUSCULA):
                palavras[j] = palavra.lower()
        titulo = com_termos_proprios("".join(palavras))
        research["title"] = titulo[:1].upper() + titulo[1:]

        # Mesmo título no mesmo ano: provavelmente a linha foi copiada. Vai como outra pesquisa.
        chave = (slugify(research["title"]), linha[COL_ANO])
        origem = f"{pesquisa['aba']}:{pesquisa['linha']}"
        if chave in primeira_linha:
            avisos.append(f"{COL_TITULO}: título e ano repetidos da linha {primeira_linha[chave]}")
        primeira_linha.setdefault(chave, origem)

        # `name`: slug do título. Títulos repetidos recebem o ano e, se ainda repetir, um número.
        base = slugify(research["title"])[:SLUG_MAX_LEN].strip("-")
        nome = base
        if nome in nomes_usados and linha[COL_ANO]:
            nome = f"{base}-{linha[COL_ANO]}"
        n = 1
        while nome in nomes_usados:
            n += 1
            nome = f"{base}-{n}"
        nomes_usados.add(nome)
        research["name"] = nome

        # Tema, tipo de estudo e observatório: uma opção do schema.
        for coluna, campo, enum, apelidos in (
            (COL_TEMA, "thematic_group", ThematicGroup, APELIDOS_TEMA),
            (COL_TIPO_ESTUDO, "study_type", StudyType, {}),
            (COL_OBSERVATORIO, "observatory", Observatory, {}),
        ):
            texto = linha[coluna]
            if not texto:
                continue
            escolhidas, _ = para_opcoes(texto, enum, apelidos)
            if len(escolhidas) == 1:
                research[campo] = escolhidas[0]
            else:
                avisos.append(f"{coluna}: {texto!r} sem opção em `{campo}`")
            if MARCA_DUVIDA in texto:
                avisos.append(f"{coluna}: {texto!r} tem marca de dúvida")

        # Alavanca, etapa e recorte: várias opções do schema.
        for coluna, campo, enum, apelidos, separadores in (
            (COL_ALAVANCA, "levers", Lever, APELIDOS_ALAVANCA, SEPARADORES_ALAVANCA),
            (COL_ETAPA, "education_stages", EducationStage, APELIDOS_ETAPA, SEPARADORES_ETAPA),
            (COL_RECORTE, "scopes", Scope, {}, SEPARADORES_RECORTE),
        ):
            texto = linha[coluna]
            if not texto:
                continue
            escolhidas, sem_opcao = para_opcoes(texto, enum, apelidos, separadores)
            if escolhidas:
                research[campo] = escolhidas
            avisos.extend(f"{coluna}: {parte!r} sem opção em `{campo}`" for parte in sem_opcao)

        ano = linha[COL_ANO]
        if ano:
            if ano.isdigit():
                research["year"] = int(ano)
            else:
                avisos.append(f"{COL_ANO}: {ano!r} não é um ano")

        # Toda pesquisa vai como privada, inclusive as marcadas `Não divulgar`/`Não publicar`.
        research["private"] = PESQUISA_PRIVADA

        # `Não divulgar` (no formato do arquivo ou nas colunas de link): o arquivo é baixado e
        # publicado.
        textos = {coluna: linha[coluna] for coluna in (COL_FORMATO, *COLUNAS_LINK)}
        for tipo in tipos_documento:
            if tipo in recursos:
                textos[f"recurso `{tipo}`"] = " ".join(recursos[tipo]["links"])
        marcadas = [
            f"{coluna}: {texto!r}"
            for coluna, texto in textos.items()
            if texto and any(marca in texto.casefold() for marca in MARCAS_NAO_DIVULGAR)
        ]
        if marcadas:
            avisos.append(f"{marcadas[0]}; marcada para não divulgar, publicada com o arquivo")

        # Palavras-chave: `Não publicar` é instrução, não tag.
        palavras_chave = linha[COL_PALAVRAS_CHAVE] or ""
        if any(marca in palavras_chave.casefold() for marca in MARCAS_NAO_PUBLICAR):
            avisos.append(f"{COL_PALAVRAS_CHAVE}: {palavras_chave!r}; instrução, não palavra-chave")
            palavras_chave = ""
        tags = []
        for parte in dividir(palavras_chave, SEPARADORES_PALAVRAS_CHAVE):
            tag = re.sub(RE_TAG_CARACTERES_INVALIDOS, " ", parte)
            tag = re.sub(r"\s+", " ", tag).strip(" .-")
            # Minúsculas, menos siglas e palavras com maiúscula no meio (`AvaMEC`).
            tag = "".join(
                p if p[1:] != p[1:].lower() else p.lower() for p in re.split(r"(\w+)", tag)
            )
            tag = com_termos_proprios(tag)
            if re.fullmatch(TAG_PATTERN, tag) and tag not in tags:
                tags.append(tag)
        if tags:
            research["keywords"] = tags

        # Público, tópico, apoio e realização: listas, sem os valores digitados na coluna errada.
        for coluna, campo in (
            (COL_PUBLICO, "audience"),
            (COL_TOPICO, "topics"),
            (COL_APOIO, "support"),
            (COL_REALIZACAO, "conducted_by"),
        ):
            valores = []
            for valor in listas[coluna][i]:
                if valor in VALORES_FORA_DO_LUGAR.get(coluna, ()):
                    avisos.append(f"{coluna}: {valor!r} parece ser de outra coluna; descartado")
                else:
                    valores.append(valor)
                if MARCA_DUVIDA in valor:
                    avisos.append(f"{coluna}: {valor!r} tem marca de dúvida")
            if valores:
                research[campo] = valores

        # Objetivo: texto, com a primeira letra maiúscula.
        objetivo = linha[COL_OBJETIVO]
        if objetivo in VALORES_FORA_DO_LUGAR[COL_OBJETIVO]:
            avisos.append(f"{COL_OBJETIVO}: {objetivo!r} parece ser de outra coluna; descartado")
            objetivo = None
        if objetivo:
            research["objective"] = objetivo[:1].upper() + objetivo[1:]

        # Resumo (`summary`): `//` vira parágrafo e comentários internos (`[Danilo: ...]`) saem.
        resumo = linha[COL_RESUMO]
        if resumo:
            for comentario in re.findall(RE_COMENTARIO_INTERNO, resumo):
                avisos.append(f"{COL_RESUMO}: comentário interno removido: {comentario.strip()!r}")
            resumo = re.sub(RE_COMENTARIO_INTERNO, "", resumo)
            partes = [p.strip() for p in resumo.split(SEPARADOR_PARTES_RESUMO) if p.strip()]
            resumo = PARAGRAFO.join(p[:1].upper() + p[1:] for p in partes).rstrip(";, ")
            if resumo and resumo[-1] not in PONTUACAO_FINAL:
                resumo += "."
            if resumo:
                research["summary"] = resumo

        # Tradução: seções `Título:`, `Palavras-chave:` e `Termos e frases...:`. Texto sem seção é
        # o título alternativo, a não ser que repita o título ou o objetivo.
        traducao = linha[COL_TRADUCAO]
        if traducao:
            traducao = traducao.replace(SEPARADOR_SECOES_TRADUCAO, "\n")
            antes, *secoes = re.split(RE_SECAO_TRADUCAO, traducao)
            titulo_alternativo = antes.strip().strip(ASPAS).strip() or None
            termos: list[str] = []
            for cabecalho, corpo in zip(secoes[::2], secoes[1::2], strict=True):
                secao = slugify(cabecalho, "_")
                if secao == SECAO_TITULO:
                    titulo_alternativo = corpo.strip().strip(ASPAS).strip() or titulo_alternativo
                elif secao == SECAO_PALAVRAS_CHAVE:
                    termos += dividir(corpo, SEPARADORES_PALAVRAS_CHAVE_TRADUCAO)
                else:
                    termos += dividir(corpo, SEPARADORES_TERMOS_BUSCA)
            repetidos = {slugify(research["title"]), slugify(research.get("objective", ""))}
            if titulo_alternativo and slugify(titulo_alternativo) not in repetidos:
                research["alternative_title"] = titulo_alternativo
            termos_busca: list[str] = []
            for termo in termos:
                termo = termo.strip(ASPAS).strip()
                if termo and termo.casefold() not in {t.casefold() for t in termos_busca}:
                    termos_busca.append(termo)
            if termos_busca:
                research["search_terms"] = termos_busca

        # Colunas sem campo no schema.
        if linha[COL_OBS]:
            avisos.append(f"{COL_OBS}: {linha[COL_OBS]!r} sem campo no schema CKAN")

        # Arquivos baixados, com o caminho relativo ao YAML. O formato vem da extensão do
        # arquivo ou, sem extensão, da coluna `Formato do arquivo`.
        formato_planilha = FORMATOS_ARQUIVO.get(slugify(linha[COL_FORMATO] or "", "_"))
        arquivos = []
        links_externos = []
        tipos_link_externo = {COLUNAS_LINK[coluna] for coluna in COLUNAS_LINK_EXTERNO}
        for tipo in tipos_documento:
            recurso = recursos.get(tipo)
            if recurso is None:
                continue
            if not recurso["caminho"]:
                url = link_externo(recurso) if tipo in tipos_link_externo else None
                if url:
                    links_externos.append(
                        {"name": NOME_LINK_EXTERNO, "url": url, "document_type": str(tipo)}
                    )
                    avisos.append(
                        f"recurso `{tipo}`: não é um arquivo; publicado como link externo"
                    )
                elif recurso["status"] != DOWNLOAD_SEM_LINK:
                    avisos.append(f"recurso `{tipo}`: arquivo não baixado ({recurso['status']})")
                continue
            extensao = PurePosixPath(recurso["caminho"]).suffix.lstrip(".").lower()
            arquivo = {
                "path": recurso["caminho"],
                "document_type": str(tipo),
                "format": extensao.upper() or formato_planilha,
            }
            arquivos.append({k: v for k, v in arquivo.items() if v is not None})
        if arquivos:
            research["files"] = arquivos
        if links_externos:
            research["links"] = links_externos
        # `Relatório`, `Sumário` e `Ficha site` às vezes têm um nome de arquivo, e não um link.
        for coluna in (COL_RELATORIO, COL_SUMARIO, COL_FICHA_SITE):
            recurso = recursos.get(COLUNAS_LINK[coluna])
            if linha[coluna] and not (recurso and recurso["caminho"]):
                avisos.append(f"{coluna}: {linha[coluna]!r} não é um link; recurso não publicado")

        # Na ordem dos campos do modelo, como em `examples/research.yaml`.
        research = {campo: research[campo] for campo in Research.model_fields if campo in research}
        # Validação pelo modelo `Research`: campos obrigatórios, opções, slug, tags e arquivos.
        _, erros = validate_entry(research, saida_dir)
        resultado.append(
            {
                "aba": pesquisa["aba"],
                "linha": pesquisa["linha"],
                "research": research,
                "avisos": avisos,
                "erros": erros,
            }
        )
    return resultado


# --------------------------------------------------------------------------------------------
# Escrita do YAML
# --------------------------------------------------------------------------------------------


class _Dumper(yaml.SafeDumper):
    """Textos com quebra de linha (resumo) em bloco literal (`|`), legíveis no YAML."""


def _representar_texto(dumper: yaml.SafeDumper, texto: str) -> yaml.ScalarNode:
    estilo = "|" if "\n" in texto else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", texto, style=estilo)


_Dumper.add_representer(str, _representar_texto)


def _comentario(texto: str) -> str:
    return "# " + " ".join(texto.splitlines())


def bloco_yaml(pesquisa: dict[str, Any]) -> str:
    """A pesquisa como item da lista, depois de um comentário com a origem e os avisos.

    Uma pesquisa inválida fica comentada, com os erros: `scripts.publish` não publica nada se
    alguma entrada do arquivo é inválida.
    """
    texto = yaml.dump(
        [pesquisa["research"]],
        Dumper=_Dumper,
        allow_unicode=True,
        sort_keys=False,
        width=YAML_LARGURA,
    )
    linhas = [_comentario(f"{pesquisa['aba']}:{pesquisa['linha']}")]
    linhas += [_comentario(f"aviso: {aviso}") for aviso in pesquisa["avisos"]]
    if pesquisa["erros"]:
        linhas += [_comentario(f"INVÁLIDA, comentada: {erro}") for erro in pesquisa["erros"]]
        linhas += [f"# {linha}".rstrip() for linha in texto.splitlines()]
    else:
        linhas += texto.splitlines()
    return "\n".join(linhas) + "\n"


def escrever_yaml(caminho: Path, planilha: Path, pesquisas: list[dict[str, Any]]) -> None:
    gerado_em = datetime.now(UTC).isoformat(timespec="seconds")
    cabecalho = (
        "# Gerado por `scripts.pesquisas.planilha_para_yaml`. Corrija a planilha e gere de novo:\n"
        "# edições à mão se perdem na próxima geração.\n"
        f"# Planilha: {planilha.name}\n"
        f"# Gerado em: {gerado_em}\n"
        "#\n"
        "# Formato: `examples/research.yaml`. Os `path` de `files` são relativos a este arquivo.\n"
        "#\n"
        "# Antes de cada pesquisa: a aba e a linha de origem e os avisos da limpeza. As\n"
        "# pesquisas inválidas ficam comentadas, com os erros.\n"
        "#\n"
        f"#   uv run python -m scripts.validate {caminho}\n"
        f"#   uv run python -m scripts.publish {caminho} [--dry-run]\n"
    )
    blocos = [bloco_yaml(p) for p in pesquisas]
    if all(p["erros"] for p in pesquisas):
        blocos.append("[]\n")  # sem pesquisa válida, o arquivo continua sendo uma lista
    caminho.write_text("\n".join([cabecalho, *blocos]), encoding="utf-8")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--planilha", type=Path, default=DEFAULT_PLANILHA)
    parser.add_argument("--saida-dir", type=Path, default=DEFAULT_SAIDA_DIR)
    parser.add_argument(
        "--sem-download",
        action="store_true",
        help="não baixa os arquivos; usa os que uma execução anterior deixou em --saida-dir",
    )
    args = parser.parse_args(argv)
    load_dotenv(ENV_ARQUIVO)

    pesquisas = extrair(args.planilha)
    args.saida_dir.mkdir(parents=True, exist_ok=True)
    if args.sem_download:
        usar_arquivos_existentes(pesquisas, args.saida_dir)
    else:
        baixar_arquivos(pesquisas, args.saida_dir)

    limpas = limpar_pesquisas(pesquisas, args.saida_dir)
    caminho = args.saida_dir / YAML_NOME
    escrever_yaml(caminho, args.planilha, limpas)

    com_aviso = sum(bool(p["avisos"]) for p in limpas)
    invalidas = sum(bool(p["erros"]) for p in limpas)
    print(
        f"{len(limpas)} pesquisas ({com_aviso} com avisos, {invalidas} inválidas e comentadas)"
        f" -> {caminho}"
    )


if __name__ == "__main__":
    main()

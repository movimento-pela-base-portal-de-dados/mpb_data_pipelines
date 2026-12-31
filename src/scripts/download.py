"""Download dos arquivos das pesquisas (links diretos, Google Drive/Docs e SharePoint).

Os links do SharePoint são baixados com o Playwright: a sessão faz o login da Microsoft com
`SHAREPOINT_USER` e `SHAREPOINT_PASSWORD` do `.env` e guarda os cookies em
`.sharepoint_state.json`. Na primeira vez, instale o navegador com
`uv run playwright install chromium`.
"""

import contextlib
import os
import re
import sys
import time
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from email.message import Message
from pathlib import Path, PurePosixPath
from urllib.parse import parse_qs, quote, unquote, urlencode, urlparse

import httpx
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, sync_playwright

from .constants import (
    ARQUIVOS_SUBDIR,
    DOWNLOAD_CHUNK_BYTES,
    DOWNLOAD_ERRO,
    DOWNLOAD_MAX_BYTES,
    DOWNLOAD_NAO_E_ARQUIVO,
    DOWNLOAD_OK,
    DOWNLOAD_PULADO,
    DOWNLOAD_REQUER_AUTENTICACAO,
    DOWNLOAD_SEM_LINK,
    DOWNLOAD_TIMEOUT_SECONDS,
    ENV_ARQUIVO,
    ENV_SHAREPOINT_SENHA,
    ENV_SHAREPOINT_USUARIO,
    EXTENSOES_ACEITAS,
    GOOGLE_DOCS_EXPORT_FORMATS,
    GOOGLE_DOCS_HOST,
    GOOGLE_DRIVE_DOWNLOAD_URL,
    GOOGLE_DRIVE_HOST,
    HOSTS_AUTENTICADOS,
    NOME_ARQUIVO_PADRAO,
    RE_SHAREPOINT_PREFIXO_REDIRECIONAMENTO,
    SELETOR_EMAIL,
    SELETOR_ENVIAR,
    SELETOR_MANTER_CONECTADO,
    SELETOR_SENHA,
    SHAREPOINT_DOWNLOAD_PATH,
    SHAREPOINT_ESPERA_PAGINA,
    SHAREPOINT_ESTADO,
    SHAREPOINT_ESTADO_PERMISSAO,
    SHAREPOINT_LAYOUTS,
    SHAREPOINT_LOGIN_INTERVALO_MS,
    SHAREPOINT_LOGIN_TIMEOUT_SECONDS,
    SHAREPOINT_PARAM_CAMINHO,
    SHAREPOINT_PARAM_DOCUMENTO,
    SHAREPOINT_PARAM_DOWNLOAD,
    SHAREPOINT_PASSO_TIMEOUT_MS,
    SHAREPOINT_SITE_URL,
    USER_AGENT,
)


@dataclass
class ResultadoDownload:
    status: str
    caminho: Path | None = None
    erro: str | None = None


class NaoEArquivo(Exception):
    pass


class LoginSharePointFalhou(Exception):
    pass


def urls_de_download(url: str) -> list[str]:
    """URLs a tentar, em ordem. Links de visualização do Google viram download direto."""
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    if not host.endswith((GOOGLE_DRIVE_HOST, GOOGLE_DOCS_HOST)):
        return [url]
    query = parse_qs(parsed.query)
    match = re.search(r"/d/([\w-]+)", parsed.path)
    file_id = match.group(1) if match else (query.get("id") or [None])[0]
    if not file_id:
        return [url]
    params = {"id": file_id, "export": "download", "confirm": "t"}
    if resource_key := (query.get("resourcekey") or [None])[0]:
        params["resourcekey"] = resource_key
    urls = [f"{GOOGLE_DRIVE_DOWNLOAD_URL}?{urlencode(params)}"]
    # Arquivo nativo do Google Docs: o download direto falha e só a exportação funciona.
    kind = PurePosixPath(parsed.path).parts[1:2]
    if host.endswith(GOOGLE_DOCS_HOST) and kind and kind[0] in GOOGLE_DOCS_EXPORT_FORMATS:
        export = GOOGLE_DOCS_EXPORT_FORMATS[kind[0]]
        urls.append(f"https://{GOOGLE_DOCS_HOST}/{kind[0]}/d/{file_id}/export?format={export}")
    return urls


def url_de_download_sharepoint(link: str) -> str:
    """URL de download direto de um link do SharePoint.

    - `.../Forms/AllItems.aspx?id=<caminho do arquivo>`: `download.aspx?SourceUrl=<caminho>`;
    - `.../_layouts/15/Doc.aspx?sourcedoc={<id>}` (Office Online): `download.aspx?UniqueId=<id>`;
    - link de compartilhamento (`/:w:/s/...`): o próprio link com `download=1`.
    """
    parsed = urlparse(link)
    query = parse_qs(parsed.query)
    base = f"{parsed.scheme}://{parsed.netloc}"
    if documento := query.get(SHAREPOINT_PARAM_DOCUMENTO):
        caminho_site = re.sub(RE_SHAREPOINT_PREFIXO_REDIRECIONAMENTO, "", parsed.path)
        site = caminho_site.split(SHAREPOINT_LAYOUTS)[0]
        unique_id = documento[0].strip("{}")
        return f"{base}{site}{SHAREPOINT_DOWNLOAD_PATH}?{urlencode({'UniqueId': unique_id})}"
    if caminho := query.get(SHAREPOINT_PARAM_CAMINHO):
        # `/sites/<site>/<biblioteca>/...`: o site são os dois primeiros segmentos.
        site = "/".join(caminho[0].split("/")[:3])
        params = urlencode({"SourceUrl": caminho[0]}, quote_via=quote)
        return f"{base}{site}{SHAREPOINT_DOWNLOAD_PATH}?{params}"
    return f"{link}{'&' if parsed.query else '?'}{SHAREPOINT_PARAM_DOWNLOAD}"


def _sanitizar_nome(nome: str) -> str:
    # O SharePoint pode mandar os acentos decompostos (`i` + acento); sem o NFC, o acento
    # isolado não é `\w` e vira `_` (`Curri_culos`).
    nome = unicodedata.normalize("NFC", nome)
    nome = PurePosixPath(nome.replace("\\", "/")).name
    nome = re.sub(r"[^\w.\- ()]", "_", nome).strip(" .")
    return nome or NOME_ARQUIVO_PADRAO


def _extensao(nome: str) -> str:
    return PurePosixPath(nome).suffix.lstrip(".").lower()


def _nome_do_arquivo(headers: Mapping[str, str], url_path: str, mimetype: str) -> str:
    if disposition := headers.get("content-disposition"):
        message = Message()
        message["content-disposition"] = disposition
        if filename := message.get_filename():
            # O SharePoint manda o nome com escape de URL (`Relat%C3%B3rio.pdf`).
            return _sanitizar_nome(unquote(filename))
    nome = _sanitizar_nome(unquote(PurePosixPath(url_path).name))
    if _extensao(nome) not in EXTENSOES_ACEITAS:
        extensao = next((e for e, m in EXTENSOES_ACEITAS.items() if m == mimetype), None)
        if extensao:
            nome = f"{nome}.{extensao}"
    return nome


def _validar(headers: Mapping[str, str], url_path: str) -> str:
    """Nome do arquivo, ou `NaoEArquivo` se a resposta for uma página (login, visualizador)."""
    mimetype = headers.get("content-type", "").split(";")[0].strip().lower()
    nome = _nome_do_arquivo(headers, url_path, mimetype)
    # O formato do recurso sai da extensão do arquivo.
    if mimetype.startswith("text/html") or _extensao(nome) not in EXTENSOES_ACEITAS:
        raise NaoEArquivo(f"conteúdo {mimetype or 'desconhecido'} ({nome})")
    return nome


def _gravar(destino: Path, nome: str, chunks: Iterable[bytes]) -> ResultadoDownload:
    destino.mkdir(parents=True, exist_ok=True)
    caminho = destino / nome
    tamanho = 0
    try:
        with caminho.open("wb") as fh:
            for chunk in chunks:
                tamanho += len(chunk)
                if tamanho > DOWNLOAD_MAX_BYTES:
                    raise ValueError(f"arquivo maior que {DOWNLOAD_MAX_BYTES} bytes")
                fh.write(chunk)
    except BaseException:
        caminho.unlink(missing_ok=True)
        raise
    return ResultadoDownload(status=DOWNLOAD_OK, caminho=caminho)


def _baixar(client: httpx.Client, url: str, destino: Path) -> ResultadoDownload:
    with client.stream("GET", url) as response:
        response.raise_for_status()
        nome = _validar(response.headers, response.url.path)
        return _gravar(destino, nome, response.iter_bytes(DOWNLOAD_CHUNK_BYTES))


class SharePoint:
    """Sessão do Playwright logada no SharePoint com o usuário e a senha do `.env`.

    Abre o site, preenche o login da Microsoft e guarda os cookies em `SHAREPOINT_ESTADO`, que
    são reaproveitados nas próximas execuções. Os arquivos são baixados com esses cookies
    (`context.request`), sem abrir o visualizador do Office. O navegador roda sem janela, então
    uma conta que pede MFA não consegue entrar.
    """

    def __init__(self, usuario: str, senha: str):
        self._usuario = usuario
        self._senha = senha

    def __enter__(self) -> "SharePoint":
        self._playwright = sync_playwright().start()
        try:
            self._browser = self._playwright.chromium.launch()
            estado = SHAREPOINT_ESTADO if SHAREPOINT_ESTADO.exists() else None
            self._context = self._browser.new_context(storage_state=estado)
            self._entrar()
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_exc: object) -> None:
        if browser := getattr(self, "_browser", None):
            browser.close()
        self._playwright.stop()

    def _entrar(self) -> None:
        page = self._context.new_page()
        page.set_default_timeout(SHAREPOINT_PASSO_TIMEOUT_MS)
        # Basta o HTML: o evento `load` do SharePoint moderno pode passar de 30 s.
        page.goto(SHAREPOINT_SITE_URL, wait_until=SHAREPOINT_ESPERA_PAGINA)
        if not self._logado(page):
            page.locator(SELETOR_EMAIL).fill(self._usuario)
            page.locator(SELETOR_ENVIAR).first.click()
            page.locator(SELETOR_SENHA).fill(self._senha)
            page.locator(SELETOR_ENVIAR).first.click()
            # Até chegar ao SharePoint: responde ao "Continuar conectado?".
            prazo = time.monotonic() + SHAREPOINT_LOGIN_TIMEOUT_SECONDS
            while not self._logado(page):
                if time.monotonic() > prazo:
                    raise LoginSharePointFalhou(
                        f"login não concluído em {SHAREPOINT_LOGIN_TIMEOUT_SECONDS}s ({page.url});"
                        " a conta pode estar pedindo MFA"
                    )
                if page.locator(SELETOR_MANTER_CONECTADO).count():
                    page.locator(SELETOR_ENVIAR).first.click()
                page.wait_for_timeout(SHAREPOINT_LOGIN_INTERVALO_MS)
        self._context.storage_state(path=SHAREPOINT_ESTADO)
        SHAREPOINT_ESTADO.chmod(SHAREPOINT_ESTADO_PERMISSAO)  # só o dono lê os cookies
        page.close()

    @staticmethod
    def _logado(page: Page) -> bool:
        return page.url.startswith(SHAREPOINT_SITE_URL)

    def baixar(self, link: str, destino: Path) -> ResultadoDownload:
        url = url_de_download_sharepoint(link)
        response = self._context.request.get(url, timeout=DOWNLOAD_TIMEOUT_SECONDS * 1000)
        if not response.ok:
            return ResultadoDownload(
                status=DOWNLOAD_ERRO, erro=f"{url}: HTTP {response.status} {response.status_text}"
            )
        nome = _validar(response.headers, urlparse(response.url).path)
        return _gravar(destino, nome, [response.body()])


def baixar_arquivo(
    client: httpx.Client, sharepoint: SharePoint | None, links: list[str], destino: Path
) -> ResultadoDownload:
    """Devolve o primeiro download bem-sucedido entre os links, ou o motivo da última falha."""
    falha = ResultadoDownload(status=DOWNLOAD_SEM_LINK)
    for link in links:
        if urlparse(link).netloc.lower().endswith(HOSTS_AUTENTICADOS):
            if sharepoint is None:
                falha = ResultadoDownload(status=DOWNLOAD_REQUER_AUTENTICACAO, erro=link)
                continue
            try:
                return sharepoint.baixar(link, destino)
            except NaoEArquivo as exc:
                falha = ResultadoDownload(status=DOWNLOAD_NAO_E_ARQUIVO, erro=f"{link}: {exc}")
            except (PlaywrightError, OSError, ValueError) as exc:
                falha = ResultadoDownload(status=DOWNLOAD_ERRO, erro=f"{link}: {exc}")
            continue
        for url in urls_de_download(link):
            try:
                return _baixar(client, url, destino)
            except NaoEArquivo as exc:
                falha = ResultadoDownload(status=DOWNLOAD_NAO_E_ARQUIVO, erro=f"{url}: {exc}")
            except (httpx.HTTPError, OSError, ValueError) as exc:
                falha = ResultadoDownload(status=DOWNLOAD_ERRO, erro=f"{url}: {exc}")
    return falha


def destino_do_recurso(saida_dir: Path, pesquisa: dict, recurso: dict) -> Path:
    """`arquivos/<aba>/<linha>/<tipo_documento>/`, em `saida_dir`."""
    return (
        saida_dir
        / ARQUIVOS_SUBDIR
        / pesquisa["aba"]
        / str(pesquisa["linha"])
        / recurso["tipo_documento"]
    )


def arquivo_existente(destino: Path) -> ResultadoDownload:
    """O arquivo que a última execução baixou em `destino`.

    Um download com outro nome não apaga o arquivo anterior; vale o mais recente.
    """
    arquivos = [p for p in destino.iterdir() if p.is_file()] if destino.is_dir() else []
    if not arquivos:
        return ResultadoDownload(status=DOWNLOAD_PULADO)
    return ResultadoDownload(
        status=DOWNLOAD_OK, caminho=max(arquivos, key=lambda p: p.stat().st_mtime)
    )


def registrar_download(recurso: dict, resultado: ResultadoDownload, saida_dir: Path) -> None:
    recurso["status"] = resultado.status
    recurso["erro"] = resultado.erro
    # Relativo a `saida_dir`, onde fica o YAML.
    recurso["caminho"] = (
        resultado.caminho.relative_to(saida_dir).as_posix() if resultado.caminho else None
    )


def sessao_sharepoint(pesquisas: list[dict]) -> SharePoint | None:
    """Sessão do SharePoint, se há links para lá e credenciais no `.env`."""
    links = (link for p in pesquisas for r in p["recursos"] for link in r["links"])
    if not any(urlparse(link).netloc.lower().endswith(HOSTS_AUTENTICADOS) for link in links):
        return None
    usuario = os.environ.get(ENV_SHAREPOINT_USUARIO)
    senha = os.environ.get(ENV_SHAREPOINT_SENHA)
    if not (usuario and senha):
        print(
            f"aviso: defina {ENV_SHAREPOINT_USUARIO} e {ENV_SHAREPOINT_SENHA} no {ENV_ARQUIVO}"
            " para baixar os arquivos do SharePoint",
            file=sys.stderr,
        )
        return None
    return SharePoint(usuario, senha)


def usar_arquivos_existentes(pesquisas: list[dict], saida_dir: Path) -> None:
    """Sem baixar: usa os arquivos que uma execução anterior deixou em `saida_dir`."""
    for pesquisa in pesquisas:
        for recurso in pesquisa["recursos"]:
            if not recurso["links"]:
                registrar_download(recurso, ResultadoDownload(DOWNLOAD_SEM_LINK), saida_dir)
                continue
            resultado = arquivo_existente(destino_do_recurso(saida_dir, pesquisa, recurso))
            registrar_download(recurso, resultado, saida_dir)


def baixar_arquivos(pesquisas: list[dict], saida_dir: Path) -> None:
    client = httpx.Client(
        follow_redirects=True,
        timeout=DOWNLOAD_TIMEOUT_SECONDS,
        headers={"User-Agent": USER_AGENT},
    )
    sharepoint = sessao_sharepoint(pesquisas)
    with client, sharepoint or contextlib.nullcontext():
        for i, pesquisa in enumerate(pesquisas, start=1):
            for recurso in pesquisa["recursos"]:
                # `Não divulgar` também é baixado e publicado (toda pesquisa vai como privada).
                destino = destino_do_recurso(saida_dir, pesquisa, recurso)
                resultado = baixar_arquivo(client, sharepoint, recurso["links"], destino)
                registrar_download(recurso, resultado, saida_dir)
            status = ", ".join(
                f"{r['tipo_documento']}={r['status']}"
                for r in pesquisa["recursos"]
                if r["status"] != DOWNLOAD_SEM_LINK
            )
            origem = f"{pesquisa['aba']}:{pesquisa['linha']}"
            print(f"[{i}/{len(pesquisas)}] {origem}: {status or DOWNLOAD_SEM_LINK}")

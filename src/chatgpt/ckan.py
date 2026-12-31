"""Read the research datasets from CKAN and download their uploaded files."""

import hashlib
import json
import os
import re
import sys
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import unquote, urlparse

import httpx
from dotenv import find_dotenv, load_dotenv

from ckan_mpb.api import CKANAPI
from ckan_mpb.client import ConfigurationError
from ckan_mpb.constants import (
    ACTION_PACKAGE_SEARCH,
    ACTION_SCHEMA,
    ENV_CKAN_API_KEY,
    ENV_CKAN_URL,
    ENV_FILE,
    RESEARCH_DATASET_TYPE,
    SEARCH_PAGE_SIZE,
    SEARCH_RESEARCH_FILTER,
    USER_AGENT,
)

from .constants import (
    CACHE_INDEX,
    CHECK_FIELDS,
    DEFAULT_FILE_NAME,
    DOWNLOAD_CHUNK_BYTES,
    DOWNLOAD_TIMEOUT_SECONDS,
    MAX_FILE_BYTES,
    URL_TYPE_UPLOAD,
)


@dataclass
class Snapshot:
    """What the plugin is built from: the datasets, the schema and the downloaded files."""

    ckan_url: str
    datasets: list[dict[str, Any]]
    schema: dict[str, Any]
    # Resource id -> downloaded file. Resources left out are published as links.
    files: dict[str, Path] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


@dataclass
class Config:
    url: str
    api_key: str | None


def read_config() -> Config:
    """`CKAN_URL` and `CKAN_API_KEY`, from the environment or `.env` (the environment wins)."""
    load_dotenv(find_dotenv(ENV_FILE, usecwd=True))
    url = os.environ.get(ENV_CKAN_URL)
    if not url:
        raise ConfigurationError(f"set {ENV_CKAN_URL}")
    return Config(url.rstrip("/"), os.environ.get(ENV_CKAN_API_KEY) or None)


def fetch_datasets(api: CKANAPI, fields: str | None = None) -> list[dict[str, Any]]:
    """Every research dataset, private ones included, as `package_show` returns it.

    `fields` (`fl` of `package_search`, e.g. `name,metadata_modified`) limits what is returned.
    """
    datasets: list[dict[str, Any]] = []
    while True:
        query: dict[str, Any] = {
            "fq": SEARCH_RESEARCH_FILTER,
            "include_private": True,
            "sort": "name asc",
            "rows": SEARCH_PAGE_SIZE,
            "start": len(datasets),
        }
        if fields:
            query["fl"] = fields
        page = api.action(ACTION_PACKAGE_SEARCH, query)
        datasets += page["results"]
        if not page["results"] or len(datasets) >= page["count"]:
            return datasets


def fetch_index(config: Config, transport: httpx.BaseTransport | None = None) -> list[dict]:
    """`name` and `metadata_modified` of every research dataset, for `state.py`.

    Both `check` and the build use this query: with `fl`, CKAN returns `metadata_modified` from
    the search index, in milliseconds (`...T17:44:39.436Z`), while the full datasets carry
    microseconds (`...T17:44:39.436635`), so the two cannot be compared.
    """
    api = CKANAPI(config.url, config.api_key, transport)
    try:
        return fetch_datasets(api, CHECK_FIELDS)
    finally:
        api.close()


def fetch_schema(api: CKANAPI) -> dict[str, Any]:
    return api.action(ACTION_SCHEMA, {"type": RESEARCH_DATASET_TYPE})


def uploaded_resources(
    datasets: list[dict[str, Any]],
) -> Iterator[tuple[dict[str, Any], dict[str, Any]]]:
    """`(dataset, resource)` of every resource whose file was uploaded to CKAN."""
    for dataset in datasets:
        for resource in dataset.get("resources", []):
            if resource.get("url_type") == URL_TYPE_UPLOAD and resource.get("url"):
                yield dataset, resource


def file_name(url: str) -> str:
    """Name of the file in a CKAN upload URL (`.../download/<name>`), safe as a path segment."""
    name = unquote(PurePosixPath(urlparse(url).path).name)
    name = unicodedata.normalize("NFC", name).strip()
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", name)
    return name or DEFAULT_FILE_NAME


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(DOWNLOAD_CHUNK_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _version(resource: dict[str, Any]) -> str:
    """Changes when the file of the resource changes."""
    return resource.get("last_modified") or resource.get("metadata_modified") or ""


class Downloader:
    """Download uploaded files into `cache_dir`, reusing the ones that did not change.

    The API key is sent only to the CKAN host: a resource URL that points elsewhere is not
    downloaded, and httpx drops the `Authorization` header when a redirect leaves the host.
    """

    def __init__(
        self,
        config: Config,
        cache_dir: Path,
        transport: httpx.BaseTransport | None = None,
    ):
        self.host = urlparse(config.url).netloc
        self.cache_dir = cache_dir
        self.index_path = cache_dir / CACHE_INDEX
        self.index: dict[str, dict[str, str]] = (
            json.loads(self.index_path.read_text(encoding="utf-8"))
            if self.index_path.exists()
            else {}
        )
        headers = {"User-Agent": USER_AGENT}
        if config.api_key:
            headers["Authorization"] = config.api_key
        self._http = httpx.Client(
            headers=headers,
            timeout=DOWNLOAD_TIMEOUT_SECONDS,
            follow_redirects=True,
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.index_path.write_text(
            json.dumps(self.index, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    def __enter__(self) -> "Downloader":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def cached(self, resource: dict[str, Any]) -> Path | None:
        entry = self.index.get(resource["id"])
        if entry is None or entry["version"] != _version(resource):
            return None
        path = self.cache_dir / entry["path"]
        return path if path.exists() else None

    def download(self, resource: dict[str, Any]) -> Path:
        """The file of the resource, from the cache or from CKAN. Raises `ValueError` or
        `httpx.HTTPError` when it cannot be downloaded."""
        if (path := self.cached(resource)) is not None:
            return path
        url = resource["url"]
        if urlparse(url).netloc != self.host:
            raise ValueError(f"not on the CKAN host {self.host}: {url}")
        relative = Path(resource["id"]) / file_name(url)
        path = self.cache_dir / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_name(path.name + ".part")
        size = 0
        with self._http.stream("GET", url) as response:
            response.raise_for_status()
            with partial.open("wb") as fh:
                for chunk in response.iter_bytes(DOWNLOAD_CHUNK_BYTES):
                    size += len(chunk)
                    if size > MAX_FILE_BYTES:
                        raise ValueError(f"larger than {MAX_FILE_BYTES} bytes")
                    fh.write(chunk)
        partial.replace(path)
        self.index[resource["id"]] = {"version": _version(resource), "path": relative.as_posix()}
        return path


def take_snapshot(
    output_cache: Path,
    config: Config | None = None,
    transport: httpx.BaseTransport | None = None,
) -> Snapshot:
    """Read the datasets and the schema from CKAN and download every uploaded file."""
    config = config or read_config()
    api = CKANAPI(config.url, config.api_key, transport)
    try:
        datasets = fetch_datasets(api)
        schema = fetch_schema(api)
    finally:
        api.close()
    snapshot = Snapshot(config.url, datasets, schema)
    resources = list(uploaded_resources(datasets))
    with Downloader(config, output_cache, transport) as downloader:
        for i, (dataset, resource) in enumerate(resources, start=1):
            label = f"{dataset['name']}/{resource.get('name') or resource['id']}"
            try:
                snapshot.files[resource["id"]] = downloader.download(resource)
                status = "ok"
            except (ValueError, httpx.HTTPError) as exc:
                snapshot.warnings.append(f"{label}: not downloaded ({exc}); published as a link")
                status = f"error: {exc}"
            print(f"[{i}/{len(resources)}] {label}: {status}", file=sys.stderr, flush=True)
    return snapshot

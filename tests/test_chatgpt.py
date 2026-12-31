import copy
import json
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from chatgpt import __main__ as cli
from chatgpt import constants
from chatgpt.build import build_plugin
from chatgpt.ckan import Config, fetch_index, take_snapshot
from chatgpt.package import PackageError, check_tree, write_zip
from chatgpt.state import State, compare
from tests.constants import API_KEY, CKAN_URL, SCHEMA_FILE

NOW = datetime(2026, 1, 5, 9, 30)
SKILL = Path(constants.SKILLS_DIR, constants.SKILL_NAME)
REFERENCES = SKILL / constants.REFERENCES_DIR


def _upload(resource_id: str, name: str, file: str, **extra: Any) -> dict[str, Any]:
    return {
        "id": resource_id,
        "name": name,
        "url": f"{CKAN_URL}/dataset/x/resource/{resource_id}/download/{file}",
        "url_type": "upload",
        "format": "PDF",
        "tipo_documento": "documento",
        "last_modified": "2026-01-01T00:00:00",
        **extra,
    }


DATASETS: list[dict[str, Any]] = [
    {
        "name": "guia-bncc",
        "title": "Guia da BNCC",
        "metadata_modified": "2026-01-01T10:00:00",
        "tema": "implementacao_bncc",
        "alavanca": '["curriculo", "formacao_docente"]',  # multiple_select as a JSON string
        "etapa": ["ensino_medio"],
        "ano": 2024,
        "notes": "Resumo do guia.",
        "license_title": "Creative Commons Attribution",
        "tags": [{"name": "BNCC"}],
        "resources": [
            _upload("r1", "Documento", "guia.pdf"),
            _upload("r2", "Relatório", "relatorio.pdf", tipo_documento="relatorio"),
            {"id": "r3", "name": "Vídeo", "url": "https://youtube.com/watch?v=1", "url_type": ""},
        ],
    },
    {
        "name": "analise-curriculo",
        "title": "Análise de currículo",
        "metadata_modified": "2026-01-01T11:00:00",
        "ano": 2022,
        "tags": [],
        # Same content as `guia-bncc` (r1): copied once.
        "resources": [_upload("r4", "Documento", "guia-copia.pdf")],
    },
]
FILES = {"r1": b"%PDF guia", "r2": b"%PDF relatorio", "r4": b"%PDF guia"}


class FakeCKAN:
    def __init__(self, datasets: list[dict[str, Any]] | None = None):
        self.datasets: list[dict[str, Any]] = copy.deepcopy(
            DATASETS if datasets is None else datasets
        )
        self.schema = yaml.safe_load(SCHEMA_FILE.read_text(encoding="utf-8"))
        self.downloads: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/package_search"):
            body = json.loads(request.content)
            results = self.datasets[body["start"] : body["start"] + body["rows"]]
            result = {"count": len(self.datasets), "results": results}
        elif path.endswith("/scheming_dataset_schema_show"):
            result = self.schema
        elif "/download/" in path:
            self.downloads.append(request)
            return httpx.Response(200, content=FILES[path.split("/")[4]])
        else:
            return httpx.Response(404, json={"success": False, "error": {}})
        return httpx.Response(200, json={"success": True, "result": result})


@pytest.fixture
def ckan() -> FakeCKAN:
    return FakeCKAN()


def _build(tmp_path: Path, ckan: FakeCKAN, version: str = "1.0.0"):
    config = Config(CKAN_URL, API_KEY)
    snapshot = take_snapshot(tmp_path / "cache", config, httpx.MockTransport(ckan))
    return build_plugin(snapshot, tmp_path / "plugin", version, NOW)


def test_builds_the_plugin_tree(tmp_path: Path, ckan: FakeCKAN) -> None:
    build = _build(tmp_path, ckan)
    plugin = build.plugin_dir

    manifest = json.loads((plugin / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["name"] == constants.PLUGIN_NAME
    assert manifest["version"] == "1.0.0"
    assert manifest["skills"] == "./skills/"

    skill = (plugin / SKILL / "SKILL.md").read_text(encoding="utf-8")
    front = yaml.safe_load(skill.split("---")[1])
    assert front["name"] == constants.SKILL_NAME
    assert 0 < len(front["description"]) <= 1024
    assert "2 pesquisas" in skill and "05/01/2026" in skill and "$" not in skill

    readme = (plugin / REFERENCES / "pesquisas/guia-bncc/README.md").read_text(encoding="utf-8")
    assert "# Guia da BNCC" in readme
    assert "- Grupo temático: Implementação da BNCC" in readme
    assert "- Alavanca: Currículo; Formação Docente" in readme
    assert "- Etapa de ensino: Ensino Médio" in readme
    assert "- Licença: Creative Commons Attribution" in readme
    assert "## Resumo\n\nResumo do guia." in readme
    assert f"Página no CKAN: {CKAN_URL}/pesquisa/guia-bncc" in readme
    assert "(Relatório · PDF): arquivo `references/pesquisas/guia-bncc/arquivos/relatorio.pdf`" in (
        readme
    )
    assert "link externo https://youtube.com/watch?v=1" in readme

    catalog = (plugin / REFERENCES / "catalogo.md").read_text(encoding="utf-8")
    assert catalog.index("## Implementação da BNCC") < catalog.index("## Sem grupo temático")
    assert "- Metadados: `references/pesquisas/analise-curriculo/README.md`" in catalog


def test_duplicate_file_is_copied_once(tmp_path: Path, ckan: FakeCKAN) -> None:
    build = _build(tmp_path, ckan)

    # Research is written in name order, so the copy stays with `analise-curriculo`.
    copy_path = "references/pesquisas/analise-curriculo/arquivos/guia-copia.pdf"
    assert (build.files, build.duplicates) == (2, 1)
    assert not (build.plugin_dir / REFERENCES / "pesquisas/guia-bncc/arquivos/guia.pdf").exists()
    readme = (build.plugin_dir / REFERENCES / "pesquisas/guia-bncc/README.md").read_text(
        encoding="utf-8"
    )
    assert f"(Documento · PDF): arquivo `{copy_path}`" in readme
    catalog = json.loads((build.plugin_dir / REFERENCES / "catalogo.json").read_text())
    by_name = {item["identificador"]: item for item in catalog}
    assert by_name["guia-bncc"]["recursos"][0]["arquivo"] == copy_path


def test_downloads_send_the_key_and_use_the_cache(tmp_path: Path, ckan: FakeCKAN) -> None:
    _build(tmp_path, ckan)
    assert len(ckan.downloads) == 3
    assert all(r.headers["Authorization"] == API_KEY for r in ckan.downloads)

    _build(tmp_path, ckan)
    assert len(ckan.downloads) == 3  # nothing changed in CKAN

    ckan.datasets[0]["resources"][0]["last_modified"] = "2026-02-01T00:00:00"
    _build(tmp_path, ckan)
    assert len(ckan.downloads) == 4


def test_file_on_another_host_is_published_as_link(tmp_path: Path) -> None:
    resource = _upload("r9", "Documento", "x.pdf", url="https://other.test/download/x.pdf")
    ckan = FakeCKAN([{"name": "externo", "title": "Externo", "resources": [resource]}])

    build = _build(tmp_path, ckan)

    assert ckan.downloads == []  # the API key never leaves the CKAN host
    assert build.warnings and "not on the CKAN host" in build.warnings[0]
    readme = (build.plugin_dir / REFERENCES / "pesquisas/externo/README.md").read_text()
    assert "link externo https://other.test/download/x.pdf" in readme


def test_zip_has_the_plugin_at_the_root(tmp_path: Path, ckan: FakeCKAN) -> None:
    build = _build(tmp_path, ckan)
    zip_path = tmp_path / "plugin.zip"

    write_zip(build.plugin_dir, zip_path)

    names = zipfile.ZipFile(zip_path).namelist()
    assert "plugin.json" in names
    assert "skills/pesquisas/SKILL.md" in names
    assert "skills/pesquisas/references/pesquisas/guia-bncc/arquivos/relatorio.pdf" in names


def test_package_limits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    plugin = tmp_path / "plugin"
    (plugin / "a").mkdir(parents=True)
    (plugin / "a" / "Big.pdf").write_bytes(b"x" * 20)
    (plugin / "a" / "big.pdf").write_bytes(b"x")
    monkeypatch.setattr("chatgpt.package.MAX_FILE_BYTES", 10)

    problems = check_tree(plugin)

    assert any("larger than 10 bytes" in p for p in problems)
    assert any("same name as" in p for p in problems)
    with pytest.raises(PackageError):
        write_zip(plugin, tmp_path / "plugin.zip")


@pytest.mark.parametrize(
    ("now", "expected"),
    [(datetime(2026, 1, 5, 9, 30), "2026.105.930"), (datetime(2026, 12, 30, 0, 0), "2026.1230.0")],
)
def test_default_version_is_semver(now: datetime, expected: str) -> None:
    assert cli.default_version(now) == expected


def test_compare_finds_new_edited_and_removed_research() -> None:
    previous = State.of(DATASETS)
    datasets = copy.deepcopy(DATASETS)
    datasets[0]["metadata_modified"] = "2026-02-01T00:00:00"  # guia-bncc edited
    del datasets[1]  # analise-curriculo removed
    datasets.append({"name": "nova", "metadata_modified": "2026-02-02T00:00:00"})

    changes = compare(previous, datasets)

    assert (changes.added, changes.edited, changes.removed) == (["nova"], ["guia-bncc"], 1)
    assert changes.changed
    assert changes.summary() == "1 new, 1 edited, 1 removed"


def test_compare_without_changes_or_previous_state() -> None:
    assert not compare(State.of(DATASETS), copy.deepcopy(DATASETS)).changed
    assert compare(None, DATASETS).summary() == "no previous build"


def test_generator_change_requires_a_new_build(monkeypatch: pytest.MonkeyPatch) -> None:
    previous = State.of(DATASETS)
    monkeypatch.setattr("chatgpt.state.generator_hash", lambda: "other")

    changes = compare(previous, DATASETS)

    assert changes.generator and changes.changed


def test_state_round_trip_does_not_store_names(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    State.of(DATASETS).save(path)

    assert "guia-bncc" not in path.read_text()
    loaded = State.load(path)
    assert loaded is not None and loaded.fingerprint == State.of(DATASETS).fingerprint


def _check(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, datasets: list[dict[str, Any]], *args: str
) -> str:
    output = tmp_path / "github_output"
    output.write_text("")
    monkeypatch.setenv(constants.ENV_GITHUB_OUTPUT, str(output))
    monkeypatch.setattr(cli, "read_config", lambda: Config(CKAN_URL, API_KEY))
    monkeypatch.setattr(cli, "fetch_index", lambda config: datasets)
    cli.main(["check", "--output-dir", str(tmp_path), *args])
    return output.read_text()


def test_check_sets_github_outputs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    State.of(DATASETS).save(tmp_path / constants.STATE_FILE)
    assert _check(monkeypatch, tmp_path, DATASETS) == "changed=false\nsummary=no changes\n"

    datasets = [*copy.deepcopy(DATASETS), {"name": "nova", "metadata_modified": "x"}]
    outputs = _check(monkeypatch, tmp_path, datasets, "--no-names")

    assert outputs == "changed=true\nsummary=1 new, 0 edited, 0 removed\n"
    assert "nova" not in capsys.readouterr().out


def test_build_saves_the_state(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, ckan: FakeCKAN
) -> None:
    config = Config(CKAN_URL, API_KEY)
    transport = httpx.MockTransport(ckan)
    monkeypatch.setattr(cli, "take_snapshot", lambda cache: take_snapshot(cache, config, transport))
    monkeypatch.setattr(cli, "read_config", lambda: config)
    monkeypatch.setattr(cli, "fetch_index", lambda config: fetch_index(config, transport))

    cli.main(["--output-dir", str(tmp_path), "--version", "1.2.3"])

    assert (tmp_path / "mpb-pesquisas-1.2.3.zip").exists()
    saved = State.load(tmp_path / constants.STATE_FILE)
    assert saved is not None and not compare(saved, ckan.datasets).changed

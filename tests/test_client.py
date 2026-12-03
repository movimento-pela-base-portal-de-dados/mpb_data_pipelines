import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from ckan_mpb import (
    CKAN_MPB,
    ConfigurationError,
    File,
    License,
    Link,
    Research,
    ResearchAlreadyExistsError,
    ResearchNotFoundError,
    ResourceUploadError,
    SchemaMismatchError,
)
from tests.constants import API_KEY, CKAN_URL, OWNER_ORG, SCHEMA_FILE


class FakeCKAN:
    """Fake CKAN action API that keeps datasets in memory and records the calls it receives."""

    def __init__(self, existing: set[str] | None = None, schema: dict[str, Any] | None = None):
        # Datasets by id. `existing` names are seeded as active datasets without resources.
        self.datasets: dict[str, dict[str, Any]] = {}
        for name in existing or set():
            self.add({"name": name, "owner_org": OWNER_ORG, "private": False})
        self.schema = schema or yaml.safe_load(SCHEMA_FILE.read_text(encoding="utf-8"))
        self.fail_resource = False
        # Action and body: decoded JSON or, for an upload, the raw multipart form.
        self.calls: list[tuple[str, Any]] = []
        self.requests: list[httpx.Request] = []

    def add(self, dataset: dict[str, Any]) -> dict[str, Any]:
        dataset_id = "dataset-id" if not self.datasets else f"dataset-id-{len(self.datasets)}"
        dataset = {"id": dataset_id, "state": "active", "resources": [], **dataset}
        self.datasets[dataset_id] = dataset
        return dataset

    def find(self, key: str) -> dict[str, Any] | None:
        # Like CKAN, an active dataset wins over a deleted one with the same name.
        matches = [d for d in self.datasets.values() if key in (d["id"], d["name"])]
        return next((d for d in matches if d["state"] == "active"), next(iter(matches), None))

    def __call__(self, request: httpx.Request) -> httpx.Response:
        action = request.url.path.rsplit("/", 1)[-1]
        if request.headers["content-type"].startswith("multipart/"):
            body: Any = request.read()
        else:
            body = json.loads(request.content or b"{}")
        self.calls.append((action, body))
        self.requests.append(request)
        return httpx.Response(200, json=self.respond(action, body))

    def respond(self, action: str, body: Any) -> dict[str, Any]:
        if action == "scheming_dataset_schema_show":
            return ok(self.schema)
        if action == "license_list":
            return ok([{"id": license.value} for license in License])
        if action in ("resource_create", "resource_update") and self.fail_resource:
            return error("Validation Error")
        if action == "package_create":
            return ok(self.add(body))
        if action == "resource_create":
            # Uploads are multipart; the tests only create resources on "dataset-id".
            dataset = self.datasets["dataset-id"]
            resource = {"id": f"resource-{len(dataset['resources'])}", "name": "resource"}
            if isinstance(body, dict):
                resource.update(body)
            dataset["resources"].append(resource)
            return ok(resource)
        if action == "resource_update":
            return ok(body if isinstance(body, dict) else {"id": "resource-id"})
        if action == "package_search":
            # Sorted by name, without deleted datasets, paginated by `rows` and `start`.
            names = sorted(d["name"] for d in self.datasets.values() if d["state"] == "active")
            page = names[body["start"] : body["start"] + body["rows"]]
            return ok({"count": len(names), "results": [{"name": name} for name in page]})
        dataset = self.find(body["id"])
        if dataset is None:
            return error("Not Found Error")
        if action == "package_show":
            return ok(dataset)
        if action == "package_update":
            dataset.clear()
            dataset.update({"state": "active", **body, "resources": list(body["resources"])})
            return ok(dataset)
        if action == "package_delete":
            dataset["state"] = "deleted"
            return ok(None)
        return error("Not Found Error")

    def actions(self) -> list[str]:
        return [action for action, _ in self.calls]


def ok(result: Any) -> dict[str, Any]:
    return {"success": True, "result": result}


def error(kind: str) -> dict[str, Any]:
    return {"success": False, "error": {"__type": kind, "message": kind}}


def client(fake: FakeCKAN) -> CKAN_MPB:
    return CKAN_MPB(CKAN_URL, API_KEY, OWNER_ORG, transport=httpx.MockTransport(fake))


@pytest.fixture
def research(tmp_path: Path) -> Research:
    pdf = tmp_path / "report.pdf"
    pdf.write_bytes(b"%PDF")
    return Research(
        name="new-research",
        title="New research",
        keywords=["BNCC"],
        files=[File(pdf, name="Relatório")],
        links=[Link(url="https://example.org/doc.pdf", name="Documento")],
    )


def test_create_research(research: Research) -> None:
    fake = FakeCKAN()
    with client(fake) as ckan_mpb:
        ckan_mpb.create_research(research)

    assert fake.actions() == [
        "scheming_dataset_schema_show",
        "license_list",
        "package_show",
        "package_create",
        "resource_create",
        "resource_create",
        "package_show",
    ]
    assert fake.requests[0].headers["Authorization"] == API_KEY
    created = fake.calls[3][1]
    assert created["owner_org"] == OWNER_ORG
    assert created["name"] == "new-research"
    assert "files" not in created
    upload = fake.calls[4][1]
    assert b'name="upload"; filename="report.pdf"' in upload
    assert b"%PDF" in upload
    assert fake.calls[5][1] == {
        "name": "Documento",
        "url": "https://example.org/doc.pdf",
        "tipo_documento": "documento",
        "package_id": "dataset-id",
    }


def test_does_not_overwrite_existing_research(research: Research) -> None:
    fake = FakeCKAN(existing={"new-research"})
    with client(fake) as ckan_mpb, pytest.raises(ResearchAlreadyExistsError):
        ckan_mpb.create_research(research)
    assert "package_create" not in fake.actions()


def test_schema_mismatch_blocks_writes(research: Research) -> None:
    schema = yaml.safe_load(SCHEMA_FILE.read_text(encoding="utf-8"))
    schema["dataset_fields"].append({"field_name": "novo_campo"})
    fake = FakeCKAN(schema=schema)
    with client(fake) as ckan_mpb, pytest.raises(SchemaMismatchError, match="novo_campo"):
        ckan_mpb.create_research(research)
    assert fake.actions() == ["scheming_dataset_schema_show", "license_list"]


def test_schema_is_checked_once(research: Research) -> None:
    fake = FakeCKAN()
    with client(fake) as ckan_mpb:
        ckan_mpb.create_research(research)
        ckan_mpb.create_research(research.model_copy(update={"name": "other-research"}))
    assert fake.actions().count("scheming_dataset_schema_show") == 1


def test_failed_resource_is_reported(research: Research) -> None:
    fake = FakeCKAN()
    fake.fail_resource = True
    with client(fake) as ckan_mpb, pytest.raises(ResourceUploadError, match="was created"):
        ckan_mpb.create_research(research)


def existing_research(fake: FakeCKAN, private: bool = True) -> dict[str, Any]:
    return fake.add(
        {
            "name": "new-research",
            "title": "Old title",
            "owner_org": "other-org",
            "private": private,
            "ano": 2020,
            # A `tema` group, linked by mpb-ckan, and a group created by the team in the portal.
            "groups": [
                {"id": "group-1", "name": "implementacao_bncc", "title": "Implementação da BNCC"},
                {"id": "group-2", "name": "destaques", "title": "Destaques"},
            ],
            "resources": [
                {"id": "res-report", "name": "Relatório", "url": "report.pdf"},
                {"id": "res-old", "name": "Old", "url": "https://example.org/old.pdf"},
            ],
        }
    )


def test_update_research(research: Research) -> None:
    fake = FakeCKAN()
    existing_research(fake)
    with client(fake) as ckan_mpb:
        updated = ckan_mpb.update_research(research)

    assert fake.actions() == [
        "scheming_dataset_schema_show",
        "license_list",
        "package_show",
        "package_update",
        "resource_update",
        "resource_create",
        "package_show",
    ]
    sent = fake.calls[3][1]
    assert sent["id"] == "dataset-id"
    assert sent["title"] == "New research"
    # Fields left empty in `research` are cleared.
    assert "ano" not in sent
    # The organization and, since `private` was not passed, the visibility are kept.
    assert sent["owner_org"] == "other-org"
    assert sent["private"] is True
    # The current resources and groups are sent back, or `package_update` would remove them.
    assert [r["id"] for r in sent["resources"]] == ["res-report", "res-old"]
    assert sent["groups"] == [{"name": "implementacao_bncc"}, {"name": "destaques"}]
    # "Relatório" exists: the file replaces it. "Documento" is new.
    upload = fake.calls[4][1]
    assert b'name="id"\r\n\r\nres-report' in upload
    assert b"%PDF" in upload
    assert fake.calls[5][1]["name"] == "Documento"
    assert updated["title"] == "New research"


def test_update_research_can_change_private(research: Research) -> None:
    fake = FakeCKAN()
    existing_research(fake, private=True)
    with client(fake) as ckan_mpb:
        ckan_mpb.update_research(research.model_copy(update={"private": False}))
    assert fake.calls[3][1]["private"] is False


def test_update_missing_research(research: Research) -> None:
    fake = FakeCKAN()
    with client(fake) as ckan_mpb, pytest.raises(ResearchNotFoundError):
        ckan_mpb.update_research(research)
    assert "package_update" not in fake.actions()


def test_failed_resource_on_update(research: Research) -> None:
    fake = FakeCKAN()
    existing_research(fake)
    fake.fail_resource = True
    with client(fake) as ckan_mpb, pytest.raises(ResourceUploadError, match="was updated"):
        ckan_mpb.update_research(research)


def test_delete_research() -> None:
    fake = FakeCKAN(existing={"new-research"})
    with client(fake) as ckan_mpb:
        ckan_mpb.delete_research("new-research")
        assert fake.calls[-1] == ("package_delete", {"id": "dataset-id"})
        # A deleted dataset counts as not existing.
        assert not ckan_mpb.research_exists("new-research")
        with pytest.raises(ResearchNotFoundError):
            ckan_mpb.delete_research("new-research")


def test_create_after_delete(research: Research) -> None:
    fake = FakeCKAN(existing={"new-research"})
    with client(fake) as ckan_mpb:
        ckan_mpb.delete_research("new-research")
        ckan_mpb.create_research(research.model_copy(update={"files": [], "links": []}))
    assert "package_create" in fake.actions()


def test_get_research() -> None:
    fake = FakeCKAN()
    existing_research(fake)
    fake.datasets["dataset-id"]["tags"] = [{"name": "BNCC"}]
    with client(fake) as ckan_mpb:
        research = ckan_mpb.get_research("new-research")
        assert ckan_mpb.get_research("missing") is None
    assert research is not None
    assert (research.name, research.title, research.year) == ("new-research", "Old title", 2020)
    assert research.keywords == ["BNCC"]
    assert research.private is True
    assert research.files == [] and research.links == []


def test_get_research_change_and_update() -> None:
    fake = FakeCKAN()
    existing_research(fake, private=True)
    fake.datasets["dataset-id"]["tags"] = [{"name": "BNCC"}]
    with client(fake) as ckan_mpb:
        research = ckan_mpb.get_research("new-research")
        assert research is not None
        research.year = 2025
        ckan_mpb.update_research(research)

    sent = next(body for action, body in fake.calls if action == "package_update")
    assert (sent["ano"], sent["title"], sent["private"]) == (2025, "Old title", True)
    # No resources were loaded, so none is sent again.
    assert "resource_update" not in fake.actions()
    assert [r["id"] for r in sent["resources"]] == ["res-report", "res-old"]


def test_list_research(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("ckan_mpb.client.SEARCH_PAGE_SIZE", 2)
    fake = FakeCKAN(existing={"c-research", "a-research", "b-research", "d-research"})
    with client(fake) as ckan_mpb:
        ckan_mpb.delete_research("d-research")
        names = ckan_mpb.list_research()
    assert names == ["a-research", "b-research", "c-research"]
    searches = [body for action, body in fake.calls if action == "package_search"]
    assert [body["start"] for body in searches] == [0, 2]
    assert all(body["include_private"] for body in searches)


def test_settings_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CKAN_URL", CKAN_URL)
    monkeypatch.setenv("CKAN_OWNER_ORG", OWNER_ORG)
    with CKAN_MPB() as ckan_mpb:
        assert ckan_mpb.url == CKAN_URL
        assert ckan_mpb.owner_org == OWNER_ORG


def test_missing_url(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("CKAN_URL", raising=False)
    # Run where there is no `.env` to load.
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ConfigurationError):
        CKAN_MPB()

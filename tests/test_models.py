from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from ckan_mpb import (
    DocumentType,
    EducationStage,
    File,
    Link,
    Research,
    ThematicGroup,
)
from tests.constants import EXAMPLE_FILE


@pytest.fixture
def entry() -> dict[str, Any]:
    return yaml.safe_load(EXAMPLE_FILE.read_text(encoding="utf-8"))[0]


def test_example_is_valid(entry: dict[str, Any]) -> None:
    research = Research.model_validate(entry)
    assert research.thematic_group is ThematicGroup.IMPLEMENTACAO_BNCC


def test_build_with_enums(tmp_path: Path) -> None:
    pdf = tmp_path / "report.pdf"
    pdf.write_bytes(b"%PDF")
    research = Research(
        name="my-research",
        title="My research",
        keywords=["BNCC", "currículo"],
        thematic_group=ThematicGroup.CONTEUDOS_COMPETENCIAS,
        education_stages=[EducationStage.ENSINO_MEDIO],
        files=[File(pdf, document_type=DocumentType.RELATORIO)],
    )
    assert research.to_ckan() == {
        "type": "pesquisa",
        "name": "my-research",
        "title": "My research",
        "tag_string": "BNCC,currículo",
        "tema": "conteudos_competencias",
        "etapa": ["ensino_medio"],
        "private": False,
    }
    assert research.files[0].to_ckan() == {"name": "report.pdf", "tipo_documento": "relatorio"}


@pytest.mark.parametrize(
    ("field", "value", "location"),
    [
        ("title", "", "title"),
        ("keywords", [], "keywords"),
        ("keywords", ["BNCC", "x"], "keywords.1"),
        ("keywords", ["BNCC", "BNCC"], "keywords"),
        ("thematic_group", "Implementação da BNCC", "thematic_group"),
        ("lever", "Currículo", "lever"),
        ("education_stages", ["ensino_superior"], "education_stages.0"),
        ("education_stages", "ensino_medio", "education_stages"),
        ("scopes", ["brasil", "brasil"], "scopes"),
        ("year", "two thousand", "year"),
        ("name", "My Research", "name"),
        ("license", "cc0", "license"),
        ("private", "maybe", "private"),
        ("thematic_groups", "implementacao_bncc", "thematic_groups"),
    ],
)
def test_invalid_field(entry: dict[str, Any], field: str, value: Any, location: str) -> None:
    entry[field] = value
    with pytest.raises(ValidationError) as exc:
        Research.model_validate(entry)
    assert location in {".".join(map(str, e["loc"])) for e in exc.value.errors()}


@pytest.mark.parametrize("field", ["name", "title", "keywords"])
def test_required_field(entry: dict[str, Any], field: str) -> None:
    del entry[field]
    with pytest.raises(ValidationError):
        Research.model_validate(entry)


def test_optional_fields_can_be_left_out() -> None:
    research = Research(name="minimal", title="Minimal", keywords=["BNCC"])
    assert research.to_ckan() == {
        "type": "pesquisa",
        "name": "minimal",
        "title": "Minimal",
        "tag_string": "BNCC",
        "private": False,
    }


def test_file_must_exist(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        File(tmp_path / "missing.pdf")


def test_link_needs_a_valid_url() -> None:
    with pytest.raises(ValidationError):
        Link(url="not a url", name="Documento")


def test_resource_names_must_be_unique(tmp_path: Path) -> None:
    pdf = tmp_path / "doc.pdf"
    pdf.write_bytes(b"%PDF")
    with pytest.raises(ValidationError, match="repeated values"):
        Research(
            name="dup",
            title="Dup",
            keywords=["BNCC"],
            files=[File(pdf, name="Documento")],
            links=[Link(url="https://example.org", name="Documento")],
        )


def test_from_ckan_round_trip(entry: dict[str, Any]) -> None:
    research = Research.model_validate(entry)
    payload = research.to_ckan()
    # `package_show` returns tags as objects, numbers in text fields as strings, and extra
    # fields that are not in the model.
    dataset = {
        **payload,
        "id": "dataset-id",
        "ano": str(payload["ano"]),
        "tags": [{"name": tag} for tag in research.keywords],
        "resources": [{"name": "Documento", "url": "https://example.org/doc.pdf"}],
        "state": "active",
    }
    del dataset["tag_string"]

    loaded = Research.from_ckan(dataset)
    assert loaded.to_ckan() == payload
    assert loaded.files == [] and loaded.links == []


def test_from_ckan_without_tags_is_invalid() -> None:
    with pytest.raises(ValidationError, match="keywords"):
        Research.from_ckan({"name": "no-tags", "title": "No tags", "tags": []})


def test_assignment_is_validated(entry: dict[str, Any]) -> None:
    research = Research.model_validate(entry)
    research.year = 2025
    assert research.year == 2025
    with pytest.raises(ValidationError, match="thematic_group"):
        research.thematic_group = "Implementação"  # type: ignore[assignment]

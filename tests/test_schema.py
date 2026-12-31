import copy
from typing import Any

import pytest
import yaml

from ckan_mpb import License, compare_schema
from tests.constants import SCHEMA_FILE


@pytest.fixture
def schema() -> dict[str, Any]:
    return yaml.safe_load(SCHEMA_FILE.read_text(encoding="utf-8"))


def field(schema: dict[str, Any], name: str) -> dict[str, Any]:
    return next(f for f in schema["dataset_fields"] if f["field_name"] == name)


def test_model_matches_the_mpb_ckan_schema(schema: dict[str, Any]) -> None:
    assert compare_schema(schema, [license.value for license in License]) == []


def test_new_choice_in_ckan(schema: dict[str, Any]) -> None:
    field(schema, "tema")["choices"].append({"value": "novo_tema", "label": "Novo tema"})
    assert compare_schema(schema) == ["tema: choices ['novo_tema'] are missing from ThematicGroup"]


def test_choice_removed_from_ckan(schema: dict[str, Any]) -> None:
    choices = field(schema, "alavanca")["choices"]
    choices[:] = [c for c in choices if c["value"] != "material_didatico"]
    assert compare_schema(schema) == [
        "alavanca: Lever has values ['material_didatico'] that CKAN does not accept"
    ]


def test_new_field_in_ckan(schema: dict[str, Any]) -> None:
    schema["dataset_fields"].append({"field_name": "novo_campo", "label": "Novo"})
    assert compare_schema(schema) == ["CKAN field 'novo_campo' is missing from Research"]


def test_field_removed_from_ckan(schema: dict[str, Any]) -> None:
    schema["dataset_fields"] = [f for f in schema["dataset_fields"] if f["field_name"] != "ano"]
    assert compare_schema(schema) == ["Research field 'ano' does not exist in CKAN"]


def test_field_becomes_required_in_ckan(schema: dict[str, Any]) -> None:
    field(schema, "tema")["required"] = True
    assert compare_schema(schema) == ["CKAN field 'tema' is required but optional in Research"]


def test_licenses(schema: dict[str, Any]) -> None:
    licenses = [license.value for license in License if license is not License.CC_BY_4_0]
    assert compare_schema(copy.deepcopy(schema), [*licenses, "cc0"]) == [
        "license_id: choices ['cc0'] are missing from License",
        "license_id: License has values ['cc-by-4.0'] that CKAN does not accept",
    ]

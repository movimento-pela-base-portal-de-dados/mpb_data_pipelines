"""Check that the `Research` model matches the `pesquisa` schema of a CKAN instance."""

from collections.abc import Iterable
from enum import StrEnum

from .constants import CLIENT_FIELDS, CORE_FIELDS, RESEARCH_DATASET_TYPE
from .models import DATASET_FIELD_ENUMS, RESOURCE_FIELD_ENUMS, File, License, Link, Research


class SchemaMismatchError(Exception):
    """The model and the CKAN schema disagree; update `ckan_mpb.models`."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("the model does not match the CKAN schema:\n- " + "\n- ".join(problems))


def _ckan_names(model: type[Research] | type[File] | type[Link]) -> set[str]:
    return {field.serialization_alias or name for name, field in model.model_fields.items()}


def _compare_choices(label: str, field: dict, enum: type[StrEnum]) -> list[str]:
    schema_values = {str(choice["value"]) for choice in field.get("choices") or []}
    model_values = {member.value for member in enum}
    problems = []
    if missing := sorted(schema_values - model_values):
        problems.append(f"{label}: choices {missing} are missing from {enum.__name__}")
    if extra := sorted(model_values - schema_values):
        problems.append(f"{label}: {enum.__name__} has values {extra} that CKAN does not accept")
    return problems


def compare_schema(schema: dict, licenses: Iterable[str] | None = None) -> list[str]:
    """Differences between the model and a scheming schema (`scheming_dataset_schema_show` or
    the `pesquisa.yaml` file). With `licenses` (ids from `license_list`), also checks `License`.
    """
    problems: list[str] = []
    if schema.get("dataset_type") != RESEARCH_DATASET_TYPE:
        problems.append(f"dataset_type is {schema.get('dataset_type')!r}, not 'pesquisa'")

    dataset_fields = {field["field_name"]: field for field in schema.get("dataset_fields", [])}
    model_fields = _ckan_names(Research) - {"files", "links"}
    for name in sorted(set(dataset_fields) - model_fields - set(CLIENT_FIELDS)):
        problems.append(f"CKAN field {name!r} is missing from Research")
    for name in sorted(model_fields - set(dataset_fields) - set(CORE_FIELDS)):
        problems.append(f"Research field {name!r} does not exist in CKAN")

    required = {name for name, field in Research.model_fields.items() if field.is_required()}
    required_ckan = {Research.model_fields[name].serialization_alias or name for name in required}
    for name, field in sorted(dataset_fields.items()):
        if field.get("required") and name not in required_ckan:
            problems.append(f"CKAN field {name!r} is required but optional in Research")

    for name, enum in DATASET_FIELD_ENUMS.items():
        if name in dataset_fields:
            problems.extend(_compare_choices(name, dataset_fields[name], enum))

    resource_fields = {field["field_name"]: field for field in schema.get("resource_fields", [])}
    resource_names = _ckan_names(File) | _ckan_names(Link)
    for name, enum in RESOURCE_FIELD_ENUMS.items():
        if name not in resource_fields:
            problems.append(f"CKAN resource field {name!r} does not exist")
        else:
            problems.extend(_compare_choices(f"resource {name}", resource_fields[name], enum))
    for name in sorted(set(resource_fields) - resource_names - set(RESOURCE_FIELD_ENUMS)):
        problems.append(f"CKAN resource field {name!r} is missing from File/Link")

    if licenses is not None:
        problems.extend(
            _compare_choices("license_id", {"choices": [{"value": v} for v in licenses]}, License)
        )
    return problems

"""Typed model of a research (`pesquisa`) dataset and its resources.

Every field mirrors a field of the `pesquisa` scheming schema in mpb-ckan; the CKAN field name is
the field's `serialization_alias`. Fields with choices in the schema are enums, so an invalid
value fails when the object is built. `ckan_mpb.schema.compare_schema` checks that the model and
the enums still match the schema the CKAN instance runs.
"""

from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    FilePath,
    HttpUrl,
    StringConstraints,
    field_validator,
    model_validator,
)

from .constants import NAME_PATTERN, RESEARCH_DATASET_TYPE, TAG_PATTERN, TAG_SEPARATOR

# --------------------------------------------------------------------------------------------
# Choices of the schema. Member values are the CKAN `value`s; member names repeat them in
# upper case so they can be matched against the schema.
# --------------------------------------------------------------------------------------------


class ThematicGroup(StrEnum):
    """`tema` (Grupo temático)."""

    CONTEUDOS_COMPETENCIAS = "conteudos_competencias"
    IMPLEMENTACAO_BNCC = "implementacao_bncc"
    REVISAO_POLITICA_CURRICULAR = "revisao_politica_curricular"
    POLITICAS_EDUCACIONAIS = "politicas_educacionais"
    ENSINO_APRENDIZAGEM = "ensino_aprendizagem"


class Lever(StrEnum):
    """`alavanca` (Alavanca)."""

    AVALIACAO = "avaliacao"
    CURRICULO = "curriculo"
    FORMACAO_DOCENTE = "formacao_docente"
    MATERIAL_DIDATICO = "material_didatico"


class EducationStage(StrEnum):
    """`etapa` (Etapa de ensino)."""

    EDUCACAO_INFANTIL = "educacao_infantil"
    ENSINO_FUNDAMENTAL = "ensino_fundamental"
    ENSINO_MEDIO = "ensino_medio"
    EJA = "eja"
    ENSINO_SUPERIOR = "ensino_superior"


class StudyType(StrEnum):
    """`tipo_estudo` (Tipo de estudo)."""

    ANALISE = "analise"
    ARTIGO = "artigo"
    BENCHMARKING = "benchmarking"
    BOA_PRATICA = "boa_pratica"
    CURSO = "curso"
    ESTUDO_DE_CASO = "estudo_de_caso"
    GUIA = "guia"
    PESQUISA = "pesquisa"
    RECOMENDACOES = "recomendacoes"
    TRADUCAO = "traducao"


class Observatory(StrEnum):
    """`observatorio` (Observatório)."""

    SIM = "sim"
    NAO = "nao"
    SITE_MPB = "site_mpb"


class Scope(StrEnum):
    """`recorte` (Recorte)."""

    BRASIL = "brasil"
    ESTADUAL = "estadual"
    MUNICIPAL = "municipal"


class DocumentType(StrEnum):
    """`tipo_documento` of a resource (Tipo de documento)."""

    DOCUMENTO = "documento"
    RELATORIO = "relatorio"
    SUMARIO_EXECUTIVO = "sumario_executivo"
    FICHA_SITE = "ficha_site"


class License(StrEnum):
    """`license_id`: licenses registered in mpb-ckan (`ckanext/mpb/licenses.json`)."""

    CC_BY_4_0 = "cc-by-4.0"
    CC_BY_SA_4_0 = "cc-by-sa-4.0"
    CC_BY_ND_4_0 = "cc-by-nd-4.0"
    CC_BY_NC_4_0 = "cc-by-nc-4.0"
    CC_BY_NC_SA_4_0 = "cc-by-nc-sa-4.0"
    CC_BY_NC_ND_4_0 = "cc-by-nc-nd-4.0"
    TODOS_OS_DIREITOS_RESERVADOS = "todos-os-direitos-reservados"


# CKAN field -> enum of its choices, for the schema check.
DATASET_FIELD_ENUMS: dict[str, type[StrEnum]] = {
    "tema": ThematicGroup,
    "alavanca": Lever,
    "etapa": EducationStage,
    "tipo_estudo": StudyType,
    "observatorio": Observatory,
    "recorte": Scope,
}
RESOURCE_FIELD_ENUMS: dict[str, type[StrEnum]] = {"tipo_documento": DocumentType}

# --------------------------------------------------------------------------------------------
# Models
# --------------------------------------------------------------------------------------------

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Tag = Annotated[str, StringConstraints(strip_whitespace=True, pattern=TAG_PATTERN)]


class _Model(BaseModel):
    # `extra="forbid"` turns a misspelled field into an error instead of dropping it, and
    # `validate_assignment` checks values set after the object is built (`research.year = 2025`).
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


def _unique(values: list[Any]) -> list[Any]:
    if repeated := sorted({str(v) for v in values if values.count(v) > 1}):
        raise ValueError(f"repeated values: {repeated}")
    return values


class File(_Model):
    """A local file uploaded as a resource. `name` defaults to the file name."""

    path: FilePath
    name: Text | None = None
    document_type: DocumentType = DocumentType.DOCUMENTO
    format: Text | None = None

    def __init__(self, path: str | Path | None = None, /, **data: Any):
        if path is not None:
            data["path"] = path
        super().__init__(**data)

    @property
    def resource_name(self) -> str:
        return self.name or self.path.name

    def to_ckan(self) -> dict[str, str]:
        resource = {"name": self.resource_name, "tipo_documento": self.document_type.value}
        if self.format:
            resource["format"] = self.format
        return resource


class Link(_Model):
    """A resource that points to a URL instead of an uploaded file."""

    url: HttpUrl
    name: Text
    document_type: DocumentType = DocumentType.DOCUMENTO
    format: Text | None = None

    @property
    def resource_name(self) -> str:
        return self.name

    def to_ckan(self) -> dict[str, str]:
        resource = {
            "name": self.name,
            "url": str(self.url),
            "tipo_documento": self.document_type.value,
        }
        if self.format:
            resource["format"] = self.format
        return resource


class Research(_Model):
    """A `pesquisa` dataset. `name` is the slug in the dataset URL (`/pesquisa/<name>`)."""

    name: str = Field(pattern=NAME_PATTERN, serialization_alias="name")
    title: Text = Field(serialization_alias="title")
    keywords: list[Tag] = Field([], serialization_alias="tag_string")
    thematic_group: ThematicGroup | None = Field(None, serialization_alias="tema")
    levers: list[Lever] = Field([], serialization_alias="alavanca")
    education_stages: list[EducationStage] = Field([], serialization_alias="etapa")
    study_type: StudyType | None = Field(None, serialization_alias="tipo_estudo")
    year: int | None = Field(None, serialization_alias="ano")
    observatory: Observatory | None = Field(None, serialization_alias="observatorio")
    audience: list[Text] = Field([], serialization_alias="publico")
    topics: list[Text] = Field([], serialization_alias="topico")
    objective: Text | None = Field(None, serialization_alias="objetivo")
    support: list[Text] = Field([], serialization_alias="apoio")
    conducted_by: list[Text] = Field([], serialization_alias="realizacao")
    scopes: list[Scope] = Field([], serialization_alias="recorte")
    summary: Text | None = Field(None, serialization_alias="notes")
    alternative_title: Text | None = Field(None, serialization_alias="titulo_alternativo")
    search_terms: list[Text] = Field([], serialization_alias="termos_busca")
    license: License | None = Field(None, serialization_alias="license_id")
    private: bool = Field(False, serialization_alias="private")
    files: list[File] = []
    links: list[Link] = []

    @field_validator(
        "keywords",
        "levers",
        "education_stages",
        "audience",
        "topics",
        "support",
        "conducted_by",
        "scopes",
        "search_terms",
    )
    @classmethod
    def _no_repeated_values(cls, values: list[Any]) -> list[Any]:
        return _unique(values)

    @model_validator(mode="after")
    def _unique_resource_names(self) -> "Research":
        # The resource name identifies the resource in CKAN.
        _unique([r.resource_name for r in [*self.files, *self.links]])
        return self

    @classmethod
    def from_ckan(cls, dataset: dict[str, Any]) -> "Research":
        """Build from a dataset as `package_show` returns it.

        Resources are not loaded (`files` and `links` stay empty), since uploaded files are not
        local. Raises `pydantic.ValidationError` if the dataset does not satisfy the model.
        """
        data: dict[str, Any] = {}
        for field, info in cls.model_fields.items():
            value = dataset.get(info.serialization_alias or field)
            if value not in (None, "", []):
                data[field] = value
        # CKAN returns the tags as objects in `tags`, not as `tag_string`.
        data["keywords"] = [tag["name"] for tag in dataset.get("tags", [])]
        return cls.model_validate(data)

    def to_ckan(self) -> dict[str, Any]:
        """Payload for `package_create`, without the resources and `owner_org`."""
        dataset = self.model_dump(
            mode="json", by_alias=True, exclude_none=True, exclude={"files", "links"}
        )
        dataset = {key: value for key, value in dataset.items() if value != []}
        if self.keywords:
            dataset["tag_string"] = TAG_SEPARATOR.join(self.keywords)
        return {"type": RESEARCH_DATASET_TYPE, **dataset}

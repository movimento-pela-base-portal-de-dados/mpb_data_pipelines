"""Client to publish research (`pesquisa`) datasets in the MPB CKAN.

from ckan_mpb import CKAN_MPB, File, Research, ThematicGroup

research = Research(
    name="my-research",
    title="My research",
    keywords=["BNCC"],
    thematic_group=ThematicGroup.IMPLEMENTACAO_BNCC,
    files=[File("path/to/file.pdf")],
)
with CKAN_MPB() as ckan_mpb:
    ckan_mpb.create_research(research)
    research = ckan_mpb.get_research("my-research")
    research.year = 2025
    ckan_mpb.update_research(research)
    print(ckan_mpb.list_research())
    ckan_mpb.delete_research("my-research")
"""

from .api import CKANAPIError
from .client import (
    CKAN_MPB,
    ConfigurationError,
    ResearchAlreadyExistsError,
    ResearchNotFoundError,
    ResourceUploadError,
)
from .models import (
    DocumentType,
    EducationStage,
    File,
    Lever,
    License,
    Link,
    Observatory,
    Research,
    Scope,
    StudyType,
    ThematicGroup,
)
from .schema import SchemaMismatchError, compare_schema

__all__ = [
    "CKAN_MPB",
    "CKANAPIError",
    "ConfigurationError",
    "DocumentType",
    "EducationStage",
    "File",
    "Lever",
    "License",
    "Link",
    "Observatory",
    "Research",
    "ResearchAlreadyExistsError",
    "ResearchNotFoundError",
    "ResourceUploadError",
    "SchemaMismatchError",
    "Scope",
    "StudyType",
    "ThematicGroup",
    "compare_schema",
]

"""Constants of the tests."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Copy of mpb-ckan's `src/ckanext-mpb/ckanext/mpb/schemas/pesquisa.yaml`.
SCHEMA_FILE = ROOT / "tests" / "fixtures" / "pesquisa.yaml"
EXAMPLE_FILE = ROOT / "examples" / "research.yaml"

CKAN_URL = "http://ckan.test"
API_KEY = "secret-token"
OWNER_ORG = "movimento-pela-base"

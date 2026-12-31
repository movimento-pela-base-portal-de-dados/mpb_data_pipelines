"""Constants of the chatgpt package (CKAN snapshot -> ChatGPT plugin ZIP)."""

from pathlib import Path

# --------------------------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------------------------

# Receives the plugin tree, the ZIP and the download cache.
DEFAULT_OUTPUT_DIR = Path("output/chatgpt")
PLUGIN_SUBDIR = "plugin"  # rebuilt on every run
CACHE_SUBDIR = "cache"  # downloaded files, reused between runs
CACHE_INDEX = "index.json"
ZIP_NAME = "{name}-{version}.zip"
# State of the last build, compared by `check` (see `state.py`).
STATE_FILE = "state.json"
STATE_VERSION = 1
# Files of this package whose change requires a new plugin.
GENERATOR_FILES = ("*.py", "templates/*")
# Set by GitHub Actions: `check` writes its step outputs (`changed`, `summary`) there.
ENV_GITHUB_OUTPUT = "GITHUB_OUTPUT"
CHECK_COMMAND = "check"
# `check` needs only these fields of each dataset.
CHECK_FIELDS = "name,metadata_modified"

# --------------------------------------------------------------------------------------------
# CKAN
# --------------------------------------------------------------------------------------------

RESEARCH_PAGE_PATH = "/pesquisa/{name}"
# `url_type` of a resource whose file was uploaded to CKAN; other resources are external links.
URL_TYPE_UPLOAD = "upload"
DOWNLOAD_TIMEOUT_SECONDS = 120.0
DOWNLOAD_CHUNK_BYTES = 1024 * 1024
# Fields of the scheming schema that are not shown as metadata lines.
HIDDEN_FIELDS = frozenset({"name", "title", "owner_org", "tag_string", "license_id"})
# Markdown fields rendered as sections instead of one line.
TEXT_FIELDS = ("notes", "objetivo")
DEFAULT_FILE_NAME = "arquivo"

# --------------------------------------------------------------------------------------------
# Plugin (https://developers.openai.com/plugins/build/plugins)
# --------------------------------------------------------------------------------------------

PLUGIN_SCHEMA_URL = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
# Must stay the same between versions: ChatGPT rejects a new version with another name.
PLUGIN_NAME = "mpb-pesquisas"
PLUGIN_DESCRIPTION = (
    "Consulta as pesquisas do portal de dados do Movimento pela Base: metadados, resumos e "
    "documentos (PDF, DOCX, PPTX e XLSX)."
)
PLUGIN_AUTHOR = "Movimento pela Base"
PLUGIN_KEYWORDS = ("pesquisas", "educação", "BNCC", "currículo", "Movimento pela Base")
PLUGIN_MANIFEST = "plugin.json"
SKILLS_DIR = "skills"
SKILL_NAME = "pesquisas"
SKILL_FILE = "SKILL.md"
SKILL_TEMPLATE = Path(__file__).parent / "templates" / SKILL_FILE
REFERENCES_DIR = "references"
CATALOG_MD = "catalogo.md"
CATALOG_JSON = "catalogo.json"
RESEARCH_DIR = "pesquisas"
RESEARCH_README = "README.md"
FILES_DIR = "arquivos"
NO_THEME = "Sem grupo temático"
# A new version must have a different `version`; `YYYY.MMDD.HHMM` changes every minute.
VERSION_FORMAT = "{now:%Y}.{monthday}.{hourminute}"
SEMVER_PATTERN = r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$"

# --------------------------------------------------------------------------------------------
# Package limits
# --------------------------------------------------------------------------------------------

# Maximum ZIP size shown by the ChatGPT plugin upload screen (the public directory allows only
# 100 MB: https://developers.openai.com/plugins/deploy/submission-errors).
MAX_ZIP_BYTES = 780 * 1000 * 1000
WARN_ZIP_BYTES = 700 * 1000 * 1000
# Documented package limits.
MAX_FILE_BYTES = 100 * 1024 * 1024
MAX_ENTRIES = 5000
MAX_PATH_DEPTH = 20

# Deflate level of the ZIP (0-9). 9 is the smallest and the slowest; most of the package is
# PDF, DOCX and PPTX, which are already compressed, so the gain over the default (6) is small.
ZIP_COMPRESS_LEVEL = 9

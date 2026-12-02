"""Constants of the ckan_mpb package."""

# --------------------------------------------------------------------------------------------
# Configuration (environment variables, also read from `.env`)
# --------------------------------------------------------------------------------------------

ENV_CKAN_URL = "CKAN_URL"
ENV_CKAN_API_KEY = "CKAN_API_KEY"
ENV_CKAN_OWNER_ORG = "CKAN_OWNER_ORG"
ENV_FILE = ".env"

# --------------------------------------------------------------------------------------------
# CKAN action API
# --------------------------------------------------------------------------------------------

API_PATH = "/api/3/action/"
TIMEOUT_SECONDS = 120.0
USER_AGENT = "mpb-data-pipelines/0.1"

# `__type` of the error CKAN returns when a dataset does not exist.
NOT_FOUND_ERROR = "Not Found Error"

# Form field that carries the file in `resource_create`.
UPLOAD_FIELD = "upload"

ACTION_SCHEMA = "scheming_dataset_schema_show"
ACTION_LICENSES = "license_list"
ACTION_PACKAGE_SHOW = "package_show"
ACTION_PACKAGE_SEARCH = "package_search"
ACTION_PACKAGE_CREATE = "package_create"
ACTION_PACKAGE_UPDATE = "package_update"
ACTION_PACKAGE_DELETE = "package_delete"
ACTION_RESOURCE_CREATE = "resource_create"
ACTION_RESOURCE_UPDATE = "resource_update"

# `package_search` page size (CKAN default for `ckan.search.rows_max`) and the Solr filter of
# the `pesquisa` datasets.
SEARCH_PAGE_SIZE = 1000
SEARCH_RESEARCH_FILTER = "+type:pesquisa"

# `state` of a dataset after `package_delete`: it goes to the trash, and its name can be reused.
DELETED_STATE = "deleted"

# --------------------------------------------------------------------------------------------
# `pesquisa` dataset type (mpb-ckan: src/ckanext-mpb/ckanext/mpb/schemas/pesquisa.yaml)
# --------------------------------------------------------------------------------------------

RESEARCH_DATASET_TYPE = "pesquisa"

# CKAN rules for the dataset `name` (the slug in its URL) and for each tag.
NAME_PATTERN = r"^[a-z0-9_-]{2,100}$"
TAG_PATTERN = r"^[\w \-.]{2,100}$"
TAG_SEPARATOR = ","

# Schema fields filled by the client instead of the `Research` model.
CLIENT_FIELDS = ("owner_org",)
# Core CKAN fields sent by the model that are not in the scheming schema.
CORE_FIELDS = ("type", "private")

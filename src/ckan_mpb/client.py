"""High-level client to publish research (`pesquisa`) datasets in the MPB CKAN."""

import os
from typing import Any

import httpx
from dotenv import find_dotenv, load_dotenv

from .api import CKANAPI, CKANAPIError
from .constants import (
    ACTION_LICENSES,
    ACTION_PACKAGE_CREATE,
    ACTION_PACKAGE_DELETE,
    ACTION_PACKAGE_SEARCH,
    ACTION_PACKAGE_SHOW,
    ACTION_PACKAGE_UPDATE,
    ACTION_RESOURCE_CREATE,
    ACTION_RESOURCE_UPDATE,
    ACTION_SCHEMA,
    DELETED_STATE,
    ENV_CKAN_API_KEY,
    ENV_CKAN_OWNER_ORG,
    ENV_CKAN_URL,
    ENV_FILE,
    RESEARCH_DATASET_TYPE,
    SEARCH_PAGE_SIZE,
    SEARCH_RESEARCH_FILTER,
)
from .models import File, Link, Research
from .schema import SchemaMismatchError, compare_schema


class ConfigurationError(Exception):
    """A required setting (URL, API key or organization) is missing."""


class ResearchAlreadyExistsError(Exception):
    def __init__(self, name: str):
        self.name = name
        super().__init__(f"research {name!r} already exists in CKAN; it was not changed")


class ResearchNotFoundError(Exception):
    def __init__(self, name: str):
        self.name = name
        super().__init__(f"research {name!r} does not exist in CKAN")


class ResourceUploadError(Exception):
    """The dataset was written, but a resource failed.

    The dataset exists now, so `create_research` would raise `ResearchAlreadyExistsError`:
    send the resources with `update_research` and the same `Research`.
    """

    def __init__(self, name: str, resource: str, cause: Exception, action: str = "created"):
        self.name = name
        self.resource = resource
        self.action = action
        super().__init__(
            f"research {name!r} was {action}, but resource {resource!r} failed: {cause}. "
            "Call `update_research` with the same research to send its resources again."
        )


class CKAN_MPB:
    """Client for the MPB CKAN.

    Arguments left out are read from `CKAN_URL`, `CKAN_API_KEY` and `CKAN_OWNER_ORG`, in the
    environment or in a `.env` file (the environment wins). `owner_org` is the organization that
    receives new datasets.

    Before the first write, the client checks that the `Research` model matches the schema the
    CKAN instance runs and raises `SchemaMismatchError` if it does not.

    Deleted datasets (in the CKAN trash) count as not existing.
    """

    def __init__(
        self,
        url: str | None = None,
        api_key: str | None = None,
        owner_org: str | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
    ):
        load_dotenv(find_dotenv(ENV_FILE, usecwd=True))
        self.url = url or os.environ.get(ENV_CKAN_URL)
        if not self.url:
            raise ConfigurationError(f"pass `url` or set {ENV_CKAN_URL}")
        self.owner_org = owner_org or os.environ.get(ENV_CKAN_OWNER_ORG) or None
        self._api = CKANAPI(self.url, api_key or os.environ.get(ENV_CKAN_API_KEY), transport)
        self._schema_checked = False

    def __enter__(self) -> "CKAN_MPB":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._api.close()

    def schema_problems(self) -> list[str]:
        """Differences between the `Research` model and the schema of this CKAN instance."""
        schema = self._api.action(ACTION_SCHEMA, {"type": RESEARCH_DATASET_TYPE})
        licenses = [license["id"] for license in self._api.action(ACTION_LICENSES)]
        return compare_schema(schema, licenses)

    def check_schema(self) -> None:
        """Raise `SchemaMismatchError` if the model does not match the CKAN schema."""
        if not self._schema_checked:
            if problems := self.schema_problems():
                raise SchemaMismatchError(problems)
            self._schema_checked = True

    def list_research(self) -> list[str]:
        """Names of every research dataset, private ones included, in alphabetical order."""
        names: list[str] = []
        while True:
            page = self._api.action(
                ACTION_PACKAGE_SEARCH,
                {
                    "fq": SEARCH_RESEARCH_FILTER,
                    "include_private": True,
                    "fl": "name",
                    "sort": "name asc",
                    "rows": SEARCH_PAGE_SIZE,
                    "start": len(names),
                },
            )
            names += [dataset["name"] for dataset in page["results"]]
            if not page["results"] or len(names) >= page["count"]:
                return names

    def get_research(self, name: str) -> Research | None:
        """The dataset as a `Research`, or `None` if it does not exist or was deleted.

        Resources are not loaded, so `files` and `links` are empty; `update_research` keeps the
        resources it does not receive. Raises `pydantic.ValidationError` if the metadata in CKAN
        does not satisfy the model (for example, a dataset without tags).
        """
        dataset = self._get_dataset(name)
        return None if dataset is None else Research.from_ckan(dataset)

    def research_exists(self, name: str) -> bool:
        return self._get_dataset(name) is not None

    def _get_dataset(self, name: str) -> dict[str, Any] | None:
        """The dataset as CKAN returns it, or `None` if it does not exist or was deleted."""
        try:
            dataset = self._api.action(ACTION_PACKAGE_SHOW, {"id": name})
        except CKANAPIError as exc:
            if exc.not_found:
                return None
            raise
        return None if dataset.get("state") == DELETED_STATE else dataset

    def create_research(self, research: Research) -> dict[str, Any]:
        """Create the dataset and upload its resources; return the dataset from CKAN.

        Never overwrites: raises `ResearchAlreadyExistsError` if a dataset with the same name
        exists. If a resource fails after the dataset is created, raises `ResourceUploadError`.
        """
        if not self.owner_org:
            raise ConfigurationError(f"pass `owner_org` or set {ENV_CKAN_OWNER_ORG}")
        self.check_schema()
        if self.research_exists(research.name):
            raise ResearchAlreadyExistsError(research.name)

        dataset = self._api.action(
            ACTION_PACKAGE_CREATE, {**research.to_ckan(), "owner_org": self.owner_org}
        )
        for resource in [*research.files, *research.links]:
            self._send_resource(research.name, dataset["id"], resource, None, "created")
        return self._api.action(ACTION_PACKAGE_SHOW, {"id": dataset["id"]})

    def update_research(self, research: Research) -> dict[str, Any]:
        """Replace the metadata of an existing dataset; return the dataset from CKAN.

        The dataset is found by `research.name`; raises `ResearchNotFoundError` if it does not
        exist. Every metadata field takes the value in `research`, so a field left empty is
        cleared in CKAN. Some values are kept as they are in CKAN: the organization, the groups
        (categories) and `private` when it was not passed to `Research` (so a private dataset
        never turns public by omission).

        To change a few fields, read the dataset with `get_research`, change them and pass it here.

        Resources are matched by name: a file or link whose name already exists in the dataset
        replaces that resource, a new name creates one, and resources left out are kept. If a
        resource fails after the metadata is updated, raises `ResourceUploadError`.
        """
        self.check_schema()
        current = self._get_dataset(research.name)
        if current is None:
            raise ResearchNotFoundError(research.name)

        dataset = {
            **research.to_ckan(),
            "id": current["id"],
            "owner_org": current["owner_org"],
            # `package_update` deletes the resources it does not receive. Without `groups`, it
            # also removes the dataset from every group the token user can read (all of them
            # for a sysadmin); the `tema` groups come back from mpb-ckan, other groups do not.
            "resources": current["resources"],
            "groups": [{"name": group["name"]} for group in current.get("groups", [])],
        }
        if "private" not in research.model_fields_set:
            dataset["private"] = current["private"]
        self._api.action(ACTION_PACKAGE_UPDATE, dataset)

        resource_ids = {}
        for resource in current["resources"]:
            resource_ids.setdefault(resource["name"], resource["id"])
        for resource in [*research.files, *research.links]:
            resource_id = resource_ids.get(resource.resource_name)
            self._send_resource(research.name, current["id"], resource, resource_id, "updated")
        return self._api.action(ACTION_PACKAGE_SHOW, {"id": current["id"]})

    def delete_research(self, name: str) -> None:
        """Delete the dataset; raises `ResearchNotFoundError` if it does not exist.

        CKAN moves the dataset to the trash: it disappears from the portal and its name can be
        used again by `create_research`, but only a sysadmin can purge it for good.
        """
        current = self._get_dataset(name)
        if current is None:
            raise ResearchNotFoundError(name)
        self._api.action(ACTION_PACKAGE_DELETE, {"id": current["id"]})

    def _send_resource(
        self,
        research_name: str,
        dataset_id: str,
        resource: File | Link,
        resource_id: str | None,
        action: str,
    ) -> None:
        """Create the resource, or replace resource `resource_id` if given."""
        if resource_id is None:
            name, data = ACTION_RESOURCE_CREATE, {**resource.to_ckan(), "package_id": dataset_id}
        else:
            name, data = ACTION_RESOURCE_UPDATE, {**resource.to_ckan(), "id": resource_id}
        upload = resource.path if isinstance(resource, File) else None
        try:
            self._api.action(name, data, upload)
        except (CKANAPIError, httpx.HTTPError, OSError) as exc:
            raise ResourceUploadError(research_name, resource.resource_name, exc, action) from exc

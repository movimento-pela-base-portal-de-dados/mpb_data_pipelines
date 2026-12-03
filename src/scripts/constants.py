"""Constants of the scripts."""

# Keys of the input file (the `Research` field names).
KEY_NAME = "name"
KEY_FILES = "files"
KEY_PATH = "path"

# Printed by `publish` when a dataset was created but a resource failed: running `publish` again
# would only report that the dataset already exists.
RESOURCE_RETRY_HINT = (
    "  The research was created without all its resources, and running publish again will "
    "report that it already exists. Send the resources with `CKAN_MPB.update_research` (see "
    "the README) or through the portal."
)

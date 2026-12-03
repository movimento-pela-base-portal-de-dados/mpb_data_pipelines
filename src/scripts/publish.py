"""Validate and create in CKAN the research datasets of a file.

Usage:

    uv run python -m scripts.publish FILE [--dry-run]

Reads `CKAN_URL`, `CKAN_API_KEY` and `CKAN_OWNER_ORG` from the environment or `.env`.

Every entry is validated, and the model is checked against the CKAN schema, before anything is
sent: if something fails, nothing is published. Datasets are only created, never changed: an
entry whose `name` already exists in CKAN is reported as an error and left as it is.

`--dry-run` validates, checks which datasets already exist and prints the payloads, without
publishing.
"""

import argparse
import json
import sys
from pathlib import Path

import httpx

from ckan_mpb import (
    CKAN_MPB,
    CKANAPIError,
    ConfigurationError,
    ResearchAlreadyExistsError,
    ResourceUploadError,
    SchemaMismatchError,
)

from .common import build_research, label, print_errors, read_entries
from .constants import RESOURCE_RETRY_HINT


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("file", type=Path)
    parser.add_argument("--dry-run", action="store_true", help="validate and show, no publishing")
    args = parser.parse_args(argv)

    entries = read_entries(args.file)
    research, errors = build_research(entries, args.file.parent)
    if errors:
        print_errors(entries, errors)
        print(f"{len(errors)} invalid; nothing was published")
        sys.exit(1)

    try:
        client = CKAN_MPB()
    except ConfigurationError as exc:
        parser.exit(1, f"{exc}\n")
    with client:
        try:
            client.check_schema()
        except SchemaMismatchError as exc:
            parser.exit(1, f"{exc}\nnothing was published\n")
        except (CKANAPIError, httpx.HTTPError) as exc:
            parser.exit(1, f"could not read the CKAN schema: {exc}\n")

        if args.dry_run:
            for i, item in enumerate(research, start=1):
                exists = client.research_exists(item.name)
                print(f"{label(i, entries[i - 1])}: {'ALREADY EXISTS' if exists else 'new'}")
                print(json.dumps(item.to_ckan(), ensure_ascii=False, indent=2))
            print(f"{len(research)} valid; nothing was published (--dry-run)")
            return

        failures = 0
        for i, item in enumerate(research, start=1):
            try:
                created = client.create_research(item)
                print(
                    f"{label(i, entries[i - 1])}: created ({len(created['resources'])} resources)"
                )
            except ResourceUploadError as exc:
                failures += 1
                print(f"{label(i, entries[i - 1])}: ERROR {exc}", file=sys.stderr)
                print(RESOURCE_RETRY_HINT, file=sys.stderr)
            except (
                ResearchAlreadyExistsError,
                ConfigurationError,
                CKANAPIError,
                httpx.HTTPError,
            ) as exc:
                failures += 1
                print(f"{label(i, entries[i - 1])}: ERROR {exc}", file=sys.stderr)

    print(f"{len(research) - failures} created, {failures} failed")
    if failures:
        sys.exit(1)


if __name__ == "__main__":
    main()

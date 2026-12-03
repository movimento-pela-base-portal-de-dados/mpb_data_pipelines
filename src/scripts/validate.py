"""Validate a file of research datasets without publishing anything.

Usage:

    uv run python -m scripts.validate FILE [--schema SCHEMA.yaml]

`FILE` is YAML or JSON with one research or a list of them, using the `Research` field names
(see `examples/research.yaml`). Each entry is validated with the `Research` model. Then the model
is compared with the CKAN schema: from `--schema` (the `pesquisa.yaml` of mpb-ckan) or, without
it, from the CKAN at `CKAN_URL`. Without either, the schema check is skipped.

Exits with code 1 if an entry is invalid or the model does not match the schema.
"""

import argparse
import sys
from pathlib import Path

import httpx
import yaml

from ckan_mpb import CKAN_MPB, CKANAPIError, ConfigurationError, compare_schema

from .common import build_research, print_errors, read_entries


def schema_problems(schema_file: Path | None) -> list[str] | None:
    """Model/schema differences, or `None` if there is no schema to compare with."""
    if schema_file:
        return compare_schema(yaml.safe_load(schema_file.read_text(encoding="utf-8")))
    try:
        client = CKAN_MPB()
    except ConfigurationError:
        return None
    with client:
        return client.schema_problems()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("file", type=Path)
    parser.add_argument("--schema", type=Path, help="scheming schema file (pesquisa.yaml)")
    args = parser.parse_args(argv)

    entries = read_entries(args.file)
    _, errors = build_research(entries, args.file.parent)
    print_errors(entries, errors)
    print(f"{len(entries) - len(errors)} valid, {len(errors)} invalid")

    try:
        problems = schema_problems(args.schema)
    except (CKANAPIError, httpx.HTTPError) as exc:
        parser.exit(1, f"could not read the CKAN schema: {exc}\n")
    if problems is None:
        print("schema check skipped: set CKAN_URL or use --schema")
    elif problems:
        print("the model does not match the CKAN schema:")
        for problem in problems:
            print(f"  - {problem}")
    else:
        print("the model matches the CKAN schema")

    if errors or problems:
        sys.exit(1)


if __name__ == "__main__":
    main()

"""Helpers shared by the `validate` and `publish` scripts."""

from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from ckan_mpb import Research

from .constants import KEY_FILES, KEY_NAME, KEY_PATH


def read_entries(path: Path) -> list[dict[str, Any]]:
    """Entries of a YAML or JSON file: one research or a list of them."""
    # Every JSON document is also valid YAML.
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list) or not all(isinstance(entry, dict) for entry in data):
        raise SystemExit(f"{path}: the file must contain one research or a list of them")
    return data


def _resolve_files(entry: dict[str, Any], base_dir: Path) -> dict[str, Any]:
    """Make the `files` paths relative to the input file instead of the working directory."""
    files = entry.get(KEY_FILES)
    if not isinstance(files, list):
        return entry
    resolved = []
    for file in files:
        if isinstance(file, str):
            file = {KEY_PATH: file}
        if isinstance(file, dict) and isinstance(file.get(KEY_PATH), str):
            file = {**file, KEY_PATH: base_dir / file[KEY_PATH]}
        resolved.append(file)
    return {**entry, KEY_FILES: resolved}


def _format_errors(exc: ValidationError) -> list[str]:
    return [
        f"{'.'.join(map(str, error['loc'])) or '(research)'}: {error['msg']}"
        for error in exc.errors()
    ]


def validate_entry(entry: dict[str, Any], base_dir: Path) -> tuple[Research | None, list[str]]:
    """The `Research` of an entry, or `None` and its errors. `files` are relative to `base_dir`."""
    try:
        return Research.model_validate(_resolve_files(entry, base_dir)), []
    except ValidationError as exc:
        return None, _format_errors(exc)


def build_research(
    entries: list[dict[str, Any]], base_dir: Path
) -> tuple[list[Research], dict[int, list[str]]]:
    """Valid `Research` objects and the errors of each invalid entry (by 1-based index)."""
    research: list[Research] = []
    errors: dict[int, list[str]] = {}
    for i, entry in enumerate(entries, start=1):
        item, problems = validate_entry(entry, base_dir)
        if item is None:
            errors[i] = problems
        else:
            research.append(item)
    return research, errors


def label(i: int, entry: dict[str, Any]) -> str:
    return f"[{i}] {entry.get(KEY_NAME) or '(no name)'}"


def print_errors(entries: list[dict[str, Any]], errors: dict[int, list[str]]) -> None:
    for i, problems in errors.items():
        print(f"{label(i, entries[i - 1])}: {len(problems)} error(s)")
        for problem in problems:
            print(f"  - {problem}")

"""Build the ChatGPT plugin ZIP from the research datasets in CKAN.

Usage:

    uv run python -m chatgpt [--output-dir DIR] [--version VERSION]
    uv run python -m chatgpt check [--output-dir DIR] [--no-names]

Reads `CKAN_URL` and `CKAN_API_KEY` from the environment or `.env`; the key must be able to
read the private datasets. The build writes into `--output-dir` (default `output/chatgpt/`):

    plugin/                         the plugin tree (rebuilt on every run)
    cache/                          downloaded files, reused while they do not change in CKAN
    mpb-pesquisas-<version>.zip     upload it in ChatGPT (Plugins > plugin > Upload new version)
    state.json                      what the ZIP was built from, compared by `check`

`check` compares CKAN with `state.json` and says whether a new ZIP is needed, without
downloading anything. In GitHub Actions it also sets the step outputs `changed` (`true` or
`false`) and `summary`.
"""

import argparse
import os
import re
import sys
from datetime import datetime
from pathlib import Path

from ckan_mpb import CKANAPIError, ConfigurationError

from .build import build_plugin
from .ckan import fetch_index, read_config, take_snapshot
from .constants import (
    CACHE_SUBDIR,
    CHECK_COMMAND,
    DEFAULT_OUTPUT_DIR,
    ENV_GITHUB_OUTPUT,
    MAX_ZIP_BYTES,
    PLUGIN_NAME,
    PLUGIN_SUBDIR,
    SEMVER_PATTERN,
    STATE_FILE,
    VERSION_FORMAT,
    WARN_ZIP_BYTES,
    ZIP_NAME,
)
from .package import PackageError, write_zip
from .state import Changes, State, compare


def default_version(now: datetime) -> str:
    """`YYYY.MMDD.HHMM` without leading zeros, as semver requires (5 Jan 09:30 -> 2026.105.930)."""
    return VERSION_FORMAT.format(
        now=now, monthday=int(now.strftime("%m%d")), hourminute=int(now.strftime("%H%M"))
    )


def _megabytes(size: int) -> str:
    return f"{size / 1_000_000:.1f} MB"


def build(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(prog="python -m chatgpt", description=__doc__.splitlines()[0])
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument(
        "--version",
        help="plugin version (semver); must differ from the version already in ChatGPT",
    )
    args = parser.parse_args(argv)

    now = datetime.now()
    version = args.version or default_version(now)
    if not re.fullmatch(SEMVER_PATTERN, version):
        parser.error(f"--version must look like 1.2.3, got {version!r}")

    try:
        # Read before the snapshot: a research edited in between is only built again.
        index = fetch_index(read_config())
        snapshot = take_snapshot(args.output_dir / CACHE_SUBDIR)
    except (ConfigurationError, CKANAPIError) as exc:
        sys.exit(f"CKAN: {exc}")
    result = build_plugin(snapshot, args.output_dir / PLUGIN_SUBDIR, version, now)
    zip_path = args.output_dir / ZIP_NAME.format(name=PLUGIN_NAME, version=version)
    try:
        size = write_zip(result.plugin_dir, zip_path)
    except PackageError as exc:
        sys.exit(f"the plugin breaks the package limits:\n{exc}")
    State.of(index).save(args.output_dir / STATE_FILE)

    for warning in result.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    print(
        f"{len(result.research)} research, {result.files} files "
        f"({result.duplicates} duplicates left out) -> {zip_path} ({_megabytes(size)} of "
        f"{_megabytes(MAX_ZIP_BYTES)})"
    )
    if size > WARN_ZIP_BYTES:
        print(
            f"warning: the ZIP is close to the {_megabytes(MAX_ZIP_BYTES)} limit", file=sys.stderr
        )


def _write_github_output(changes: Changes) -> None:
    path = os.environ.get(ENV_GITHUB_OUTPUT)
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"changed={str(changes.changed).lower()}\n")
            fh.write(f"summary={changes.summary()}\n")


def check(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(
        prog=f"python -m chatgpt {CHECK_COMMAND}",
        description="Say whether CKAN changed since the last build (see state.json).",
    )
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument(
        "--no-names",
        action="store_true",
        help="print only counts (for public logs: the research may be private)",
    )
    args = parser.parse_args(argv)

    try:
        datasets = fetch_index(read_config())
    except (ConfigurationError, CKANAPIError) as exc:
        sys.exit(f"CKAN: {exc}")

    changes = compare(State.load(args.output_dir / STATE_FILE), datasets)
    print(f"{len(datasets)} research in CKAN: {changes.summary()}")
    if not args.no_names:
        for label, names in (("new", changes.added), ("edited", changes.edited)):
            for name in names:
                print(f"  {label}: {name}")
    _write_github_output(changes)


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == [CHECK_COMMAND]:
        check(argv[1:])
    else:
        build(argv)


if __name__ == "__main__":
    main()

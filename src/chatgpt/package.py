"""Check the plugin tree against the package limits and compress it into a ZIP.

The plugin root is the root of the archive, so `plugin.json` is at the top of the ZIP.
"""

import unicodedata
import zipfile
from pathlib import Path

from .constants import (
    MAX_ENTRIES,
    MAX_FILE_BYTES,
    MAX_PATH_DEPTH,
    MAX_ZIP_BYTES,
    ZIP_COMPRESS_LEVEL,
)


class PackageError(Exception):
    """The plugin breaks a package limit."""


def plugin_files(plugin_dir: Path) -> list[Path]:
    return sorted(path for path in plugin_dir.rglob("*") if path.is_file())


def check_tree(plugin_dir: Path) -> list[str]:
    """Problems that make ChatGPT reject the package (entries, depth, file size, names)."""
    files = plugin_files(plugin_dir)
    problems = []
    if len(files) > MAX_ENTRIES:
        problems.append(f"{len(files)} files; the limit is {MAX_ENTRIES}")
    seen: dict[str, Path] = {}
    for path in files:
        relative = path.relative_to(plugin_dir)
        if len(relative.parts) > MAX_PATH_DEPTH:
            problems.append(f"{relative}: deeper than {MAX_PATH_DEPTH} segments")
        if path.stat().st_size > MAX_FILE_BYTES:
            problems.append(f"{relative}: larger than {MAX_FILE_BYTES} bytes")
        if any(part != part.strip() for part in relative.parts):
            problems.append(f"{relative}: a segment starts or ends with whitespace")
        # Entries must be unique after case and Unicode normalization.
        key = unicodedata.normalize("NFC", relative.as_posix()).casefold()
        if key in seen:
            problems.append(f"{relative}: same name as {seen[key]}")
        seen[key] = relative
    return problems


def write_zip(plugin_dir: Path, zip_path: Path) -> int:
    """Compress the plugin into `zip_path` and return its size in bytes.

    Raises `PackageError` if the tree or the ZIP break a limit; the ZIP is kept for inspection.
    """
    if problems := check_tree(plugin_dir):
        raise PackageError("\n".join(problems))
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(
        zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=ZIP_COMPRESS_LEVEL
    ) as archive:
        for path in plugin_files(plugin_dir):
            archive.write(path, path.relative_to(plugin_dir).as_posix())
    size = zip_path.stat().st_size
    if size > MAX_ZIP_BYTES:
        raise PackageError(f"{zip_path}: {size} bytes; the limit is {MAX_ZIP_BYTES}")
    return size

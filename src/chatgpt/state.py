"""Detect changes in CKAN since the last plugin build.

The state of a build is the `metadata_modified` of every research dataset plus a hash of this
package (code and SKILL template), so a new ZIP is needed when a research is created, edited
(replacing a file updates its dataset too) or deleted, or when the generator changes.

Research names are stored hashed: the state may live in a public place (the GitHub Actions
cache of a public repository) and must not reveal the names of private research.
"""

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .constants import GENERATOR_FILES, STATE_VERSION


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def generator_hash() -> str:
    """Hash of the code and the template that shape the plugin."""
    package_dir = Path(__file__).parent
    digest = hashlib.sha256()
    for path in sorted(p for pattern in GENERATOR_FILES for p in package_dir.glob(pattern)):
        digest.update(path.relative_to(package_dir).as_posix().encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


@dataclass
class State:
    datasets: dict[str, str]  # hashed name -> metadata_modified
    generator: str
    version: int = STATE_VERSION

    @classmethod
    def of(cls, datasets: list[dict[str, Any]]) -> "State":
        return cls(
            {_hash(d["name"]): d.get("metadata_modified") or "" for d in datasets},
            generator_hash(),
        )

    @property
    def fingerprint(self) -> str:
        return _hash(json.dumps([self.version, self.generator, sorted(self.datasets.items())]))

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "version": self.version,
            "fingerprint": self.fingerprint,
            "generator": self.generator,
            "datasets": dict(sorted(self.datasets.items())),
        }
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "State | None":
        """The saved state, or `None` if there is none or it has an older format."""
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("version") != STATE_VERSION:
            return None
        return cls(data["datasets"], data["generator"])


@dataclass
class Changes:
    added: list[str] = field(default_factory=list)  # names
    edited: list[str] = field(default_factory=list)  # names
    removed: int = 0  # only hashes are stored, so removed names are unknown
    generator: bool = False
    first_build: bool = False

    @property
    def changed(self) -> bool:
        return bool(self.first_build or self.generator or self.added or self.edited or self.removed)

    def summary(self) -> str:
        if self.first_build:
            return "no previous build"
        if not self.changed:
            return "no changes"
        parts = [
            f"{len(self.added)} new",
            f"{len(self.edited)} edited",
            f"{self.removed} removed",
        ]
        if self.generator:
            parts.append("generator changed")
        return ", ".join(parts)


def compare(previous: State | None, datasets: list[dict[str, Any]]) -> Changes:
    """What changed in `datasets` (from CKAN) since `previous`."""
    if previous is None:
        return Changes(first_build=True)
    current = State.of(datasets)
    changes = Changes(generator=current.generator != previous.generator)
    for dataset in sorted(datasets, key=lambda d: d["name"]):
        key = _hash(dataset["name"])
        if key not in previous.datasets:
            changes.added.append(dataset["name"])
        elif previous.datasets[key] != current.datasets[key]:
            changes.edited.append(dataset["name"])
    changes.removed = len(previous.datasets.keys() - current.datasets.keys())
    return changes

"""Write the plugin tree (manifest, skill and references) from a CKAN snapshot.

Layout, with paths relative to the plugin root:

    plugin.json
    skills/pesquisas/SKILL.md
    skills/pesquisas/references/catalogo.md                      index, by thematic group
    skills/pesquisas/references/catalogo.json                    every research, for filtering
    skills/pesquisas/references/pesquisas/<name>/README.md        metadata, summary, files
    skills/pesquisas/references/pesquisas/<name>/arquivos/<file>  files uploaded to CKAN

A file uploaded to more than one research is copied once; the other READMEs point to it.
"""

import json
import shutil
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath
from string import Template
from typing import Any

from .ckan import Snapshot, file_name, sha256
from .constants import (
    CATALOG_JSON,
    CATALOG_MD,
    FILES_DIR,
    HIDDEN_FIELDS,
    NO_THEME,
    PLUGIN_AUTHOR,
    PLUGIN_DESCRIPTION,
    PLUGIN_KEYWORDS,
    PLUGIN_MANIFEST,
    PLUGIN_NAME,
    PLUGIN_SCHEMA_URL,
    REFERENCES_DIR,
    RESEARCH_DIR,
    RESEARCH_PAGE_PATH,
    RESEARCH_README,
    SKILL_FILE,
    SKILL_NAME,
    SKILL_TEMPLATE,
    SKILLS_DIR,
    TEXT_FIELDS,
)

SKILL_DIR = PurePosixPath(SKILLS_DIR, SKILL_NAME)


class Labels:
    """Labels of the schema fields and of their choices (`tema: implementacao_bncc` ->
    `Grupo temático: Implementação da BNCC`)."""

    def __init__(self, schema: dict[str, Any]):
        self.dataset_fields = [f["field_name"] for f in schema.get("dataset_fields", [])]
        self._fields: dict[str, str] = {}
        self._choices: dict[tuple[str, str], str] = {}
        for item in [*schema.get("dataset_fields", []), *schema.get("resource_fields", [])]:
            name = item["field_name"]
            self._fields[name] = item.get("label") or name
            for choice in item.get("choices") or []:
                self._choices[(name, str(choice["value"]))] = choice.get("label") or choice["value"]

    def field(self, name: str) -> str:
        return self._fields.get(name, name)

    def choice(self, name: str, value: Any) -> str:
        return self._choices.get((name, str(value)), str(value))


def values(dataset: dict[str, Any], name: str) -> list[str]:
    """Values of a field as a list. `multiple_select` fields may come as a JSON string."""
    value = dataset.get(name)
    if isinstance(value, str) and value.startswith("["):
        try:
            value = json.loads(value)
        except ValueError:
            pass
    if value in (None, "", []):
        return []
    return [str(v) for v in value] if isinstance(value, list) else [str(value)]


@dataclass
class Research:
    """One dataset, ready to be written."""

    name: str
    title: str
    url: str
    fields: dict[str, list[str]]  # field name -> labels of its values, in schema order
    keywords: list[str]
    texts: dict[str, str]  # markdown fields (summary, objective)
    resources: list[dict[str, Any]] = field(default_factory=list)

    @property
    def readme(self) -> PurePosixPath:
        return PurePosixPath(REFERENCES_DIR, RESEARCH_DIR, self.name, RESEARCH_README)


def to_research(dataset: dict[str, Any], labels: Labels, ckan_url: str) -> Research:
    fields: dict[str, list[str]] = {}
    texts: dict[str, str] = {}
    for name in labels.dataset_fields:
        if name in HIDDEN_FIELDS:
            continue
        if name in TEXT_FIELDS:
            if text := (dataset.get(name) or "").strip():
                texts[name] = text
        elif found := values(dataset, name):
            fields[name] = [labels.choice(name, v) for v in found]
    if dataset.get("license_title"):
        fields["license_id"] = [dataset["license_title"]]
    return Research(
        name=dataset["name"],
        title=dataset.get("title") or dataset["name"],
        url=ckan_url + RESEARCH_PAGE_PATH.format(name=dataset["name"]),
        fields=fields,
        keywords=[tag["name"] for tag in dataset.get("tags", [])],
        texts=texts,
    )


@dataclass
class Build:
    plugin_dir: Path
    version: str
    research: list[Research]
    files: int = 0
    duplicates: int = 0
    warnings: list[str] = field(default_factory=list)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _copy_files(
    snapshot: Snapshot, dataset: dict[str, Any], research: Research, labels: Labels,
    plugin_dir: Path, by_hash: dict[str, PurePosixPath], build: Build,
) -> None:  # fmt: skip
    """Copy the files of a research and fill `research.resources`."""
    used: set[str] = set()
    for resource in dataset.get("resources", []):
        entry: dict[str, Any] = {
            "nome": resource.get("name") or "",
            "tipo_documento": labels.choice("tipo_documento", resource.get("tipo_documento"))
            if resource.get("tipo_documento")
            else None,
            "formato": resource.get("format") or None,
            "url": resource.get("url") or None,
            "arquivo": None,
        }
        source = snapshot.files.get(resource["id"])
        if source is not None:
            digest = sha256(source)
            if digest in by_hash:
                build.duplicates += 1
            else:
                name = file_name(source.name)
                if name in used:  # two files of the same research with the same name
                    name = f"{resource['id'][:8]}-{name}"
                used.add(name)
                target = (
                    SKILL_DIR / REFERENCES_DIR / RESEARCH_DIR / research.name / FILES_DIR / name
                )
                (plugin_dir / target).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, plugin_dir / target)
                by_hash[digest] = target.relative_to(SKILL_DIR)
                build.files += 1
            entry["arquivo"] = by_hash[digest].as_posix()
        research.resources.append(entry)


def research_markdown(research: Research, labels: Labels) -> str:
    lines = [f"# {research.title}", "", f"- Identificador: `{research.name}`"]
    lines.append(f"- Página no CKAN: {research.url}")
    for name, found in research.fields.items():
        lines.append(f"- {labels.field(name)}: {'; '.join(found)}")
    if research.keywords:
        lines.append(f"- {labels.field('tag_string')}: {', '.join(research.keywords)}")
    for name, text in research.texts.items():
        lines += ["", f"## {labels.field(name)}", "", text]
    lines += ["", "## Arquivos e links", ""]
    if not research.resources:
        lines.append("Nenhum.")
    for resource in research.resources:
        kind = " · ".join(v for v in (resource["tipo_documento"], resource["formato"]) if v)
        description = f"**{resource['nome'] or 'Sem nome'}**" + (f" ({kind})" if kind else "")
        if resource["arquivo"]:
            lines.append(f"- {description}: arquivo `{resource['arquivo']}`")
        else:
            lines.append(f"- {description}: link externo {resource['url']}")
    return "\n".join(lines) + "\n"


def _year(research: Research) -> int:
    year = (research.fields.get("ano") or [""])[0]
    return int(year) if year.isdigit() else 0


def catalog_markdown(research: list[Research], labels: Labels, updated: str) -> str:
    groups: dict[str, list[Research]] = defaultdict(list)
    for item in research:
        for theme in item.fields.get("tema") or [NO_THEME]:
            groups[theme].append(item)
    lines = [
        "# Catálogo de pesquisas",
        "",
        f"Atualizado em {updated}. Total: {len(research)} pesquisas.",
        "",
        "Cada pesquisa aparece no seu grupo temático, da mais recente para a mais antiga. "
        "Os metadados completos estão no `README.md` de cada uma.",
    ]
    summary_fields = ("ano", "tipo_estudo", "etapa", "alavanca")
    for theme in sorted(groups, key=lambda t: (t == NO_THEME, t)):
        lines += ["", f"## {theme}"]
        items = sorted(groups[theme], key=lambda r: (-_year(r), r.title))
        for item in items:
            lines += ["", f"### {item.title}", "", f"- Identificador: `{item.name}`"]
            for name in summary_fields:
                if found := item.fields.get(name):
                    lines.append(f"- {labels.field(name)}: {'; '.join(found)}")
            if item.keywords:
                lines.append(f"- {labels.field('tag_string')}: {', '.join(item.keywords)}")
            lines.append(f"- Metadados: `{item.readme}`")
    return "\n".join(lines) + "\n"


def catalog_json(research: list[Research]) -> str:
    items = [
        {
            "identificador": item.name,
            "titulo": item.title,
            "pagina_ckan": item.url,
            "readme": item.readme.as_posix(),
            **item.fields,
            "palavras_chave": item.keywords,
            **item.texts,
            "recursos": item.resources,
        }
        for item in research
    ]
    return json.dumps(items, indent=2, ensure_ascii=False) + "\n"


def manifest(version: str) -> str:
    data = {
        "$schema": PLUGIN_SCHEMA_URL,
        "name": PLUGIN_NAME,
        "version": version,
        "description": PLUGIN_DESCRIPTION,
        "author": {"name": PLUGIN_AUTHOR},
        "keywords": list(PLUGIN_KEYWORDS),
        "skills": f"./{SKILLS_DIR}/",
    }
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def skill_markdown(total: int, updated: str, ckan_url: str) -> str:
    template = Template(SKILL_TEMPLATE.read_text(encoding="utf-8"))
    return template.substitute(
        skill_name=SKILL_NAME,
        total=total,
        updated=updated,
        ckan_url=ckan_url,
        catalog_md=f"{REFERENCES_DIR}/{CATALOG_MD}",
        catalog_json=f"{REFERENCES_DIR}/{CATALOG_JSON}",
        research_dir=f"{REFERENCES_DIR}/{RESEARCH_DIR}",
        readme=RESEARCH_README,
        files_dir=FILES_DIR,
    )


def build_plugin(snapshot: Snapshot, plugin_dir: Path, version: str, now: datetime) -> Build:
    """Write the plugin into `plugin_dir`, which is emptied first."""
    if plugin_dir.exists():
        shutil.rmtree(plugin_dir)
    plugin_dir.mkdir(parents=True)
    labels = Labels(snapshot.schema)
    datasets = sorted(snapshot.datasets, key=lambda d: d["name"])
    build = Build(plugin_dir, version, [], warnings=list(snapshot.warnings))
    by_hash: dict[str, PurePosixPath] = {}
    skill_dir = plugin_dir / SKILL_DIR
    for dataset in datasets:
        research = to_research(dataset, labels, snapshot.ckan_url)
        _copy_files(snapshot, dataset, research, labels, plugin_dir, by_hash, build)
        _write(skill_dir / research.readme, research_markdown(research, labels))
        build.research.append(research)
    updated = now.strftime("%d/%m/%Y")
    _write(
        skill_dir / REFERENCES_DIR / CATALOG_MD, catalog_markdown(build.research, labels, updated)
    )
    _write(skill_dir / REFERENCES_DIR / CATALOG_JSON, catalog_json(build.research))
    _write(skill_dir / SKILL_FILE, skill_markdown(len(build.research), updated, snapshot.ckan_url))
    _write(plugin_dir / PLUGIN_MANIFEST, manifest(version))
    return build

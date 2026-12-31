from pathlib import Path

import openpyxl
import pytest

from ckan_mpb import EducationStage, Lever
from scripts.common import build_research, read_entries
from scripts.pesquisas import __main__ as entrypoint
from scripts.pesquisas import constants, planilha_para_yaml

HEADERS = [value for name, value in vars(constants).items() if name.startswith("COL_")]


def write_sheet(path: Path, rows: list[dict[str, object]]) -> None:
    workbook = openpyxl.Workbook()
    del workbook[workbook.sheetnames[0]]  # the default empty sheet
    for tab in constants.ABAS:
        sheet = workbook.create_sheet(tab)
        sheet.append(HEADERS)
        if tab == constants.ABAS[0]:
            for row in rows:
                sheet.append([row.get(header) for header in HEADERS])
    workbook.save(path)


def test_writes_yaml_for_publish(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    sheet = tmp_path / "planilha.xlsx"
    write_sheet(
        sheet,
        [
            {
                constants.COL_TITULO: "AVALIAÇÃO DA BNCC NAS ESCOLAS",
                constants.COL_PALAVRAS_CHAVE: "BNCC; Currículo",
                constants.COL_TEMA: "Implementação da BNCC",
                constants.COL_ETAPA: "Todas",
                constants.COL_ANO: 2024,
                constants.COL_RESUMO: "Primeira parte // segunda parte",
                constants.COL_LINK: "https://example.org/relatorio.pdf",
                constants.COL_OBS: "conferir",
            },
            {
                constants.COL_TITULO: "Pesquisa interna",
                constants.COL_PALAVRAS_CHAVE: "Não publicar",
            },
        ],
    )
    out_dir = tmp_path / "output"
    # Downloaded by an earlier run: `--sem-download` reuses it.
    files_dir = out_dir / "arquivos" / constants.ABAS[0] / "2" / "documento"
    files_dir.mkdir(parents=True)
    (files_dir / "relatorio.pdf").write_bytes(b"%PDF")

    planilha_para_yaml.main(
        ["--planilha", str(sheet), "--saida-dir", str(out_dir), "--sem-download"]
    )
    assert "2 pesquisas (2 com avisos, 0 inválidas e comentadas)" in capsys.readouterr().out

    yaml_file = out_dir / constants.YAML_NOME
    entries = read_entries(yaml_file)
    research, errors = build_research(entries, yaml_file.parent)
    assert not errors
    item, internal = research
    # `Não publicar` is an instruction, not a tag: the research goes without keywords.
    assert internal.name == "pesquisa-interna"
    assert internal.keywords == []
    assert item.name == "avaliacao-da-bncc-nas-escolas"
    assert item.title == "Avaliação da BNCC nas escolas"
    assert item.keywords == ["BNCC", "currículo"]
    assert len(item.education_stages) == 3
    assert item.summary == "Primeira parte\n\nSegunda parte."
    assert item.year == 2024
    assert item.private
    [file] = item.files
    assert file.path == files_dir / "relatorio.pdf"

    text = yaml_file.read_text(encoding="utf-8")
    origin = f"# {constants.ABAS[0]}:2"
    assert f"{origin}\n# aviso: OBS: 'conferir' sem campo no schema CKAN\n- name:" in text


def test_invalid_entry_is_commented_out() -> None:
    block = planilha_para_yaml.bloco_yaml(
        {
            "aba": "2024",
            "linha": 6,
            "research": {"name": "pesquisa", "title": "Pesquisa"},
            "avisos": ["Ano: 'x' não é um ano"],
            "erros": ["title: Field required"],
        }
    )
    assert block == (
        "# 2024:6\n"
        "# aviso: Ano: 'x' não é um ano\n"
        "# INVÁLIDA, comentada: title: Field required\n"
        "# - name: pesquisa\n"
        "#   title: Pesquisa\n"
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Todas", ["educacao_infantil", "ensino_fundamental", "ensino_medio"]),
        ("Todos", ["educacao_infantil", "ensino_fundamental", "ensino_medio"]),
        ("Ensino Médio e EJA", ["ensino_medio", "eja"]),
        ("Ensino Superior", ["ensino_superior"]),
    ],
)
def test_education_stages(text: str, expected: list[str]) -> None:
    stages, unmatched = planilha_para_yaml.para_opcoes(
        text, EducationStage, constants.APELIDOS_ETAPA, constants.SEPARADORES_ETAPA
    )
    assert (stages, unmatched) == (expected, [])


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Todas", ["avaliacao", "curriculo", "formacao_docente", "material_didatico"]),
        ("Todos", ["avaliacao", "curriculo", "formacao_docente", "material_didatico"]),
        ("Material didático", ["material_didatico"]),
        ("Currículo e Avaliação", ["avaliacao", "curriculo"]),
    ],
)
def test_levers(text: str, expected: list[str]) -> None:
    levers, unmatched = planilha_para_yaml.para_opcoes(
        text, Lever, constants.APELIDOS_ALAVANCA, constants.SEPARADORES_ALAVANCA
    )
    assert (levers, unmatched) == (expected, [])


@pytest.mark.parametrize(
    ("status", "link", "expected"),
    [
        ("nao_e_arquivo", "https://www.youtube.com/watch?v=x", "https://www.youtube.com/watch?v=x"),
        ("pulado", "https://www.youtube.com/watch?v=x", "https://www.youtube.com/watch?v=x"),
        ("pulado", "https://mpb.sharepoint.com/:b:/s/x", None),
        ("erro", "https://example.org/missing.pdf", None),
        ("nao_e_arquivo", "relatorio.pdf", None),
    ],
)
def test_external_link(status: str, link: str, expected: str | None) -> None:
    resource = {"links": [link], "status": status}
    assert planilha_para_yaml.link_externo(resource) == expected


def test_entrypoint_runs_all_steps(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[tuple[str, list[str]]] = []
    for name, module in (
        ("planilha", entrypoint.planilha_para_yaml),
        ("validate", entrypoint.validate),
        ("publish", entrypoint.publish),
    ):
        monkeypatch.setattr(module, "main", lambda argv, name=name: calls.append((name, argv)))

    entrypoint.main(["--saida-dir", str(tmp_path), "--sem-download", "--dry-run"])

    yaml_file = str(tmp_path / constants.YAML_NOME)
    assert calls == [
        (
            "planilha",
            ["--planilha", str(constants.DEFAULT_PLANILHA), "--saida-dir", str(tmp_path),
             "--sem-download"],
        ),
        ("validate", [yaml_file]),
        ("publish", [yaml_file, "--dry-run"]),
    ]  # fmt: skip


def test_entrypoint_stops_when_a_step_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    def invalid(argv: list[str]) -> None:
        raise SystemExit(1)

    def publish(argv: list[str]) -> None:
        raise AssertionError("publish must not run")

    monkeypatch.setattr(entrypoint.planilha_para_yaml, "main", lambda argv: None)
    monkeypatch.setattr(entrypoint.validate, "main", invalid)
    monkeypatch.setattr(entrypoint.publish, "main", publish)

    with pytest.raises(SystemExit) as exc:
        entrypoint.main([])
    assert exc.value.code == 1

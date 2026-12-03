from pathlib import Path

import pytest
import yaml

from scripts import publish, validate
from tests.constants import EXAMPLE_FILE, SCHEMA_FILE
from tests.test_client import FakeCKAN, client


def test_validate_example(capsys: pytest.CaptureFixture[str]) -> None:
    validate.main([str(EXAMPLE_FILE), "--schema", str(SCHEMA_FILE)])
    out = capsys.readouterr().out
    assert "1 valid, 0 invalid" in out
    assert "the model matches the CKAN schema" in out


def test_validate_invalid_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    entries = yaml.safe_load(EXAMPLE_FILE.read_text(encoding="utf-8"))
    entries[0]["thematic_group"] = "Implementação"
    entries[0]["files"] = ["missing.pdf"]
    file = tmp_path / "research.json"
    file.write_text(yaml.safe_dump(entries, allow_unicode=True), encoding="utf-8")

    with pytest.raises(SystemExit) as exc:
        validate.main([str(file), "--schema", str(SCHEMA_FILE)])
    assert exc.value.code == 1
    out = capsys.readouterr().out
    assert "[1] example-research: 2 error(s)" in out
    assert "thematic_group: Input should be" in out
    assert "files.0.path: Path does not point to a file" in out


def test_files_are_relative_to_the_input_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "files").mkdir()
    (tmp_path / "files" / "report.pdf").write_bytes(b"%PDF")
    entries = yaml.safe_load(EXAMPLE_FILE.read_text(encoding="utf-8"))
    entries[0]["files"] = [{"path": "files/report.pdf", "name": "Relatório"}]
    file = tmp_path / "research.yaml"
    file.write_text(yaml.safe_dump(entries, allow_unicode=True), encoding="utf-8")

    validate.main([str(file), "--schema", str(SCHEMA_FILE)])
    assert "1 valid, 0 invalid" in capsys.readouterr().out


def test_publish_explains_a_failed_resource(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeCKAN()
    fake.fail_resource = True
    monkeypatch.setattr(publish, "CKAN_MPB", lambda: client(fake))

    with pytest.raises(SystemExit) as exc:
        publish.main([str(EXAMPLE_FILE)])
    assert exc.value.code == 1
    captured = capsys.readouterr()
    assert "example-research: ERROR research 'example-research' was created" in captured.err
    assert "update_research" in captured.err
    assert "0 created, 1 failed" in captured.out

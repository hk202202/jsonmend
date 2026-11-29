"""CLI commands, stdin, JSON output, and exit codes."""

import json
import subprocess
import sys
from io import StringIO
from pathlib import Path

import pytest

from jsonmend.cli import main

ROOT = Path(__file__).resolve().parents[1]


def test_fix_file(tmp_path, capsys):
    path = tmp_path / "broken.txt"
    path.write_text("{a: 1,}\n", encoding="utf-8")
    code = main(["fix", str(path)])
    captured = capsys.readouterr()
    assert code == 0
    assert json.loads(captured.out) == {"a": 1}
    assert captured.err == ""


def test_fix_json_flag_before_or_after_the_command(tmp_path, capsys):
    path = tmp_path / "broken.txt"
    path.write_text("{'a': 1}", encoding="utf-8")
    for argv in (["--json", "fix", str(path)], ["fix", str(path), "--json"]):
        code = main(argv)
        payload = json.loads(capsys.readouterr().out)
        assert code == 0
        assert payload["ok"] is True
        assert payload["value"] == {"a": 1}
        assert "single_quotes" in payload["repairs"]


def test_fix_failure_exits_nonzero(tmp_path, capsys):
    path = tmp_path / "nope.txt"
    path.write_text("not json", encoding="utf-8")
    code = main(["fix", str(path)])
    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert "could not extract JSON" in captured.err


def test_fix_json_failure_still_prints_a_result(tmp_path, capsys):
    path = tmp_path / "nope.txt"
    path.write_text("not json", encoding="utf-8")
    code = main(["fix", str(path), "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert code == 1
    assert payload["ok"] is False
    assert payload["errors"][0]["keyword"] == "parse"


def test_validate_ok_and_failure(tmp_path, capsys):
    document = tmp_path / "user.json"
    schema = tmp_path / "schema.json"
    schema.write_text(
        json.dumps({"type": "object", "properties": {"age": {"type": "integer"}}, "required": ["age"]}),
        encoding="utf-8",
    )
    document.write_text('{"age": 3,}\n', encoding="utf-8")
    assert main(["validate", str(document), "--schema", str(schema)]) == 0
    assert capsys.readouterr().out.strip() == "ok"

    document.write_text('{"age": "x"}', encoding="utf-8")
    code = main(["validate", str(document), "--schema", str(schema)])
    captured = capsys.readouterr()
    assert code == 1
    assert "$.age" in captured.err


def test_validate_json_output(tmp_path, capsys):
    document = tmp_path / "user.json"
    schema = tmp_path / "schema.json"
    document.write_text("{age: True}", encoding="utf-8")
    schema.write_text(json.dumps({"type": "object", "properties": {"age": {"type": "integer"}}}), encoding="utf-8")
    code = main(["validate", "--schema", str(schema), str(document), "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert code == 1
    assert payload["value"] == {"age": True}
    assert payload["errors"][0]["path"] == "$.age"


def test_fix_stdin(monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", StringIO("{a: 1,}"))
    code = main(["fix", "-"])
    assert code == 0
    assert json.loads(capsys.readouterr().out) == {"a": 1}


def test_stats_directory_and_json(tmp_path, capsys):
    folder = tmp_path / "batch"
    folder.mkdir()
    (folder / "ok.txt").write_text('{"a": 1,}\n', encoding="utf-8")
    (folder / "bad.txt").write_text("nope\n", encoding="utf-8")
    (folder / "notes.md").write_text("{ok: True}\n", encoding="utf-8")
    code = main(["stats", str(folder)])
    out = capsys.readouterr().out
    assert code == 1
    assert "total: 3" in out
    assert "success: 2" in out
    assert "failed: 1" in out
    assert "success_rate: 66.7%" in out
    assert "trailing_commas: 1" in out

    code = main(["--json", "stats", str(folder)])
    payload = json.loads(capsys.readouterr().out)
    assert code == 1
    assert payload["failed"] == 1
    assert payload["repair_counts"]["python_literals"] == 1


def test_stats_jsonl_lines(tmp_path, capsys):
    path = tmp_path / "rows.jsonl"
    path.write_text('{"a": 1,}\nnot json\n{"b": True}\n', encoding="utf-8")
    code = main(["stats", str(path), "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert code == 1
    assert payload["total"] == 3
    assert payload["success"] == 2


def test_missing_schema_file(tmp_path, capsys):
    document = tmp_path / "user.json"
    document.write_text("{}", encoding="utf-8")
    code = main(["validate", str(document), "--schema", str(tmp_path / "missing.json")])
    captured = capsys.readouterr()
    assert code == 2
    assert "file not found" in captured.err


def test_version_exits_zero():
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0


def test_module_version():
    completed = subprocess.run(
        [sys.executable, "-m", "jsonmend", "--version"],
        check=False,
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={**dict(**{k: v for k, v in __import__("os").environ.items()}), "PYTHONPATH": str(ROOT / "src")},
    )
    assert completed.returncode == 0
    assert "jsonmend 0.1.0" in completed.stdout


def test_console_script_is_declared():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'jsonmend = "jsonmend.cli:main"' in text

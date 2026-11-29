"""Command-line interface for jsonmend."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional, Sequence

from jsonmend import __version__
from jsonmend.api import mend
from jsonmend.result import Result
from jsonmend.stats import BatchStats, collect_stats

_TEXT_SUFFIXES = {".txt", ".json", ".md", ".jsonl"}


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the ``jsonmend`` CLI. Returns a process exit code."""

    if argv is None:
        args_list = sys.argv[1:]
    else:
        args_list = list(argv)
    as_json = "--json" in args_list
    args_list = ["--json"] + [arg for arg in args_list if arg != "--json"] if as_json else args_list

    parser = argparse.ArgumentParser(
        prog="jsonmend",
        description="Repair, validate, and extract JSON from LLM output.",
    )
    parser.add_argument("--json", action="store_true", help="print a JSON result")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    fix = sub.add_parser("fix", help="repair a file or stdin and print JSON")
    fix.add_argument("file", nargs="?", default="-", help="input file, or - for stdin")
    fix.add_argument("--schema", help="optional JSON Schema file")

    validate = sub.add_parser("validate", help="repair input and check it against a schema")
    validate.add_argument("file", nargs="?", default="-", help="input file, or - for stdin")
    validate.add_argument("--schema", required=True, help="JSON Schema file")

    stats = sub.add_parser("stats", help="summarize repairs across a file or directory")
    stats.add_argument("path", help="file or directory, or - for stdin")
    stats.add_argument("--schema", help="optional JSON Schema file")

    args = parser.parse_args(args_list)
    try:
        if args.command == "fix":
            return _cmd_fix(args)
        if args.command == "validate":
            return _cmd_validate(args)
        if args.command == "stats":
            return _cmd_stats(args)
    except _CLIError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 2


class _CLIError(Exception):
    pass


def _cmd_fix(args: argparse.Namespace) -> int:
    text = _read_input(args.file)
    schema = _read_schema(args.schema) if args.schema else None
    result = mend(text, schema=schema)
    _emit_result(result, args.json, value_only=True)
    return 0 if result.ok else 1


def _cmd_validate(args: argparse.Namespace) -> int:
    text = _read_input(args.file)
    schema = _read_schema(args.schema)
    result = mend(text, schema=schema)
    _emit_result(result, args.json, value_only=False)
    return 0 if result.ok else 1


def _cmd_stats(args: argparse.Namespace) -> int:
    schema = _read_schema(args.schema) if args.schema else None
    if args.path == "-":
        texts = [sys.stdin.read()]
    else:
        texts = _read_documents(Path(args.path))
    stats = collect_stats(texts, schema=schema)
    _emit_stats(stats, args.json)
    return 0 if stats.failed == 0 else 1


def _emit_result(result: Result, as_json: bool, *, value_only: bool) -> None:
    if as_json:
        json.dump(result.to_dict(), sys.stdout, indent=2, ensure_ascii=False)
        sys.stdout.write("\n")
        return
    if not result.ok:
        for error in result.errors:
            print(f"{error.path}: {error.message}", file=sys.stderr)
        return
    if value_only:
        json.dump(result.value, sys.stdout, indent=2, ensure_ascii=False)
        sys.stdout.write("\n")
        return
    print("ok")


def _emit_stats(stats: BatchStats, as_json: bool) -> None:
    if as_json:
        json.dump(stats.to_dict(), sys.stdout, indent=2, ensure_ascii=False)
        sys.stdout.write("\n")
        return
    print(f"total: {stats.total}")
    print(f"success: {stats.success}")
    print(f"failed: {stats.failed}")
    print(f"success_rate: {stats.success_rate * 100:.1f}%")
    print("repairs:")
    if not stats.repair_counts:
        print("  (none)")
        return
    for name, count in stats.repair_counts.items():
        print(f"  {name}: {count}")


def _read_input(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    return _read_text(Path(path))


def _read_schema(path: str) -> dict:
    raw = _read_text(Path(path))
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise _CLIError(f"schema is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise _CLIError("schema must be a JSON object")
    return data


def _read_text(path: Path) -> str:
    try:
        if path.is_dir():
            raise _CLIError(f"not a file: {path}")
        return path.read_text(encoding="utf-8")
    except _CLIError:
        raise
    except FileNotFoundError as exc:
        raise _CLIError(f"file not found: {path}") from exc
    except OSError as exc:
        raise _CLIError(f"could not read {path}: {exc}") from exc


def _read_documents(path: Path) -> list[str]:
    if not path.exists():
        raise _CLIError(f"path not found: {path}")
    files: list[Path]
    if path.is_file():
        files = [path]
    elif path.is_dir():
        files = sorted(
            item
            for item in path.rglob("*")
            if item.is_file() and item.suffix.lower() in _TEXT_SUFFIXES
        )
    else:
        raise _CLIError(f"path not found: {path}")
    documents: list[str] = []
    for file in files:
        text = _read_text(file)
        if file.suffix.lower() == ".jsonl":
            documents.extend(line for line in text.splitlines() if line.strip())
        else:
            documents.append(text)
    return documents

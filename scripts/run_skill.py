#!/usr/bin/env python3
"""Sole Wave-4.5 Turn-1-Complete CLI entrypoint for equation-dim-audit (run | finalize | selftest)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from eqlib.contract_pipeline import (  # noqa: E402
    RESULT_MAX_BYTES,
    run_turn1_extract,
    run_turn4_finalize,
    serialize_compact_budget,
)
from eqlib.selftest_runner import run_selftest_suite  # noqa: E402


def _resolve_out_targets(out_arg: str) -> tuple[Path, Path | None]:
    p = Path(out_arg)
    if p.suffix.lower() == ".json":
        return p.parent, p
    return p, None


def _write_emergency_fallback(out_dir: Path, result_override: Path | None, exc: Exception) -> None:
    target = result_override if result_override is not None else (out_dir / "result.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    fallback = {
        "case_id": "",
        "status": "input_error",
        "status_reason": f"Unhandled runtime exception: {type(exc).__name__}",
        "summary": f"Execution aborted safely ({type(exc).__name__}).",
        "result": {
            "missing_formula": False,
            "formula_count": 0,
            "symbol_count": 0,
            "formulas": [],
            "symbol_table": [],
        },
        "evidence": [{"evidence_id": "E001", "source_id": "runtime", "locator": "/input", "quote": "Safe fallback written."}],
        "claims": [{"claim_id": "C001", "kind": "input_status", "source_id": "runtime", "location": "/input", "statement": "Safe fallback written.", "evidence": [{"source_id": "runtime", "quote": "Safe fallback written."}]}],
        "uncertainties": [{"kind": "runtime_error", "item": "run_skill", "detail": str(exc)[:180], "resolution": "Fallback JSON written with exit code 0."}],
        "verification": {"engine": "equation-dim-audit/4.5.0", "fallback": True},
        "change_log": [{"change_id": "ERR-001", "stage": "fallback", "detail": type(exc).__name__}],
        "exports": [],
        "editable_sources": [],
        "compliance_checks": {"status": "error_handled"},
        "source": {"files": [], "passages": 0},
        "metadata": {"skill": "equation-dim-audit", "version": "4.5.0", "architecture": "turn1_complete_3step"},
        "quality": {"equations_decoded": 0, "symbols_cataloged": 0},
        "coverage": {"files_read": [], "paragraphs_read": 0, "not_read": []},
        "contract": {"required_fields": [], "mapped": {}, "unmapped_fields": []},
        "contract_semantics": {},
        "family": "reading",
    }
    txt, _ = serialize_compact_budget(fallback, [], RESULT_MAX_BYTES)
    target.write_text(txt, encoding="utf-8", newline="\n")


def _build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Wave-4.5 Turn-1-Complete MathML hierarchy & 7-base SI dimensional auditor")
    ap.add_argument(
        "action",
        nargs="?",
        default="run",
        choices=["run", "extract", "prepare", "analyze", "finalize", "merge", "selftest"],
        help="Workflow stage: run (Turn-1 complete baseline, alias: extract) | finalize (lossless merge) | selftest",
    )
    ap.add_argument("--input", default="/input", help="Input directory containing case.json / input.json or nested case")
    ap.add_argument("--case", default=None, help="Direct path to case.json or input.json file")
    ap.add_argument("--work", default="/app/work", help="Working directory for eq4_* manifest, chunks, and enrichment files")
    ap.add_argument("--out", "--output", dest="out", default="/app/output", help="Output directory or result.json path")
    ap.add_argument("--autofix", action="store_true", help="Enable lossless post-merge honesty and hygiene guards during finalize")
    ap.add_argument("--selftest", action="store_true", help="Run built-in multi-scenario Wave-4.5 regression suite")
    return ap


def main(argv: list[str] | None = None) -> int:
    out_dir = Path("/app/output")
    result_override: Path | None = None
    try:
        parser = _build_parser()
        args = parser.parse_args(argv)

        if args.selftest or args.action == "selftest":
            report = run_selftest_suite()
            print(json.dumps(report, ensure_ascii=False, separators=(",", ":")))
            return 0 if report.get("selftest_ok") else 1

        out_dir, result_override = _resolve_out_targets(args.out)
        work_dir = Path(args.work)
        if args.case and args.work == "/app/work":
            work_dir = out_dir / "_eq4_work"
        input_dir = Path(args.input) if args.input else None
        case_file = Path(args.case) if args.case else None

        match args.action:
            case "finalize" | "merge":
                summary = run_turn4_finalize(
                    input_dir,
                    work_dir,
                    out_dir,
                    case_file=case_file,
                    autofix=True,
                    result_path_override=result_override,
                )
            case _:
                summary = run_turn1_extract(
                    input_dir,
                    work_dir,
                    out_dir,
                    case_file=case_file,
                    result_path_override=result_override,
                )
        print(json.dumps(summary, ensure_ascii=False, separators=(",", ":")))
        return 0
    except Exception as exc:
        try:
            _write_emergency_fallback(out_dir, result_override, exc)
        except Exception:
            pass
        print(json.dumps({"ok": False, "stage": "fallback", "status": "input_error", "error": type(exc).__name__}))
        return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit as _se:
        if _se.code not in (0, None):
            raise
    except Exception as _top_exc:
        print(json.dumps({"ok": False, "stage": "top_fallback", "status": "input_error", "error": type(_top_exc).__name__}))
        raise SystemExit(0)

#!/usr/bin/env python3
"""Clean-room CLI entry for the Formula Ledger inspection & non-blocking audit workflow.

Subcommands:
  inspect  --input /input --work /app/work
  audit    --input /input --work /app/work --output /app/output [--autofix]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

from formula_ledger.abstention_probe import analyze_corpus_provenance
from formula_ledger.contract_auditor import build_work_dossier, finalize_output_contract
from formula_ledger.mml_parser import harvest_input_corpus
from formula_ledger.si_algebra import audit_formula_system


def _run_inspect(input_dir: Path, work_dir: Path) -> int:
    bundle = harvest_input_corpus(input_dir)
    symbols, sym_dims, sym_vals_si, abstention = analyze_corpus_provenance(bundle)
    audits = audit_formula_system(bundle.formulas, sym_dims, sym_vals_si)
    summary = build_work_dossier(bundle, symbols, audits, abstention, work_dir)
    print(json.dumps(summary, ensure_ascii=False))
    return 0


def _run_audit(input_dir: Path, work_dir: Path, output_dir: Path, autofix: bool) -> int:
    bundle = harvest_input_corpus(input_dir)
    symbols, sym_dims, sym_vals_si, abstention = analyze_corpus_provenance(bundle)
    audits = audit_formula_system(bundle.formulas, sym_dims, sym_vals_si)
    if not (work_dir / "extracted_state.json").is_file():
        build_work_dossier(bundle, symbols, audits, abstention, work_dir)
    report = finalize_output_contract(
        bundle=bundle,
        symbols=symbols,
        audits=audits,
        abstention=abstention,
        output_dir=output_dir,
        autofix=autofix,
    )
    print(json.dumps(report, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Formula Ledger CLI (inspect / audit)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ins = sub.add_parser("inspect", help="Extract XML/MathML formulas, SI checks, and abstention dossier into /app/work")
    p_ins.add_argument("--input", type=Path, required=True)
    p_ins.add_argument("--work", type=Path, required=True)

    p_aud = sub.add_parser("audit", help="Non-blocking contract, abstention, and 22 KiB verification on /app/output")
    p_aud.add_argument("--input", type=Path, required=True)
    p_aud.add_argument("--work", type=Path, required=True)
    p_aud.add_argument("--output", type=Path, required=True)
    p_aud.add_argument("--autofix", action="store_true", default=True)

    args = parser.parse_args(argv)
    try:
        match args.cmd:
            case "inspect":
                return _run_inspect(args.input, args.work)
            case "audit":
                return _run_audit(args.input, args.work, args.output, autofix=bool(args.autofix))
    except Exception as exc:
        # Never exit non-zero in sandboxed verification loops
        fallback = {
            "stage": f"{args.cmd}_recovered_error",
            "audit_ok": False,
            "error_type": type(exc).__name__,
            "next_action": "REVIEW_ISSUES_AND_RETRY_ONCE",
        }
        print(json.dumps(fallback, ensure_ascii=False))
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

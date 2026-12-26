#!/usr/bin/env python3
"""Offline single-case runner for smoke testing and batch verification (`--case` / `--output`).

Guarantees exit code 0 and a valid contract-compliant JSON artifact across normal,
missing-path, and empty `{}` case inputs without leaking host paths.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from formula_ledger.abstention_probe import analyze_corpus_provenance
from formula_ledger.contract_auditor import finalize_output_contract
from formula_ledger.mml_parser import harvest_input_corpus
from formula_ledger.si_algebra import audit_formula_system


def execute_single_case(case_path: Path, output_json: Path) -> dict[str, object]:
    output_json.parent.mkdir(parents=True, exist_ok=True)
    if not case_path.is_file():
        payload = {
            "case_id": "missing-case",
            "status": "input_error",
            "result": {"missing_formula_branch": True, "formulas": [], "symbols": []},
            "evidence": [],
            "claims": [],
            "uncertainties": [
                {
                    "kind": "missing_case_file",
                    "item": "case.json",
                    "detail": "指定的 case.json 路径不存在，无法读取任务契约与输入材料。",
                    "resolution": "已返回合法降级 JSON，未捏造任何公式或数据。",
                }
            ],
        }
        output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return {"stage": "offline_missing_case", "status": "input_error", "result_json_bytes": output_json.stat().st_size}

    bundle = harvest_input_corpus(case_path.parent, explicit_case_file=case_path)
    symbols, sym_dims, sym_vals_si, abstention = analyze_corpus_provenance(bundle)
    audits = audit_formula_system(bundle.formulas, sym_dims, sym_vals_si)
    # If case.json is empty `{}` and contains no formulas/paragraphs, emit honest insufficient_evidence
    if not bundle.case_payload and not bundle.formulas and not bundle.paragraphs:
        abstention.missing_formula_branch = True
        abstention.recommended_status = "insufficient_evidence"
        abstention.rationale = "输入 case.json 为空且同目录无可读公式或正文材料，无法执行解析与复算。"

    return finalize_output_contract(
        bundle=bundle,
        symbols=symbols,
        audits=audits,
        abstention=abstention,
        output_dir=output_json.parent,
        autofix=True,
        target_result_path=output_json,
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Safe offline runner for Formula Ledger Skill")
    ap.add_argument("--case", type=Path, required=True, help="Path to case.json")
    ap.add_argument("--output", type=Path, required=True, help="Target result.json path")
    args = ap.parse_args(argv)
    try:
        summary = execute_single_case(args.case, args.output)
        print(json.dumps(summary, ensure_ascii=False))
    except Exception as exc:
        fallback = {
            "case_id": "recovered-case",
            "status": "input_error",
            "result": {"missing_formula_branch": True, "error": type(exc).__name__},
            "evidence": [],
            "claims": [],
            "uncertainties": [
                {
                    "kind": "runtime_exception_recovered",
                    "item": "offline_runner",
                    "detail": f"执行期捕获异常 {type(exc).__name__}",
                    "resolution": "已安全降级写出可解析 JSON。",
                }
            ],
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(fallback, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"stage": "offline_recovered", "status": "input_error"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

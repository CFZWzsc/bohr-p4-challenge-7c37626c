#!/usr/bin/env python3
"""Three-state resilient wrapper for MathML Symbolic Verifier (normal / missing / empty)."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

PKG_ROOT = Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from mathml_symbolic_verifier import HonestyContractAuditor, prepare_workspace  # noqa: E402


def run_safe_case(case_path: Path, output_json: Path, work_dir: Path | None = None) -> dict:
    output_json.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="msv_safe_") as td:
        wdir = work_dir if work_dir is not None else (Path(td) / "work")
        odir = Path(td) / "out"
        in_dir = case_path.parent if case_path.is_file() else (Path(td) / "missing_in")
        info = prepare_workspace(
            input_dir=in_dir,
            work_dir=wdir,
            out_dir=odir,
            case_override=case_path,
        )
        audit = HonestyContractAuditor().audit(in_dir, wdir, odir, compact=True)
        src_res = odir / "result.json"
        if src_res.is_file():
            shutil.copyfile(src_res, output_json)
        else:
            fallback = {
                "case_id": info.get("case_id", "fallback-case"),
                "status": "input_error",
                "summary": "Safe fallback emitted because result.json could not be materialized.",
                "uncertainties": [
                    {
                        "kind": "safe_wrapper_fallback",
                        "item": str(case_path.name),
                        "detail": "Input case missing or unreadable.",
                        "resolution": "Returned exit code 0 with honest degraded payload.",
                    }
                ],
            }
            output_json.write_text(json.dumps(fallback, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return {"prepare": info, "audit": audit, "output": str(output_json)}


def main() -> int:
    ap = argparse.ArgumentParser(description="Safe single-shot entrypoint for MathML Symbolic Verifier")
    ap.add_argument("--case", type=Path, default=None, help="Path to case.json")
    ap.add_argument("--output", type=Path, default=None, help="Path to output result.json")
    ap.add_argument("--input", type=Path, default=None, help="Optional input directory")
    ap.add_argument("--work", type=Path, default=None, help="Optional scratch work directory")
    ap.add_argument("--out", type=Path, default=None, help="Optional output directory")
    args = ap.parse_args()

    try:
        if args.case is not None and args.output is not None:
            res = run_safe_case(args.case, args.output, work_dir=args.work)
            print(json.dumps(res["prepare"], ensure_ascii=False))
            return 0
        if args.input is not None and args.out is not None:
            wdir = args.work or (args.out / "_work")
            info = prepare_workspace(args.input, wdir, args.out)
            print(json.dumps(info, ensure_ascii=False))
            return 0
        # Default fallback against bundled thermo_mathml_demo sample
        demo_case = PKG_ROOT / "samples" / "thermo_mathml_demo" / "case.json"
        out_p = args.output or (Path.cwd() / "result.json")
        res = run_safe_case(demo_case, out_p, work_dir=args.work)
        print(json.dumps(res["prepare"], ensure_ascii=False))
        return 0
    except Exception as exc:  # noqa: BLE001
        target = args.output or ((args.out / "result.json") if args.out else Path("result.json"))
        target.parent.mkdir(parents=True, exist_ok=True)
        degraded = {
            "case_id": "runtime-exception",
            "status": "input_error",
            "summary": f"Handled exception safely: {type(exc).__name__}",
            "uncertainties": [
                {
                    "kind": "handled_runtime_exception",
                    "item": type(exc).__name__,
                    "detail": str(exc)[:240],
                    "resolution": "Emitted honest degraded result.json and exited 0.",
                }
            ],
        }
        target.write_text(json.dumps(degraded, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": "input_error", "error": type(exc).__name__}))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

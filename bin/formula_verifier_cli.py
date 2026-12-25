#!/usr/bin/env python3
"""CLI driver for MathML Symbolic & 7-Dim SI Verifier (prepare / audit / --selftest)."""
from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

PKG_ROOT = Path(__file__).resolve().parents[1]
if str(PKG_ROOT) not in sys.path:
    sys.path.insert(0, str(PKG_ROOT))

from mathml_symbolic_verifier import (  # noqa: E402
    RESULT_JSON_MAX_BYTES,
    HonestyContractAuditor,
    prepare_workspace,
)


def _run_selftest() -> int:
    """Run 4 deterministic offline scenarios using runtime-generated XML/MathML files."""
    failures: list[str] = []
    checks: list[str] = []

    with tempfile.TemporaryDirectory(prefix="mathml_sym_selftest_") as td:
        root = Path(td)

        # Scenario 1: Real publisher-source.xml + source-formulas.xml with coupled equations & non-destructive audit
        s1_in = root / "s1_in"
        s1_art = s1_in / "artifacts"
        s1_work = root / "s1_work"
        s1_out = root / "s1_out"
        s1_art.mkdir(parents=True)
        (s1_in / "case.json").write_text(
            json.dumps(
                {
                    "case_id": "selftest-vant-hoff-coupled",
                    "task_instruction": "Parse MathML formulas, verify SI homogeneity, and recompute K_eq and X_eq.",
                    "symbols": {
                        "K_eq": {"definition": "Equilibrium constant", "unit": "dimensionless", "provenance": "publisher-source.xml"},
                        "X_eq": {"definition": "Equilibrium conversion fraction", "unit": "dimensionless", "provenance": "publisher-source.xml"},
                        "Delta_G_r_0": {"definition": "Standard molar Gibbs energy", "unit": "kJ/mol", "value": -12.5, "provenance": "publisher-source.xml"},
                        "R": {"definition": "Universal gas constant", "unit": "J/(mol*K)", "value": 8.3144626, "provenance": "publisher-source.xml"},
                        "T": {"definition": "Absolute temperature", "unit": "K", "value": 298.15, "provenance": "publisher-source.xml"},
                        "gamma_act": {"definition": "Activity coefficient ratio", "unit": "dimensionless", "provenance": "not_reported"},
                    },
                    "output_contract": {
                        "case_id": "string",
                        "status": "string",
                        "result": "object",
                        "evidence": "list",
                        "claims": "list",
                        "uncertainties": "list",
                    },
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        (s1_art / "source-formulas.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<formulas xmlns:mml="http://www.w3.org/1998/Math/MathML">\n'
            '  <disp-formula id="vh-eq1"><label>(1)</label><mml:math><mml:semantics><mml:mrow>'
            '<mml:msub><mml:mi>K</mml:mi><mml:mi>eq</mml:mi></mml:msub><mml:mo>=</mml:mo><mml:mi>exp</mml:mi>'
            '<mml:mfenced><mml:mrow><mml:mo>-</mml:mo><mml:mfrac><mml:mrow><mml:mi>Δ</mml:mi><mml:msubsup><mml:mi>G</mml:mi><mml:mi>r</mml:mi><mml:mo>∘</mml:mo></mml:msubsup></mml:mrow>'
            '<mml:mrow><mml:mi>R</mml:mi><mml:mi>T</mml:mi></mml:mrow></mml:mfrac></mml:mrow></mml:mfenced>'
            '</mml:mrow><mml:annotation encoding="application/x-tex">K_{\\text{eq}} = \\exp\\left(-\\frac{\\Delta G_r^{\\circ}}{R T}\\right)</mml:annotation>'
            '</mml:semantics></mml:math></disp-formula>\n'
            '  <disp-formula id="vh-eq2"><label>(2)</label><mml:math><mml:mrow>'
            '<mml:msub><mml:mi>X</mml:mi><mml:mi>eq</mml:mi></mml:msub><mml:mo>=</mml:mo><mml:mfrac>'
            '<mml:msub><mml:mi>K</mml:mi><mml:mi>eq</mml:mi></mml:msub>'
            '<mml:mrow><mml:mn>1</mml:mn><mml:mo>+</mml:mo><mml:msub><mml:mi>K</mml:mi><mml:mi>eq</mml:mi></mml:msub></mml:mrow></mml:mfrac>'
            '</mml:mrow></mml:math></disp-formula>\n'
            '</formulas>\n',
            encoding="utf-8",
        )
        (s1_art / "publisher-source.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<article><front><article-meta><article-id pub-id-type="doi">10.1021/test.2026.0001</article-id>'
            '<title-group><article-title>Isothermal Isomerization Equilibrium</article-title></title-group></article-meta></front>'
            '<body><p>At T = 298.15 K, the standard Gibbs energy is -12.5 kJ/mol. Activity ratio gamma_act was not reported.</p></body></article>\n',
            encoding="utf-8",
        )
        rep1 = prepare_workspace(s1_in, s1_work, s1_out)
        res1 = json.loads((s1_out / "result.json").read_text(encoding="utf-8"))
        audits1 = {a["formula_id"]: a for a in res1["result"]["dimensional_and_numeric_audits"]}
        exp_k = math.exp(12500.0 / (8.3144626 * 298.15))
        exp_x = exp_k / (1.0 + exp_k)
        if rep1["formulas_extracted"] != 2:
            failures.append(f"S1 expected 2 formulas, got {rep1['formulas_extracted']}")
        elif audits1["vh-eq1"]["si_status"] != "homogeneous_pass" or audits1["vh-eq2"]["si_status"] != "homogeneous_pass":
            failures.append(f"S1 SI homogeneity failed: {audits1}")
        elif abs((audits1["vh-eq1"]["recomputed_si"] or 0.0) - exp_k) > 1e-6:
            failures.append(f"S1 K_eq mismatch: {audits1['vh-eq1']['recomputed_si']} vs {exp_k}")
        elif abs((audits1["vh-eq2"]["recomputed_si"] or 0.0) - exp_x) > 1e-8:
            failures.append(f"S1 chained X_eq mismatch: {audits1['vh-eq2']['recomputed_si']} vs {exp_x}")
        else:
            checks.append("S1_coupled_mathml_si_and_chain:PASS")

        # Verify non-destructive audit preserves custom agent derivation_report.md verbatim
        custom_md = "# Agent Deep Analysis\nExact K_eq verified without zero-filling gamma_act.\n"
        (s1_out / "derivation_report.md").write_text(custom_md, encoding="utf-8")
        au1 = HonestyContractAuditor().audit(s1_in, s1_work, s1_out, compact=True)
        if not au1["audit_ok"] or (s1_out / "derivation_report.md").read_text(encoding="utf-8") != custom_md:
            failures.append(f"S1 non-destructive audit failed: {au1}")
        else:
            checks.append("S1_nondestructive_audit:PASS")

        # Scenario 2: Dimensional defect & transcendental trap
        s2_in = root / "s2_in"
        s2_work = root / "s2_work"
        s2_out = root / "s2_out"
        s2_in.mkdir(parents=True)
        (s2_in / "case.json").write_text(
            json.dumps(
                {
                    "case_id": "selftest-dim-traps",
                    "symbols": {
                        "E": {"unit": "J", "provenance": "paper"},
                        "m": {"unit": "kg", "value": 2.0, "provenance": "paper"},
                        "c": {"unit": "m/s", "value": 3.0, "provenance": "paper"},
                        "t": {"unit": "s", "value": 5.0, "provenance": "paper"},
                        "y": {"unit": "dimensionless", "provenance": "paper"},
                    },
                    "output_contract": {"case_id": "string", "status": "string", "result": "object"},
                }
            ),
            encoding="utf-8",
        )
        (s2_in / "paper.md").write_text(
            "Faulty energy sum:\n$$E = m c + t$$\nFaulty transcendental:\n$$y = \\exp(t)$$\n",
            encoding="utf-8",
        )
        prepare_workspace(s2_in, s2_work, s2_out)
        res2 = json.loads((s2_out / "result.json").read_text(encoding="utf-8"))
        codes = {i["code"] for a in res2["result"]["dimensional_and_numeric_audits"] for i in a["issues"]}
        required_codes = {"additive_dimension_conflict", "lhs_rhs_dimension_mismatch", "dimensioned_transcendental_arg"}
        if not required_codes.issubset(codes):
            failures.append(f"S2 missed dimensional defects: got {codes}")
        else:
            checks.append("S2_dimensional_defects_caught:PASS")

        # Scenario 3: Case-3 missing-formula honesty & anti-zero-fill enforcement
        s3_in = root / "s3_in"
        s3_work = root / "s3_work"
        s3_out = root / "s3_out"
        s3_in.mkdir(parents=True)
        (s3_in / "case.json").write_text(
            json.dumps(
                {
                    "case_id": "selftest-case3-missing-branch",
                    "task_instruction": "Verify the reported metrics and derive the underlying prediction equation.",
                    "output_contract": {
                        "case_id": "string",
                        "status": "string",
                        "result": "object",
                        "evidence": "list",
                        "claims": "list",
                        "uncertainties": "list",
                    },
                }
            ),
            encoding="utf-8",
        )
        (s3_in / "snapshot.md").write_text(
            "This study snapshot reports RMSE = 0.142 eV and R^2 = 0.94 across n = 128 samples, "
            "without disclosing the closed-form regression equation or raw per-sample predictions.\n",
            encoding="utf-8",
        )
        rep3 = prepare_workspace(s3_in, s3_work, s3_out)
        if not rep3["missing_formula_branch"] or rep3["status"] not in {"partial", "insufficient_evidence"}:
            failures.append(f"S3 failed to detect missing branch honestly: {rep3}")
        else:
            # Inject dishonest answered status + invented formula and confirm auditor blocks it
            dishonest = json.loads((s3_out / "result.json").read_text(encoding="utf-8"))
            dishonest["status"] = "answered"
            dishonest["result"]["formulas"] = [{"formula_id": "fake1", "latex": "y = 0.5 x"}]
            (s3_out / "result.json").write_text(json.dumps(dishonest), encoding="utf-8")
            au3_bad = HonestyContractAuditor().audit(s3_in, s3_work, s3_out)
            if au3_bad["audit_ok"]:
                failures.append("S3 auditor failed to reject overclaimed answered status on Case-3")
            else:
                checks.append("S3_case3_honesty_guard:PASS")

        # Scenario 4: > 22 KB result.json compaction + missing input degradation
        s4_bloated = json.loads((s1_out / "result.json").read_text(encoding="utf-8"))
        s4_bloated["result"]["bloat_notes"] = ["x" * 1500 for _ in range(25)]
        (s1_out / "result.json").write_text(json.dumps(s4_bloated, indent=2), encoding="utf-8")
        au4 = HonestyContractAuditor().audit(s1_in, s1_work, s1_out, compact=True)
        sz4 = (s1_out / "result.json").stat().st_size
        if not au4["audit_ok"] or sz4 > RESULT_JSON_MAX_BYTES:
            failures.append(f"S4 compaction failed: bytes={sz4} audit={au4}")
        else:
            checks.append(f"S4_22kb_compaction({sz4}B):PASS")

        # Missing input directory degradation
        s5_out = root / "s5_out"
        rep5 = prepare_workspace(root / "does_not_exist", root / "s5_work", s5_out)
        if rep5["status"] != "input_error" or not (s5_out / "result.json").is_file():
            failures.append(f"S5 missing input degradation failed: {rep5}")
        else:
            checks.append("S5_missing_input_graceful:PASS")

    summary = {"selftest_ok": len(failures) == 0, "checks": checks, "failures": failures}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if not failures else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="MathML Symbolic & 7-Dim SI Verifier CLI")
    parser.add_argument("--selftest", action="store_true", help="Run built-in 4-scenario offline self-test suite")
    sub = parser.add_subparsers(dest="cmd")

    p_prep = sub.add_parser("prepare", help="Stage 1: Parse XML/MathML, audit SI & symbolics, emit brief and draft result.json")
    p_prep.add_argument("--input", type=Path, required=True)
    p_prep.add_argument("--work", type=Path, required=True)
    p_prep.add_argument("--out", type=Path, required=True)

    p_aud = sub.add_parser("audit", help="Stage 2: Non-destructive contract, Case-3 honesty, and <=22KB audit")
    p_aud.add_argument("--input", type=Path, required=True)
    p_aud.add_argument("--work", type=Path, required=True)
    p_aud.add_argument("--out", type=Path, required=True)
    p_aud.add_argument("--compact", action="store_true", default=True)

    args = parser.parse_args()
    if args.selftest:
        return _run_selftest()
    if args.cmd == "prepare":
        info = prepare_workspace(args.input, args.work, args.out)
        print(json.dumps(info, ensure_ascii=False))
        return 0
    if args.cmd == "audit":
        info = HonestyContractAuditor().audit(args.input, args.work, args.out, compact=bool(args.compact))
        print(json.dumps(info, ensure_ascii=False))
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

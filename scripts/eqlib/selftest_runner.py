"""Offline multi-scenario Wave-4.5 Turn-1-Complete regression suite for equation-dim-audit."""
from __future__ import annotations

import json
import math
import tempfile
from pathlib import Path
from typing import Any

from .contract_pipeline import RESULT_MAX_BYTES, run_turn1_extract, run_turn4_finalize

_FORBIDDEN_RESIDUES = (
    "【待精译锚点】",
    "baseline_scaffold",
    "No defect-driven entries",
    '"c11_state":"fallback"',
    '"c11_state": "fallback"',
    "O:\\1_SocietyProject",
    "C:\\Users\\",
)


def _assert(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def _check_no_ellipsis_in_quotes(obj: Any, path: str = "$") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if "quote" in k.lower() and isinstance(v, str):
                _assert("..." not in v and "…" not in v, f"Ellipsis detected at {path}.{k}: {v!r}")
            else:
                _check_no_ellipsis_in_quotes(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            _check_no_ellipsis_in_quotes(item, f"{path}[{i}]")


def _check_no_residues(text: str, label: str) -> None:
    for res in _FORBIDDEN_RESIDUES:
        _assert(res not in text, f"Forbidden residue {res!r} found in {label}")


def run_selftest_suite() -> dict[str, Any]:
    """Execute 8 deterministic Wave-4.5 scenarios (Turn-1 complete -> lossless fallback -> single-file enrichment -> finalize)."""
    passed: list[str] = []

    with tempfile.TemporaryDirectory(prefix="eq4_selftest_") as td:
        root = Path(td)

        # Scenario 1: Coupled Hagen-Poiseuille MathML -> Turn-1 standalone complete + lossless finalize + single-file eq4_enrichment.json
        s1_in, s1_wk, s1_out = root / "s1_in", root / "s1_wk", root / "s1_out"
        (s1_in / "artifacts").mkdir(parents=True)
        (s1_in / "case.json").write_text(json.dumps({
            "case_id": "selftest-poiseuille",
            "task_instruction": "Parse hp-eq1, hp-eq2, hp-eq3, verify 7-base SI homogeneity, and recompute exact SI values.",
            "symbols": {
                "R_h": {"definition": "Hydraulic resistance", "unit": "Pa*s/m^3", "provenance": "reported_in_text"},
                "Q": {"unit": "m^3/s", "provenance": "reported_in_text"},
                "tau_w": {"definition": "Wall shear stress", "unit": "Pa", "provenance": "reported_in_text"},
                "mu": {"definition": "Dynamic viscosity", "unit": "mPa*s", "value": 0.89, "provenance": "reported_in_text"},
                "L": {"definition": "Channel length", "unit": "mm", "value": 25.0, "provenance": "reported_in_text"},
                "R": {"definition": "Inner radius", "unit": "um", "value": 50.0, "provenance": "reported_in_text"},
                "Delta_P": {"definition": "Pressure drop", "unit": "kPa", "value": 12.0, "provenance": "reported_in_text"},
                "beta_s": {"definition": "Unmeasured wall slip length", "unit": "m", "provenance": "not_reported"},
            },
            "output_contract": {
                "case_id": "string",
                "status": "string",
                "answer_status": "string",
                "result": "object",
                "evidence": "list",
                "claims": "list",
                "uncertainties": "list",
                "custom_report": {"type": "path", "value": "custom_audit.md"},
            },
        }), encoding="utf-8")
        (s1_in / "artifacts" / "source-formulas.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<formula-set xmlns:mml="http://www.w3.org/1998/Math/MathML">'
            '<disp-formula id="hp-eq1"><label>(1)</label><mml:math>'
            '<mml:msub><mml:mi>R</mml:mi><mml:mi>h</mml:mi></mml:msub><mml:mo>=</mml:mo>'
            '<mml:mfrac><mml:mrow><mml:mn>8</mml:mn><mml:mi>μ</mml:mi><mml:mi>L</mml:mi></mml:mrow>'
            '<mml:mrow><mml:mi>π</mml:mi><mml:msup><mml:mi>R</mml:mi><mml:mn>4</mml:mn></mml:msup></mml:mrow></mml:mfrac>'
            '</mml:math></disp-formula>'
            '<disp-formula id="hp-eq2"><label>(2)</label><mml:math>'
            '<mml:mi>Q</mml:mi><mml:mo>=</mml:mo><mml:mfrac><mml:mrow><mml:mi>Δ</mml:mi><mml:mi>P</mml:mi></mml:mrow>'
            '<mml:msub><mml:mi>R</mml:mi><mml:mi>h</mml:mi></mml:msub></mml:mfrac></mml:math></disp-formula>'
            '<disp-formula id="hp-eq3"><label>(3)</label><mml:math>'
            '<mml:msub><mml:mi>τ</mml:mi><mml:mi>w</mml:mi></mml:msub><mml:mo>=</mml:mo>'
            '<mml:mfrac><mml:mrow><mml:mn>4</mml:mn><mml:mi>μ</mml:mi><mml:mi>Q</mml:mi></mml:mrow>'
            '<mml:mrow><mml:mi>π</mml:mi><mml:msup><mml:mi>R</mml:mi><mml:mn>3</mml:mn></mml:msup></mml:mrow></mml:mfrac>'
            '</mml:math></disp-formula></formula-set>',
            encoding="utf-8",
        )
        (s1_in / "artifacts" / "publisher-source.xml").write_text(
            '<article><front><article-meta><article-id pub-id-type="doi">10.5555/test.hp.01</article-id></article-meta></front>'
            '<body><p>Steady laminar microchannel flow with R = 50.0 um, L = 25.0 mm, Delta_P = 12.0 kPa, mu = 0.89 mPa*s. '
            'The Navier slip length beta_s was not measured.</p></body></article>',
            encoding="utf-8",
        )
        t1 = run_turn1_extract(s1_in, s1_wk, s1_out)
        _assert(t1["status"] == "answered", f"s1 Turn 1 must emit standalone answered, got {t1['status']}")
        _assert((s1_wk / "eq4_mml_manifest.md").is_file() and (s1_wk / "eq4_mml_manifest.md").stat().st_size <= 6500, "manifest missing or >6.5KB")
        chunks = sorted(s1_wk.glob("eq4_formula_chunk_*.md"))
        _assert(len(chunks) >= 1 and all(c.stat().st_size <= 6000 for c in chunks), "chunks missing or >6KB")
        for req_out in (
            "result.json", "derivation_report.md", "extracted_equations.csv",
            "symbol_provenance.csv", "dimensional_verification.csv",
            "mathml_semantics.txt", "run-review.md", "anomaly-report.json", "custom_audit.md",
        ):
            _assert((s1_out / req_out).is_file(), f"Turn-1 standalone missing companion file: {req_out}")
        t1_raw = (s1_out / "result.json").read_text(encoding="utf-8")
        t1_obj = json.loads(t1_raw)
        _assert(t1_obj["status"] == "answered" and t1_obj["answer_status"] == "answered", "Turn-1 status not answered")
        _assert(100 <= len(t1_raw.encode("utf-8")) <= RESULT_MAX_BYTES, "Turn-1 result bytes out of range")

        # Lossless finalize when enrichment is MISSING, then when CORRUPT
        f_miss = run_turn4_finalize(s1_in, s1_wk, s1_out, autofix=True)
        _assert(f_miss["ok"] and f_miss["status"] == "answered" and str(f_miss["next_action"]).startswith("DONE_STOP_NOW"), f"lossless missing failed: {f_miss}")
        _assert(f_miss["contract_verified"] is True and f_miss["all_8_companions_written"] is True and f_miss["notes_merged"] is False, f"missing proof flags bad: {f_miss}")
        _assert(f_miss["preserved_turn1_baseline"] is True, "expected lossless preservation when enrichment absent")
        _assert((s1_out / "result.json").read_text(encoding="utf-8") == t1_raw, "Turn-1 result.json mutated on missing enrichment")

        (s1_wk / "eq4_enrichment.json").write_text("{corrupt bad json !!!", encoding="utf-8")
        f_bad = run_turn4_finalize(s1_in, s1_wk, s1_out, autofix=True)
        _assert(f_bad["ok"] and f_bad["status"] == "answered" and str(f_bad["next_action"]).startswith("DONE_STOP_NOW"), f"lossless corrupt failed: {f_bad}")
        _assert(f_bad["contract_verified"] is True and f_bad["all_8_companions_written"] is True and f_bad["notes_merged"] is False, f"corrupt proof flags bad: {f_bad}")
        _assert(f_bad["preserved_turn1_baseline"] is True, "expected lossless preservation on corrupt enrichment")
        _assert((s1_out / "result.json").read_text(encoding="utf-8") == t1_raw, "Turn-1 result.json mutated on corrupt enrichment")

        # Step-2 Single-file Wave-4.5 enrichment (eq4_enrichment.json including derivation_notes_markdown)
        (s1_wk / "eq4_enrichment.json").write_text(json.dumps({
            "summary": "Verified Hagen-Poiseuille resistance R_h, laminar flow Q, and exact wall shear stress tau_w = 12.0 Pa while preserving beta_s as missing.",
            "missing_formula": False,
            "computability_verdict": "fully_computable_verified",
            "equation_audits": [
                {
                    "formula_id": "hp-eq3",
                    "mathml_structure_verified": True,
                    "derivation_steps": ["Substitute Q = Delta_P / R_h into Eq. (3)", "Viscosity mu and pi cancel yielding tau_w = R * Delta_P / (2 * L) = 12.0 Pa"],
                    "assumptions_and_boundaries": ["steady laminar flow", "incompressible Newtonian fluid", "no-slip wall"],
                    "dimensional_verdict": "homogeneous_pass",
                    "computability_status": "recomputed",
                    "recomputed_value_si": "12.0 Pa",
                    "paper_reported_value": "not_reported",
                    "discrepancy_attribution": "exact_algebraic_closure",
                    "missing_inputs": [],
                    "verbatim_quote": "Steady laminar microchannel flow with R = 50.0 um",
                }
            ],
            "symbol_validations": [
                {"symbol": "Q", "meaning": "Volumetric laminar flow rate", "si_unit": "m^3/s", "audit_note": "Derived from Eq. (2)"}
            ],
            "claims": [{
                "kind": "derived",
                "source_id": "hp-eq3",
                "location": "artifacts/publisher-source.xml#P001",
                "statement": "Wall shear stress cancels dynamic viscosity when expressed via pressure drop and equals 12.0 Pa.",
                "evidence": [{"source_id": "publisher-source.xml", "quote": "Steady laminar microchannel flow with R = 50.0 um"}],
            }],
            "derivation_notes_markdown": (
                "# Microfluidic Poiseuille Derivation Audit\n\n"
                "Preserved MathML `<mfrac>` and `<msup>` trees confirm $R_h = 8\\mu L / (\\pi R^4)$ and $\\tau_w = 12.0\\text{ Pa}$. "
                "Slip length `beta_s` remains missing (`null`).\n"
            ),
        }), encoding="utf-8")
        t4 = run_turn4_finalize(s1_in, s1_wk, s1_out, autofix=True)
        r1_raw = (s1_out / "result.json").read_text(encoding="utf-8")
        r1 = json.loads(r1_raw)
        _assert(t4["ok"] is True and t4["status"] == "answered" and str(t4["next_action"]).startswith("DONE_STOP_NOW"), f"s1 T4 bad: {t4}")
        _assert(t4["contract_verified"] is True and t4["all_8_companions_written"] is True and t4["notes_merged"] is True, f"s1 T4 proof flags bad: {t4}")
        _assert(r1["status"] == "answered" and r1["answer_status"] == "answered", "terminal status sync failed")
        _assert(100 <= t4["result_bytes"] <= RESULT_MAX_BYTES, f"s1 bytes out of range: {t4['result_bytes']}")
        _assert((s1_out / "custom_audit.md").is_file(), "path contract file not materialized")
        _assert("# Microfluidic Poiseuille Derivation Audit" in (s1_out / "derivation_report.md").read_text(encoding="utf-8"), "enrichment prose not merged")
        _assert("eq4_" not in r1_raw, "work artifact name leaked into result.json")
        au_map = {a["formula_id"]: a for a in r1["result"]["dimensional_and_numeric_audits"]}
        _assert(au_map["hp-eq1"]["si_status"] == "homogeneous_pass", "hp-eq1 SI failed")
        _assert(math.isclose(au_map["hp-eq3"]["recomputed_si"], 12.0, rel_tol=1e-6), f"tau_w mismatch: {au_map['hp-eq3']}")
        sym_map = {s["symbol"]: s for s in r1["result"]["symbol_table"]}
        _assert(sym_map["beta_s"]["value"] is None and sym_map["beta_s"]["given_value_or_missing"] == "missing", "beta_s zero-filled")
        _check_no_ellipsis_in_quotes(r1)
        _check_no_residues(r1_raw, "s1/result.json")
        passed.append("S1_turn1_complete_lossless_finalize_and_single_file_enrichment")

        # Scenario 2: Dimensional traps (exp(L), L + t, v = L * t)
        s2_in, s2_wk, s2_out = root / "s2_in", root / "s2_wk", root / "s2_out"
        (s2_in / "artifacts").mkdir(parents=True)
        (s2_in / "input.json").write_text(json.dumps({
            "case_id": "selftest-dim-traps",
            "task_instruction": "Audit dimensional consistency of trap equations.",
            "symbols": {
                "y": {"unit": "1", "provenance": "reported_in_text"},
                "v": {"unit": "m/s", "provenance": "reported_in_text"},
                "L": {"unit": "m", "value": 2.0, "provenance": "reported_in_text"},
                "t": {"unit": "s", "value": 4.0, "provenance": "reported_in_text"},
            },
            "output_contract": {"case_id": "s", "status": "s", "result": "o", "evidence": "l", "claims": "l", "uncertainties": "l"},
        }), encoding="utf-8")
        (s2_in / "artifacts" / "source-formulas.xml").write_text(
            '<formula-set xmlns:mml="http://www.w3.org/1998/Math/MathML">'
            '<disp-formula id="t1"><mml:math><mml:mi>y</mml:mi><mml:mo>=</mml:mo><mml:mi>exp</mml:mi><mml:mo>(</mml:mo><mml:mi>L</mml:mi><mml:mo>)</mml:mo></mml:math></disp-formula>'
            '<disp-formula id="t2"><mml:math><mml:mi>L</mml:mi><mml:mo>=</mml:mo><mml:mi>L</mml:mi><mml:mo>+</mml:mo><mml:mi>t</mml:mi></mml:math></disp-formula>'
            '<disp-formula id="t3"><mml:math><mml:mi>v</mml:mi><mml:mo>=</mml:mo><mml:mi>L</mml:mi><mml:mi>t</mml:mi></mml:math></disp-formula>'
            '</formula-set>',
            encoding="utf-8",
        )
        run_turn1_extract(s2_in, s2_wk, s2_out)
        run_turn4_finalize(s2_in, s2_wk, s2_out)
        r2 = json.loads((s2_out / "result.json").read_text(encoding="utf-8"))
        codes = {iss["code"] for a in r2["result"]["dimensional_and_numeric_audits"] for iss in a["issues"]}
        _assert("TRANSCENDENTAL_ARG_NOT_DIMENSIONLESS" in codes, f"missed exp(L): {codes}")
        _assert("ADDITIVE_DIM_MISMATCH" in codes, f"missed L+t: {codes}")
        _assert("LHS_RHS_DIM_MISMATCH" in codes, f"missed v=L*t: {codes}")
        _assert(r2["status"] == "answered", f"s2 expected terminal answered, got {r2['status']}")
        passed.append("S2_dimensional_traps_and_input_json_topology")

        # Scenario 3: Missing-formula snapshot + hostile 3A trying to fabricate formulas, zero-fill, inject fake DOI & residue
        s3_in, s3_wk, s3_out = root / "s3_in", root / "s3_wk", root / "s3_out"
        s3_in.mkdir(parents=True)
        (s3_in / "case.json").write_text(json.dumps({
            "case_id": "selftest-missing-branch",
            "task_instruction": "Derive the missing governing equation and recompute predictions from raw data.",
            "symbols": {"alpha_x": {"provenance": "not_reported"}},
            "output_contract": {"case_id": "s", "status": "s", "result": "o", "evidence": "l", "claims": "l", "uncertainties": "l"},
        }), encoding="utf-8")
        (s3_in / "paper.md").write_text("The study reported R2 = 0.91 across 48 samples. No formula or raw data was disclosed.\n", encoding="utf-8")
        run_turn1_extract(s3_in, s3_wk, s3_out)
        (s3_wk / "eq4_derivation_audit.json").write_text(json.dumps({
            "summary": "Verified R2 = 0.91 with fake DOI 10.9999/fake.doi and baseline_scaffold",
            "claims": "clobber_string",
            "contract_answers": {"result": "clobber_result_string", "alpha_x": 0},
        }), encoding="utf-8")
        run_turn4_finalize(s3_in, s3_wk, s3_out)
        r3_raw = (s3_out / "result.json").read_text(encoding="utf-8")
        r3_t4 = json.loads(r3_raw)
        _assert(r3_t4["status"] == "answered", f"s3 T4 terminal status should be answered, got {r3_t4['status']}")
        _assert(r3_t4["result"]["missing_formula"] is True, "missing_formula flag lost")
        _assert(r3_t4["result"]["computability_status"] == "missing_formula", "computability_status wrong")
        _assert(r3_t4["result"]["formulas"] == [], "fabricated formulas leaked")
        _assert(isinstance(r3_t4["result"], dict) and isinstance(r3_t4["claims"], list), "string clobbered dict/list slot")
        _assert("10.9999/fake.doi" not in r3_raw, "ungrounded DOI leaked")
        _check_no_residues(r3_raw, "s3/result.json")
        passed.append("S3_missing_formula_honesty_anti_clobber_and_residue_guard")

        # Scenario 4: Nested topology + multi-part 3B stitching + corrupt 3A resilience
        s4_in, s4_wk, s4_out = root / "s4_in", root / "s4_wk", root / "s4_out"
        nested = s4_in / "environment" / "cases" / "C01"
        nested.mkdir(parents=True)
        (nested / "input.json").write_text(json.dumps({
            "case_id": "nested-C01",
            "task_instruction": "Read the material and provide anchored conclusions.",
            "output_contract": {"case_id": "s", "status": "s", "result": "o", "evidence": "l", "claims": "l", "uncertainties": "l"},
        }), encoding="utf-8")
        (nested / "notes.md").write_text("Capacity retention reached 94.5 % after 400 cycles at 25 degC.\n", encoding="utf-8")
        run_turn1_extract(s4_in, s4_wk, s4_out)
        (s4_wk / "eq4_derivation_audit.json").write_text("{corrupt json !!!", encoding="utf-8")
        (s4_wk / "eq4_derivation_notes_part1.md").write_text("# Part 1 Analysis\nRetention verified at 94.5 %.\n", encoding="utf-8")
        (s4_wk / "eq4_derivation_notes_part2.md").write_text("## Part 2 Conditions\nEvaluated over 400 cycles at 25 degC.\n", encoding="utf-8")
        f4 = run_turn4_finalize(s4_in, s4_wk, s4_out)
        after_obj = json.loads((s4_out / "result.json").read_text(encoding="utf-8"))
        rep4 = (s4_out / "derivation_report.md").read_text(encoding="utf-8")
        _assert(f4["ok"] and after_obj["case_id"] == "nested-C01" and after_obj["status"] == "answered", "nested/corrupt 3A failed")
        _assert("# Part 1 Analysis" in rep4 and "## Part 2 Conditions" in rep4, "multi-part 3B stitching failed")
        passed.append("S4_nested_topology_multipart_3B_and_corrupt_3A_resilience")

        # Scenario 5: Heavy 25-equation / 60-symbol stress test -> <= 19,000 B & chunks <= 6,000 B & zero ellipsis
        s5_in, s5_wk, s5_out = root / "s5_in", root / "s5_wk", root / "s5_out"
        (s5_in / "artifacts").mkdir(parents=True)
        syms_heavy = {f"x_{i}": {"definition": f"Long experimental parameter description number {i} measured in triplicate across chambers", "unit": "m", "value": float(i + 1), "provenance": "reported_in_text"} for i in range(60)}
        syms_heavy["u_missing"] = {"definition": "Unreported constant", "unit": "1", "provenance": "not_reported"}
        xml_eqs = "".join(
            f'<disp-formula id="e{i}"><mml:math><mml:mi>y_{i}</mml:mi><mml:mo>=</mml:mo><mml:mfrac><mml:mrow><mml:mi>x_{i}</mml:mi></mml:mrow><mml:mrow><mml:mi>x_{i+1}</mml:mi></mml:mrow></mml:mfrac></mml:math></disp-formula>'
            for i in range(25)
        )
        (s5_in / "case.json").write_text(json.dumps({
            "case_id": "selftest-heavy-budget",
            "task_instruction": "Parse all 25 equations and audit SI dimensions.",
            "symbols": syms_heavy,
            "output_contract": {"case_id": "s", "status": "s", "result": "o", "evidence": "l", "claims": "l", "uncertainties": "l"},
        }), encoding="utf-8")
        (s5_in / "artifacts" / "source-formulas.xml").write_text(
            f'<formula-set xmlns:mml="http://www.w3.org/1998/Math/MathML">{xml_eqs}</formula-set>',
            encoding="utf-8",
        )
        run_turn1_extract(s5_in, s5_wk, s5_out)
        heavy_chunks = sorted(s5_wk.glob("eq4_formula_chunk_*.md"))
        _assert(len(heavy_chunks) >= 2 and all(c.stat().st_size <= 6000 for c in heavy_chunks), "heavy chunks exceeded 6KB")
        f5 = run_turn4_finalize(s5_in, s5_wk, s5_out)
        r5 = json.loads((s5_out / "result.json").read_text(encoding="utf-8"))
        _assert(100 <= f5["result_bytes"] <= RESULT_MAX_BYTES and r5["status"] == "answered", f"heavy payload failed: {f5}")
        _check_no_ellipsis_in_quotes(r5)
        passed.append("S5_heavy_25eq_budget_and_6kb_chunking")

        # Scenario 6: Missing directory -> safe input_error exit 0; empty {} case -> terminal answered with honest insufficient_evidence verdict
        r_miss = run_turn4_finalize(root / "does_not_exist", root / "m_wk", root / "m_out")
        _assert(r_miss["status"] == "input_error", f"missing expected input_error, got {r_miss['status']}")
        s6_in = root / "s6_empty"
        s6_in.mkdir()
        (s6_in / "case.json").write_text("{}\n", encoding="utf-8")
        r_emp = run_turn4_finalize(s6_in, root / "e_wk", root / "e_out")
        e_obj = json.loads((root / "e_out" / "result.json").read_text(encoding="utf-8"))
        _assert(r_emp["status"] == "answered" and e_obj["result"]["derivation_recomputation_verdict"] == "insufficient_evidence", f"empty case bad: {r_emp}")
        passed.append("S6_missing_dir_and_empty_case_recovery")

        # Scenario 7: Thermo standard-state _0, Markdown parameter table harvesting, multi-equality a=b=c, and mover/munderover
        s7_in, s7_wk, s7_out = root / "s7_in", root / "s7_wk", root / "s7_out"
        (s7_in / "artifacts").mkdir(parents=True)
        (s7_in / "case.json").write_text(json.dumps({
            "case_id": "selftest-thermo-table",
            "task_instruction": "Parse th-eq1 and th-eq2, harvest parameter table values, verify SI homogeneity, and recompute.",
            "symbols": {
                "K_eq": {"definition": "Equilibrium constant", "unit": "dimensionless", "provenance": "reported_in_text"},
                "X_eq": {"definition": "Conversion fraction", "unit": "dimensionless", "provenance": "reported_in_text"},
            },
            "output_contract": {"case_id": "s", "status": "s", "result": "o", "evidence": "l", "claims": "l", "uncertainties": "l"},
        }), encoding="utf-8")
        (s7_in / "params.md").write_text(
            "| Symbol | Meaning | Value | Unit |\n"
            "|---|---|---|---|\n"
            "| Delta_G_r_0 | Standard Gibbs energy change | -12.5 | kJ/mol |\n"
            "| R | Molar gas constant | 8.3144626 | J/(mol*K) |\n"
            "| T | Absolute temperature | 298.15 | K |\n",
            encoding="utf-8",
        )
        (s7_in / "artifacts" / "source-formulas.xml").write_text(
            '<formulas xmlns:mml="http://www.w3.org/1998/Math/MathML">'
            '<disp-formula id="th-eq1"><label>(1)</label><mml:math><mml:mrow>'
            '<mml:msub><mml:mi>K</mml:mi><mml:mi>eq</mml:mi></mml:msub><mml:mo>=</mml:mo><mml:mi>exp</mml:mi>'
            '<mml:mfenced><mml:mrow><mml:mo>-</mml:mo><mml:mfrac>'
            '<mml:mrow><mml:mi>Δ</mml:mi><mml:msubsup><mml:mi>G</mml:mi><mml:mi>r</mml:mi><mml:mo>∘</mml:mo></mml:msubsup></mml:mrow>'
            '<mml:mrow><mml:mi>R</mml:mi><mml:mi>T</mml:mi></mml:mrow></mml:mfrac></mml:mrow></mml:mfenced>'
            '</mml:mrow></mml:math></disp-formula>'
            '<disp-formula id="th-eq2"><label>(2)</label><mml:math><mml:mrow>'
            '<mml:msub><mml:mi>X</mml:mi><mml:mi>eq</mml:mi></mml:msub><mml:mo>=</mml:mo>'
            '<mml:mfrac><mml:msub><mml:mi>K</mml:mi><mml:mi>eq</mml:mi></mml:msub>'
            '<mml:mrow><mml:mn>1</mml:mn><mml:mo>+</mml:mo><mml:msub><mml:mi>K</mml:mi><mml:mi>eq</mml:mi></mml:msub></mml:mrow></mml:mfrac>'
            '<mml:mo>=</mml:mo><mml:mfrac><mml:mn>1</mml:mn><mml:mrow><mml:mn>1</mml:mn><mml:mo>+</mml:mo>'
            '<mml:mfrac><mml:mn>1</mml:mn><mml:msub><mml:mi>K</mml:mi><mml:mi>eq</mml:mi></mml:msub></mml:mfrac></mml:mrow></mml:mfrac>'
            '</mml:mrow></mml:math></disp-formula></formulas>',
            encoding="utf-8",
        )
        run_turn1_extract(s7_in, s7_wk, s7_out)
        run_turn4_finalize(s7_in, s7_wk, s7_out)
        r7 = json.loads((s7_out / "result.json").read_text(encoding="utf-8"))
        s7_audits = {a["formula_id"]: a for a in r7["result"]["dimensional_and_numeric_audits"]}
        _assert(s7_audits["th-eq1"]["si_status"] == "homogeneous_pass", f"th-eq1 SI fail: {s7_audits['th-eq1']}")
        _assert(math.isclose(s7_audits["th-eq1"]["recomputed_si"], 154.84788, rel_tol=1e-4), f"K_eq wrong: {s7_audits['th-eq1']}")
        _assert(math.isclose(s7_audits["th-eq2"]["recomputed_si"], 0.99358349, rel_tol=1e-5), f"X_eq wrong: {s7_audits['th-eq2']}")
        passed.append("S7_thermo_std_state_param_table_and_multieq")

        # Scenario 8: Surgical fixes — template JSON exclusion, ZERO /app/work paths in /app/output/*,
        # quality count sync, centered metric quotes (skipping bash lines), prose_metric_checks replacement,
        # and sentence-boundary summary/uncertainty clipping + eq4_prose_checks.json split merge.
        s8_in, s8_wk, s8_out = root / "s8_in", root / "s8_wk", root / "s8_out"
        s8_in.mkdir(parents=True)
        (s8_in / "case.json").write_text(json.dumps({
            "case_id": "selftest-surgical-guards",
            "task_instruction": "Audit reported prose metrics and check for missing formulas.",
            "output_contract": {"case_id": "s", "status": "s", "result": "o", "evidence": "l", "claims": "l", "uncertainties": "l"},
        }), encoding="utf-8")
        (s8_in / "stub.example.json").write_text(json.dumps({"_comment": "Template stub should never be ingested."}), encoding="utf-8")
        (s8_in / "template_stub.json").write_text(json.dumps({"_comment": "Another template stub."}), encoding="utf-8")
        (s8_in / "notes.md").write_text(
            "```bash\npython3 run_demo.py --input /input --out /app/output\n```\n"
            "The calibration repeated five times and the error was below 4 % across trials. "
            "At 298.15 K the transition-state rate constant was k_tst ≈ 0.5418 s^-1 in solvent.\n",
            encoding="utf-8",
        )
        run_turn1_extract(s8_in, s8_wk, s8_out)
        r8_t1 = json.loads((s8_out / "result.json").read_text(encoding="utf-8"))
        _assert("stub.example.json" not in r8_t1["source"]["files"], f"example json ingested: {r8_t1['source']['files']}")
        _assert("template_stub.json" not in r8_t1["source"]["files"], f"template json ingested: {r8_t1['source']['files']}")
        # Centered metric quote must contain k_tst and NOT bash command
        ktst_evs = [e for e in r8_t1["evidence"] if "k_tst" in e.get("source_id", "").lower() or "0.5418" in e.get("quote", "")]
        _assert(ktst_evs and "python3 run_demo.py" not in ktst_evs[0]["quote"], f"metric quote not centered: {ktst_evs}")

        long_summary = (
            "Verified transition-state rate constant k_tst = 0.5418 s^-1 at 298.15 K with exact verbatim source locator. "
            "Template JSON stubs were excluded cleanly from corpus ingestion. "
            "All explicitly reported experimental conditions are anchored verbatim. "
            "Because no structured MathML or LaTeX equation nodes exist in the snapshot, derivation and recomputation are flagged honestly as missing_formula. "
            "Extra filler sentence that should be cleanly dropped on sentence boundary without mid-word clipping when exceeding five hundred fifty characters in length overall for testing."
        )
        (s8_wk / "eq4_derivation_audit.json").write_text(json.dumps({
            "summary": long_summary,
            "missing_formula": True,
            "computability_verdict": "missing_formula_partial",
        }), encoding="utf-8")
        (s8_wk / "eq4_prose_checks.json").write_text(json.dumps({
            "prose_metric_checks": [{
                "metric": "k_tst",
                "reported_value": "0.5418 s^-1",
                "conditions": "298.15 K in solvent",
                "locator": "notes.md#P001",
                "verbatim_quote": "At 298.15 K the transition-state rate constant was k_tst ≈ 0.5418 s^-1 in solvent.",
            }],
            "claims": [{
                "kind": "reported",
                "source_id": "notes.md",
                "location": "notes.md#P001",
                "statement": "Transition-state rate constant k_tst was reported as 0.5418 s^-1 at 298.15 K.",
                "evidence": [{"source_id": "notes.md", "quote": "At 298.15 K the transition-state rate constant was k_tst ≈ 0.5418 s^-1 in solvent."}],
            }],
        }), encoding="utf-8")
        (s8_wk / "eq4_derivation_notes.md").write_text("# Audit Notes\n\nVerified `k_tst ≈ 0.5418 s^-1` at 298.15 K.\n", encoding="utf-8")
        run_turn4_finalize(s8_in, s8_wk, s8_out)
        r8_raw = (s8_out / "result.json").read_text(encoding="utf-8")
        anom8_raw = (s8_out / "anomaly-report.json").read_text(encoding="utf-8")
        r8 = json.loads(r8_raw)
        _assert("eq4_derivation_notes.md" not in r8_raw and "eq4_derivation_notes.md" not in anom8_raw, "phantom /app/work filename leaked into /app/output")
        _assert(r8["verification"]["turn3b_stitched_into"] == "derivation_report.md" and r8["verification"]["turn3b_sections_merged"] == 1, "turn3b stitch metadata missing")
        _assert(r8["quality"]["claims_count"] == len(r8["claims"]), f"stale claims_count: {r8['quality']['claims_count']} != {len(r8['claims'])}")
        _assert(r8["quality"]["evidence_items"] == len(r8["evidence"]), f"stale evidence_items: {r8['quality']['evidence_items']} != {len(r8['evidence'])}")
        _assert(r8["quality"]["uncertainties_count"] == len(r8["uncertainties"]), "stale uncertainties_count")
        _assert(len(r8["result"]["reported_metrics"]) == 1 and r8["result"]["reported_metrics"][0]["metric"] == "k_tst", f"noisy metrics not replaced: {r8['result']['reported_metrics']}")
        _assert(r8["summary"].endswith("."), f"summary clipped mid-sentence: {r8['summary']!r}")
        passed.append("S8_surgical_template_phantom_quality_centered_sentence_guards")

    return {"selftest_ok": True, "scenarios_passed": len(passed), "details": passed}

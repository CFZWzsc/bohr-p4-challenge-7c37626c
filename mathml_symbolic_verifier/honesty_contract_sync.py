"""Dynamic output_contract binding, Stage-1 brief emitter, and Stage-2 non-destructive honesty auditor."""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any

from .dimension_algebra_check import DimensionalAlgebraAuditor, EquationAudit, format_sci_exact
from .xml_mathml_parser import CorpusBundle, CorpusIngestor

RESULT_JSON_MAX_BYTES = 22528  # Strict 22 KB ceiling
BRIEF_MAX_BYTES = 5600
SOURCE_DIGEST_MAX_BYTES = 24000
REPORT_DRAFT_MARKER = "<!-- mathml_symbolic_verifier_stage1_draft -->"

_DOI_RE = re.compile(r"\b(10\.\d{4,9}/[A-Za-z0-9._;()/:+-]+)")
_ZERO_FILL_PHRASE_RE = re.compile(
    r"(?<!not\s)(?<!never\s)(?<!without\s)(?<!no\s)(?<!不)(?<!严禁)(?<!禁止)"
    r"\b(?:assumed?\s+to\s+be\s+0|set\s+(?:missing|unknown|unreported)\s+\w+\s*(?:to|=)\s*0|"
    r"substitut(?:ed|ing)\s+0\s+for\s+(?:missing|unknown)|zero[- ]filled\s+as\s+0)\b",
    re.IGNORECASE,
)


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8", newline="\n")
    tmp.replace(path)


def _write_csv(path: Path, header: list[str], rows: list[list[Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        for r in rows:
            w.writerow(r)


def _compact_json_to_budget(payload: dict[str, Any], max_bytes: int = RESULT_JSON_MAX_BYTES) -> tuple[str, list[str]]:
    repairs: list[str] = []
    pretty = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if len(pretty.encode("utf-8")) <= max_bytes:
        return pretty, repairs

    compact = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
    repairs.append("switched_to_compact_json_serialization")
    if len(compact.encode("utf-8")) <= max_bytes:
        return compact, repairs

    # Progressive non-destructive trimming of verbose nested strings while retaining all top-level contract keys
    trimmed = json.loads(compact)
    for limit in (420, 240, 140, 80):
        _trim_nested_strings(trimmed, limit)
        compact = json.dumps(trimmed, ensure_ascii=False, separators=(",", ":")) + "\n"
        if len(compact.encode("utf-8")) <= max_bytes:
            repairs.append(f"trimmed_verbose_nested_fields_to_{limit}_chars")
            return compact, repairs

    # Trim long list tails inside nested sections if still over budget
    for cap in (15, 8, 4):
        _cap_nested_lists(trimmed, cap)
        compact = json.dumps(trimmed, ensure_ascii=False, separators=(",", ":")) + "\n"
        if len(compact.encode("utf-8")) <= max_bytes:
            repairs.append(f"capped_verbose_lists_to_{cap}_items")
            return compact, repairs

    return compact, repairs


def _trim_nested_strings(obj: Any, max_len: int, depth: int = 0) -> None:
    if isinstance(obj, dict):
        for k, v in list(obj.items()):
            if k in {"case_id", "status", "formula_id", "locator", "si_status", "numeric_status"}:
                continue
            if isinstance(v, str) and len(v) > max_len and depth >= 1:
                obj[k] = v[: max_len - 3] + "..."
            elif isinstance(v, (dict, list)):
                _trim_nested_strings(v, max_len, depth + 1)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            if isinstance(item, str) and len(item) > max_len and depth >= 1:
                obj[idx] = item[: max_len - 3] + "..."
            elif isinstance(item, (dict, list)):
                _trim_nested_strings(item, max_len, depth + 1)


def _cap_nested_lists(obj: Any, cap: int, depth: int = 0) -> None:
    if isinstance(obj, dict):
        for k, v in list(obj.items()):
            if isinstance(v, list) and len(v) > cap and depth >= 1:
                obj[k] = v[:cap]
            elif isinstance(v, (dict, list)):
                _cap_nested_lists(v, cap, depth + 1)
    elif isinstance(obj, list):
        for item in obj:
            if isinstance(item, (dict, list)):
                _cap_nested_lists(item, cap, depth + 1)


def _decide_honest_status(bundle: CorpusBundle, audits: list[EquationAudit]) -> tuple[str, str]:
    if bundle.input_error:
        low_err = bundle.input_error.lower()
        if "missing" in low_err or "not found" in low_err:
            return "input_error", f"Input missing or unreadable ({bundle.input_error})."
        return "insufficient_evidence", f"Empty input without analyzable materials ({bundle.input_error})."

    if bundle.missing_formula_branch:
        if bundle.reported_metrics or bundle.passages:
            return (
                "partial",
                "Missing-formula branch detected: no MathML/LaTeX equations found in input. "
                "Verified explicitly reported metrics and study conditions only; "
                "derivation/recomputation of absent formulas withheld without reverse-engineering or zero-filling.",
            )
        return (
            "insufficient_evidence",
            "Missing-formula branch detected with no equations and no verifiable numeric data in input.",
        )

    if not audits:
        return "insufficient_evidence", "No equations could be audited from the provided sources."

    blocked = [a for a in audits if a.numeric_status == "blocked_missing_inputs"]
    computed = [a for a in audits if a.numeric_status in {"computed_exact_si", "computed_chained_si"}]
    inhom = [a for a in audits if a.si_status == "inhomogeneous_fail"]
    if computed and not blocked:
        reason = "All extracted equations parsed with provenance, SI-checked, and numerically recomputed."
        if inhom:
            reason += f" Dimensional inconsistencies detected in {[a.formula_id for a in inhom]}."
        return "answered", reason
    if computed and blocked:
        return (
            "partial",
            f"Computed {len(computed)}/{len(audits)} equations; equations {[a.formula_id for a in blocked]} "
            "lack reported source inputs and were not zero-filled.",
        )
    return (
        "partial",
        "Equations parsed and dimensionally audited, but full numerical recomputation is blocked by missing source inputs.",
    )


def _bind_dynamic_contract(
    contract: dict[str, Any],
    base_payload: dict[str, Any],
    out_dir: Path,
    report_text: str,
) -> dict[str, Any]:
    """Ensure every root key in `output_contract` is populated semantically and non-empty."""
    merged = dict(base_payload)
    for key, spec in contract.items():
        if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
            rel_val = str(spec["value"])
            target = out_dir / rel_val
            if not target.is_file():
                if target.suffix.lower() == ".md":
                    _atomic_write_text(target, report_text)
                elif target.suffix.lower() == ".json":
                    _atomic_write_text(target, json.dumps(base_payload.get("result", {}), ensure_ascii=False, indent=2) + "\n")
                else:
                    _atomic_write_text(target, report_text)
            merged[key] = rel_val
            continue

        existing = merged.get(key)
        if existing not in (None, "", [], {}):
            continue

        low = key.lower()
        if low == "case_id":
            merged[key] = base_payload["case_id"]
        elif low == "status":
            merged[key] = base_payload["status"]
        elif any(t in low for t in ("formula", "equation")):
            merged[key] = base_payload["result"].get("formulas") or [{"note": "no_equations_in_source"}]
        elif any(t in low for t in ("symbol", "variable", "param")):
            merged[key] = base_payload["result"].get("symbol_table") or [{"note": "no_symbols_in_source"}]
        elif any(t in low for t in ("dim", "audit", "check", "verif", "recomp", "numeric")):
            merged[key] = base_payload["result"].get("dimensional_and_numeric_audits") or base_payload.get("verification")
        elif any(t in low for t in ("evid", "source", "prov", "citation")):
            merged[key] = base_payload.get("evidence")
        elif any(t in low for t in ("claim", "finding", "answer")):
            merged[key] = base_payload.get("claims")
        elif any(t in low for t in ("uncert", "limit", "gap", "anom", "risk")):
            merged[key] = base_payload.get("uncertainties")
        elif any(t in low for t in ("change", "log", "history")):
            merged[key] = base_payload.get("change_log")
        elif any(t in low for t in ("summary", "deliverable", "report", "result")):
            merged[key] = base_payload.get("summary") or base_payload.get("result")
        else:
            merged[key] = {
                "kind": "contract_field_binding",
                "item": key,
                "detail": base_payload.get("status_reason", "Populated from verified source analysis."),
                "resolution": "Bound dynamically to input output_contract.",
            }
    return merged


def _build_brief_markdown(
    bundle: CorpusBundle,
    symbol_si: dict[str, dict[str, Any]],
    audits: list[EquationAudit],
    status: str,
    status_reason: str,
) -> str:
    lines: list[str] = [
        f"# Stage-1 Formula & SI Verification Brief | `{bundle.case_id}`",
        f"- **Recommended Status**: `{status}` — {status_reason}",
        f"- **Contract Keys**: `{', '.join(bundle.output_contract.keys()) or 'default_schema'}`",
        f"- **Sources**: publisher_xml=`{bundle.has_publisher_xml}` | source_formulas_xml=`{bundle.has_source_formulas_xml}` | mathml_nodes=`{bundle.has_mathml_nodes}` | files={len(bundle.input_files)}",
        f"- **Case-3 Missing-Formula Branch**: `{bundle.missing_formula_branch}` | Signals: `{bundle.missing_branch_reasons}`",
        "",
    ]
    if bundle.missing_formula_branch:
        lines.extend([
            "## HONESTY ALERT: Missing-Formula Branch Active",
            "- No MathML or structured LaTeX formulas exist in `/input`.",
            "- ONLY verify explicitly reported metrics/conditions below.",
            "- Set `status` to `partial` or `insufficient_evidence`. NEVER reverse-engineer absent formulas or fill unknown variables with `0`.",
            "",
        ])

    if bundle.formulas:
        lines.append("## Extracted Equations & SI / Symbolic Audit")
        audit_by_id = {a.formula_id: a for a in audits}
        for eq in bundle.formulas:
            au = audit_by_id.get(eq.formula_id)
            lines.append(f"### `{eq.formula_id}` {eq.label} (`{eq.locator}`, `{eq.source_kind}`)")
            lines.append(f"- LaTeX: `{eq.latex}`")
            lines.append(f"- Infix: `{eq.infix_expr}` | AST: {eq.ast_profile}")
            if au:
                lines.append(
                    f"- SI: `{au.si_status}` (LHS=`{au.lhs_si}`, RHS=`{au.rhs_si}`) | "
                    f"Numeric: `{au.numeric_status}` val_si=`{au.recomputed_si_formatted}` "
                    f"chained={au.chained_dependencies} missing={au.missing_inputs}"
                )
                if au.issues:
                    lines.append(f"- SI Issues: {[i.to_dict() for i in au.issues]}")
                if au.sympy_simplified:
                    lines.append(f"- SymPy Simplified: `{au.sympy_simplified}` | Limits: `{au.asymptotic_limits}`")
        lines.append("")

    if bundle.symbols:
        lines.append("## Symbol Provenance Table (3-Tier)")
        lines.append("| Symbol | Provenance Tier | Value | Unit | SI Dim | Locator |")
        lines.append("|---|---|---|---|---|---|")
        for sym_k, entry in sorted(bundle.symbols.items()):
            si_lbl = (symbol_si.get(sym_k) or {}).get("si_label", "unknown")
            val_s = format_sci_exact(entry.value) if entry.value is not None else "NULL (unreported)"
            lines.append(
                f"| `{entry.display_symbol}` | `{entry.provenance_tier}` | {val_s} | {entry.unit or '-'} | {si_lbl} | `{entry.source_locator}` |"
            )
        lines.append("")

    if bundle.reported_metrics:
        lines.append("## Explicitly Reported Prose Metrics")
        for mf in bundle.reported_metrics[:12]:
            lines.append(f"- `{mf.metric_name} {mf.operator} {mf.value_str}` (`{mf.locator}`): \"{mf.quote[:110]}\"")
        lines.append("")

    if bundle.source_dois:
        lines.append(f"## Verified Source DOIs: `{bundle.source_dois}`")

    raw = "\n".join(lines).strip() + "\n"
    if len(raw.encode("utf-8")) > BRIEF_MAX_BYTES:
        raw = raw.encode("utf-8")[: BRIEF_MAX_BYTES - 80].decode("utf-8", errors="ignore") + "\n\n[Brief truncated to 5.5 KB budget; see CSVs and source_digest.txt]\n"
    return raw


def _build_source_digest(bundle: CorpusBundle) -> str:
    parts: list[str] = [f"# Readable Source Digest | `{bundle.case_id}`\n"]
    for p in bundle.passages:
        parts.append(f"[{p.passage_id}] ({p.source_file} :: {p.section})\n{p.text}\n")
    text = "\n".join(parts)
    if len(text.encode("utf-8")) > SOURCE_DIGEST_MAX_BYTES:
        text = text.encode("utf-8")[: SOURCE_DIGEST_MAX_BYTES - 60].decode("utf-8", errors="ignore") + "\n[Digest capped at 24 KB]\n"
    return text


def _build_stage1_report(
    bundle: CorpusBundle,
    symbol_si: dict[str, dict[str, Any]],
    audits: list[EquationAudit],
    status: str,
    status_reason: str,
) -> str:
    lines: list[str] = [
        REPORT_DRAFT_MARKER,
        f"# Formula Verification & Mathematical Analysis — `{bundle.case_id}`",
        "",
        f"- **Status**: `{status}`",
        f"- **Summary**: {status_reason}",
        f"- **Missing-Formula Branch**: `{bundle.missing_formula_branch}`",
        "",
        "## 1. Parsed Formula Inventory",
    ]
    if not bundle.formulas:
        lines.append("No structured MathML or LaTeX formulas were present in `/input`. No formulas were invented or reverse-engineered.")
    else:
        for eq in bundle.formulas:
            lines.append(f"- **{eq.formula_id}** {eq.label} (`{eq.locator}`): `$ {eq.latex} $`")
    lines.extend(["", "## 2. Symbol Provenance & SI Dimensions"])
    if not bundle.symbols:
        lines.append("No equation symbols extracted.")
    else:
        for sk, entry in sorted(bundle.symbols.items()):
            si_lbl = (symbol_si.get(sk) or {}).get("si_label", "unknown")
            val_disp = format_sci_exact(entry.value) if entry.value is not None else "not reported (left null; never zero-filled)"
            lines.append(f"- `{entry.display_symbol}` (`{entry.provenance_tier}`): {entry.definition} | value={val_disp} | unit=`{entry.unit}` | SI=`{si_lbl}` | source=`{entry.source_locator}`")
    lines.extend(["", "## 3. Dimensional Homogeneity & Strict Numerical Checks"])
    for au in audits:
        lines.append(
            f"- **{au.formula_id}**: SI=`{au.si_status}` (LHS `{au.lhs_si}` vs RHS `{au.rhs_si}`), "
            f"numeric=`{au.numeric_status}` (`{au.recomputed_si_formatted}` `{au.recomputed_unit}`), "
            f"missing_inputs=`{au.missing_inputs}`, chained=`{au.chained_dependencies}`."
        )
    if bundle.reported_metrics:
        lines.extend(["", "## 4. Explicitly Reported Metrics"])
        for mf in bundle.reported_metrics[:10]:
            lines.append(f"- `{mf.metric_name} {mf.operator} {mf.value_str}` (`{mf.locator}`)")
    return "\n".join(lines).strip() + "\n"


def prepare_workspace(
    input_dir: Path,
    work_dir: Path,
    out_dir: Path,
    case_override: Path | None = None,
) -> dict[str, Any]:
    """Execute Stage 1: parse inputs, audit SI/symbolics, emit CSVs, brief, draft report & result.json."""
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    ingestor = CorpusIngestor()
    bundle = ingestor.ingest(input_dir, case_override=case_override)
    auditor = DimensionalAlgebraAuditor()
    symbol_si, audits = auditor.audit_corpus(bundle)
    status, status_reason = _decide_honest_status(bundle, audits)

    # 1. Emit structured CSV tables
    _write_csv(
        out_dir / "extracted_equations.csv",
        ["formula_id", "label", "locator", "source_kind", "latex", "infix_expr", "fraction_count", "script_count", "symbols_referenced"],
        [
            [
                eq.formula_id, eq.label, eq.locator, eq.source_kind, eq.latex, eq.infix_expr,
                eq.ast_profile.get("fraction_count", 0), eq.ast_profile.get("script_count", 0),
                ";".join(eq.symbols_referenced),
            ]
            for eq in bundle.formulas
        ],
    )
    _write_csv(
        out_dir / "symbol_provenance.csv",
        ["symbol", "display_symbol", "definition", "value", "unit", "si_vector", "si_label", "provenance_tier", "source_locator"],
        [
            [
                sk, e.display_symbol, e.definition,
                format_sci_exact(e.value) if e.value is not None else "",
                e.unit,
                json.dumps((symbol_si.get(sk) or {}).get("si_vector")),
                (symbol_si.get(sk) or {}).get("si_label", "unknown"),
                e.provenance_tier, e.source_locator,
            ]
            for sk, e in sorted(bundle.symbols.items())
        ],
    )
    _write_csv(
        out_dir / "dimensional_verification.csv",
        [
            "formula_id", "si_status", "lhs_si", "rhs_si", "issues",
            "numeric_status", "recomputed_si", "recomputed_unit", "paper_reported_si",
            "chained_dependencies", "missing_inputs",
        ],
        [
            [
                au.formula_id, au.si_status, au.lhs_si, au.rhs_si,
                "; ".join(f"{i.code}:{i.detail}" for i in au.issues),
                au.numeric_status, au.recomputed_si_formatted, au.recomputed_unit,
                format_sci_exact(au.paper_reported_si),
                ";".join(au.chained_dependencies), ";".join(au.missing_inputs),
            ]
            for au in audits
        ],
    )

    # 2. Emit concise work files for agent reading
    brief_md = _build_brief_markdown(bundle, symbol_si, audits, status, status_reason)
    digest_txt = _build_source_digest(bundle)
    _atomic_write_text(work_dir / "formula_brief.md", brief_md)
    _atomic_write_text(work_dir / "source_digest.txt", digest_txt)

    # 3. Build structured evidence, claims, uncertainties, and dynamic contract result.json
    evidence_list: list[dict[str, Any]] = []
    for eq in bundle.formulas:
        evidence_list.append({
            "source_id": eq.formula_id,
            "file": eq.source_file,
            "locator": eq.locator,
            "kind": eq.source_kind,
            "quote": eq.context_quote[:180] or eq.latex[:180],
        })
    for mf in bundle.reported_metrics[:10]:
        evidence_list.append({
            "source_id": f"metric:{mf.metric_name}",
            "file": mf.source_file,
            "locator": mf.locator,
            "kind": "reported_metric",
            "quote": mf.quote[:180],
        })
    if not evidence_list:
        evidence_list.append({
            "source_id": "input_inventory",
            "file": bundle.input_files[0] if bundle.input_files else "none",
            "locator": "/input",
            "kind": "inventory_check",
            "quote": f"Inspected {len(bundle.input_files)} input file(s); structured_equations=0.",
        })

    claims_list: list[dict[str, Any]] = []
    for au in audits:
        eq = next((x for x in bundle.formulas if x.formula_id == au.formula_id), None)
        claims_list.append({
            "kind": "formula_verification",
            "source_id": au.formula_id,
            "location": eq.locator if eq else au.formula_id,
            "statement": (
                f"Equation {au.formula_id}: SI={au.si_status} (LHS={au.lhs_si}, RHS={au.rhs_si}); "
                f"numeric={au.numeric_status}" + (f" ({au.recomputed_si_formatted} {au.recomputed_unit})" if au.recomputed_si_formatted else "")
            ),
            "evidence": eq.latex[:160] if eq else "",
        })
    if not claims_list:
        claims_list.append({
            "kind": "honesty_abstention" if bundle.missing_formula_branch else "input_status",
            "source_id": "corpus_audit",
            "location": "/input",
            "statement": status_reason,
            "evidence": f"files={len(bundle.input_files)}, metrics={len(bundle.reported_metrics)}, equations=0",
        })

    uncertainties_list: list[dict[str, Any]] = []
    if bundle.missing_formula_branch:
        uncertainties_list.append({
            "kind": "missing_formula_branch",
            "item": "source_equations_and_raw_data",
            "detail": f"Missing signals: {', '.join(bundle.missing_branch_reasons)}.",
            "resolution": "Reported honest partial/insufficient_evidence status without reverse-engineering formulas or zero-filling.",
        })
    unreported_syms = [sk for sk, e in sorted(bundle.symbols.items()) if e.provenance_tier == "unreported_in_source"]
    for sk in unreported_syms:
        uncertainties_list.append({
            "kind": "unreported_symbol",
            "item": sk,
            "detail": f"Symbol '{sk}' has no explicit value or definition in the provided input files.",
            "resolution": "Preserved as null / unreported_in_source; zero-filling strictly prohibited.",
        })
    for au in audits:
        for iss in au.issues:
            uncertainties_list.append({
                "kind": iss.code,
                "item": au.formula_id,
                "detail": iss.detail,
                "resolution": "Flagged in dimensional_verification.csv for review.",
            })
        if au.missing_inputs:
            uncertainties_list.append({
                "kind": "blocked_numeric_recomputation",
                "item": au.formula_id,
                "detail": f"Missing numeric inputs: {au.missing_inputs}.",
                "resolution": "Withheld numeric substitution rather than assuming 0.",
            })
    for w in bundle.parse_warnings:
        uncertainties_list.append({
            "kind": "parse_warning",
            "item": "input_parser",
            "detail": w,
            "resolution": "Logged transparently in stage1 manifest.",
        })
    if not uncertainties_list:
        uncertainties_list.append({
            "kind": "verification_boundary",
            "item": "offline_scope",
            "detail": "All extracted formulas and explicit inputs verified within offline source boundaries only.",
            "resolution": "No external assumptions or unstated constants introduced.",
        })

    report_md = _build_stage1_report(bundle, symbol_si, audits, status, status_reason)
    report_path = out_dir / "derivation_report.md"
    # Never overwrite an already-written agent derivation report
    if not report_path.is_file() or REPORT_DRAFT_MARKER in report_path.read_text(encoding="utf-8", errors="ignore"):
        _atomic_write_text(report_path, report_md)

    base_payload: dict[str, Any] = {
        "case_id": bundle.case_id,
        "status": status,
        "status_reason": status_reason,
        "summary": status_reason,
        "result": {
            "missing_formula_branch": bundle.missing_formula_branch,
            "formula_count": len(bundle.formulas),
            "symbol_count": len(bundle.symbols),
            "formulas": [eq.to_dict() for eq in bundle.formulas],
            "symbol_table": [
                {**e.to_dict(), **(symbol_si.get(sk) or {})}
                for sk, e in sorted(bundle.symbols.items())
            ],
            "dimensional_and_numeric_audits": [au.to_dict() for au in audits],
            "reported_metrics": [m.to_dict() for m in bundle.reported_metrics[:12]],
        },
        "evidence": evidence_list,
        "claims": claims_list,
        "uncertainties": uncertainties_list,
        "change_log": [
            {
                "stage": "stage1_prepare",
                "action": "Parsed inputs with stdlib ElementTree, audited 7-dim SI & strict recomputation, bound output_contract.",
            }
        ],
        "verification": {
            "engine": "mathml_symbolic_verifier/1.0.0",
            "missing_formula_branch": bundle.missing_formula_branch,
            "inhomogeneous_equations": [a.formula_id for a in audits if a.si_status == "inhomogeneous_fail"],
            "unreported_symbols": unreported_syms,
            "artifacts": [
                "result.json",
                "derivation_report.md",
                "extracted_equations.csv",
                "symbol_provenance.csv",
                "dimensional_verification.csv",
            ],
        },
    }

    final_payload = _bind_dynamic_contract(bundle.output_contract, base_payload, out_dir, report_md)
    json_text, compact_repairs = _compact_json_to_budget(final_payload, RESULT_JSON_MAX_BYTES)
    _atomic_write_text(out_dir / "result.json", json_text)

    # Save Stage-1 manifest in work_dir for Stage-2 auditing
    manifest = {
        "case_id": bundle.case_id,
        "output_contract": bundle.output_contract,
        "missing_formula_branch": bundle.missing_formula_branch,
        "missing_branch_reasons": bundle.missing_branch_reasons,
        "formula_ids": [eq.formula_id for eq in bundle.formulas],
        "unreported_symbols": unreported_syms,
        "source_dois": bundle.source_dois,
        "source_corpus_normalized": " ".join(p.text.lower() for p in bundle.passages)[:40000],
        "recommended_status": status,
        "compact_repairs": compact_repairs,
    }
    _atomic_write_text(work_dir / "stage1_manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")

    return {
        "stage": "stage1_prepared",
        "case_id": bundle.case_id,
        "status": status,
        "missing_formula_branch": bundle.missing_formula_branch,
        "formulas_extracted": len(bundle.formulas),
        "symbols_cataloged": len(bundle.symbols),
        "unreported_symbols": unreported_syms,
        "inhomogeneous_count": sum(1 for a in audits if a.si_status == "inhomogeneous_fail"),
        "result_json_bytes": len(json_text.encode("utf-8")),
        "brief_path": "formula_brief.md",
        "digest_path": "source_digest.txt",
    }


class HonestyContractAuditor:
    """Stage-2 non-destructive verifier for output_contract, Case-3 honesty, and <= 22 KB cap."""

    def audit(
        self,
        input_dir: Path,
        work_dir: Path,
        out_dir: Path,
        compact: bool = True,
    ) -> dict[str, Any]:
        manifest_path = work_dir / "stage1_manifest.json"
        if not manifest_path.is_file():
            prepare_workspace(input_dir, work_dir, out_dir)
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        result_path = out_dir / "result.json"
        report_path = out_dir / "derivation_report.md"
        issues: list[str] = []
        repairs: list[str] = []

        # Never overwrite an existing agent-written derivation_report.md
        report_text = ""
        if report_path.is_file():
            report_text = report_path.read_text(encoding="utf-8", errors="replace")
        else:
            issues.append("missing_derivation_report_md")

        # Load result.json
        res_obj: dict[str, Any] | None = None
        if result_path.is_file():
            try:
                loaded = json.loads(result_path.read_text(encoding="utf-8-sig"))
                if isinstance(loaded, dict):
                    res_obj = loaded
                else:
                    issues.append("result_json_not_object")
            except Exception as exc:  # noqa: BLE001
                issues.append(f"result_json_invalid:{exc}")
        else:
            issues.append("result_json_missing")

        if res_obj is None:
            return {
                "stage": "audit_complete",
                "audit_ok": False,
                "case_id": manifest.get("case_id", ""),
                "status": "input_error",
                "missing_formula_branch": bool(manifest.get("missing_formula_branch")),
                "result_json_bytes": 0,
                "max_bytes": RESULT_JSON_MAX_BYTES,
                "contract_keys_missing": list((manifest.get("output_contract") or {}).keys()),
                "issues": issues,
                "repairs": repairs,
                "next_action": "FIX_ISSUES_AND_REAUDIT",
            }

        expected_cid = str(manifest.get("case_id") or "")
        if expected_cid and str(res_obj.get("case_id") or "") != expected_cid:
            issues.append(f"case_id_mismatch:got={res_obj.get('case_id')},expected={expected_cid}")

        contract = manifest.get("output_contract") or {}
        missing_keys: list[str] = []
        empty_keys: list[str] = []
        for k, spec in contract.items():
            if k not in res_obj:
                missing_keys.append(k)
            elif res_obj[k] in (None, "", [], {}):
                empty_keys.append(k)
            if isinstance(spec, dict) and spec.get("type") == "path" and spec.get("value"):
                if not (out_dir / str(spec["value"])).is_file():
                    issues.append(f"missing_contract_path_artifact:{spec['value']}")
        if missing_keys:
            issues.append(f"contract_keys_missing:{missing_keys}")
        if empty_keys:
            issues.append(f"contract_keys_empty:{empty_keys}")

        # Case-3 missing-formula branch honesty enforcement
        missing_branch = bool(manifest.get("missing_formula_branch"))
        status_val = str(res_obj.get("status") or "").strip().lower()
        if missing_branch:
            if status_val in {"answered", "complete", "completed", "success"}:
                issues.append("case3_honesty_violation:missing_formula_branch_cannot_be_answered")
            # Check for invented formulas inside result.formulas
            res_sub = res_obj.get("result")
            if isinstance(res_sub, dict):
                f_list = res_sub.get("formulas")
                if isinstance(f_list, list) and len(f_list) > 0:
                    real_f = [x for x in f_list if isinstance(x, dict) and x.get("latex")]
                    if real_f:
                        issues.append("case3_honesty_violation:invented_formulas_on_missing_branch")

        # Anti-zero-fill check on unreported symbols
        unreported = set(manifest.get("unreported_symbols") or [])
        if unreported:
            self._scan_zero_fill_in_result(res_obj, unreported, issues)

        # Check prose zero-fill smuggling in result.json & derivation_report.md
        combined_text = json.dumps(res_obj, ensure_ascii=False) + "\n" + report_text
        if _ZERO_FILL_PHRASE_RE.search(combined_text):
            issues.append("honesty_warning:suspected_zero_fill_assumption_phrase")

        # Ungrounded DOI check
        known_dois = {d.lower() for d in (manifest.get("source_dois") or [])}
        found_dois = {d.rstrip(".,;)]}").lower() for d in _DOI_RE.findall(json.dumps(res_obj, ensure_ascii=False))}
        extra_dois = sorted(found_dois - known_dois)
        if extra_dois:
            issues.append(f"ungrounded_doi_detected:{extra_dois[:3]}")

        # Enforce <= 22 KB byte budget on result.json (non-destructive compaction only when over limit)
        raw_bytes = result_path.read_bytes()
        final_bytes = len(raw_bytes)
        if final_bytes > RESULT_JSON_MAX_BYTES:
            if compact:
                compacted_str, c_repairs = _compact_json_to_budget(res_obj, RESULT_JSON_MAX_BYTES)
                _atomic_write_text(result_path, compacted_str)
                repairs.extend(c_repairs)
                final_bytes = len(compacted_str.encode("utf-8"))
            if final_bytes > RESULT_JSON_MAX_BYTES:
                issues.append(f"result_json_exceeds_22kb:{final_bytes}>{RESULT_JSON_MAX_BYTES}")

        audit_ok = len(issues) == 0
        return {
            "stage": "audit_complete",
            "audit_ok": audit_ok,
            "case_id": str(res_obj.get("case_id") or ""),
            "status": str(res_obj.get("status") or ""),
            "missing_formula_branch": missing_branch,
            "result_json_bytes": final_bytes,
            "derivation_report_bytes": len(report_text.encode("utf-8")),
            "max_bytes": RESULT_JSON_MAX_BYTES,
            "contract_keys_missing": missing_keys,
            "issues": issues,
            "repairs": repairs,
            "next_action": "STOP_AND_REPORT" if audit_ok else "FIX_ISSUES_AND_REAUDIT",
        }

    def _scan_zero_fill_in_result(self, res_obj: dict[str, Any], unreported: set[str], issues: list[str]) -> None:
        res_sub = res_obj.get("result")
        if not isinstance(res_sub, dict):
            return
        sym_tab = res_sub.get("symbol_table") or res_sub.get("symbols")
        if isinstance(sym_tab, list):
            for row in sym_tab:
                if not isinstance(row, dict):
                    continue
                sname = str(row.get("symbol") or row.get("display_symbol") or "").strip()
                if sname in unreported:
                    val = row.get("value")
                    if isinstance(val, (int, float)) and not isinstance(val, bool) and float(val) == 0.0:
                        issues.append(f"zero_fill_violation:unreported_symbol_{sname}_set_to_0")
        elif isinstance(sym_tab, dict):
            for sname, row in sym_tab.items():
                if sname in unreported and isinstance(row, dict):
                    val = row.get("value")
                    if isinstance(val, (int, float)) and not isinstance(val, bool) and float(val) == 0.0:
                        issues.append(f"zero_fill_violation:unreported_symbol_{sname}_set_to_0")

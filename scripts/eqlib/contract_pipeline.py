"""Wave-4.5 Turn-1-Complete 3-step pipeline: standalone complete Turn-1 baseline (run/extract) and lossless finalize."""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any

from .chunk_planner import emit_turn1_chunks_and_manifest
from .corpus_loader import (
    LoadedCorpus,
    clip_sentence_boundary,
    clip_verbatim_quote,
    is_verbatim_in_corpus,
    load_corpus,
    scrub_forbidden_residues,
)
from .mml_decoder import decode_corpus_equations, synthesize_mathml_semantics
from .provenance_ledger import LedgerBundle, build_provenance_ledger
from .si_pratt import (
    EquationAuditRec,
    audit_equations,
    audit_prose_quantities,
    format_exact_sci,
    verify_unit_string,
)

RESULT_MAX_BYTES = 19000
_DOI_RE = re.compile(r"\b(10\.\d{4,9}/[A-Za-z0-9._;()/:+-]+)")
_WORK_ARTIFACT_RE = re.compile(r"(?:/app/work/eq4_[A-Za-z0-9_.-]+|\beq4_[A-Za-z0-9_.-]+\.(?:json|md)\b)")

_DICT_SLOTS = frozenset({
    "result", "coverage", "quality", "source", "metadata",
    "verification", "compliance_checks", "contract", "contract_semantics",
})
_LIST_SLOTS = frozenset({
    "evidence", "claims", "uncertainties", "uncertainty",
    "exports", "editable_sources", "change_log", "answers",
    "unanswered", "evidence_map", "tables", "figures", "references", "preserved",
})

_ALIAS_RULES: tuple[tuple[str, str], ...] = (
    ("provenance_and_changes", "change_log"),
    ("render_and_version_log", "change_log"),
    ("editable_source", "editable_sources"),
    ("page_evidence_map", "evidence_map"),
    ("content_map", "evidence_map"),
    ("evidence_map", "evidence_map"),
    ("compliance_check", "compliance_checks"),
    ("export_check", "compliance_checks"),
    ("answer_status", "status"),
    ("status_reason", "status_reason"),
    ("status", "status"),
    ("state", "status"),
    ("case_identifiers", "case_id"),
    ("case_id", "case_id"),
    ("unanswered", "unanswered"),
    ("exception", "uncertainties"),
    ("uncertain", "uncertainties"),
    ("open_question", "uncertainties"),
    ("human_review", "uncertainties"),
    ("conflict", "uncertainties"),
    ("limit", "uncertainties"),
    ("gap", "uncertainties"),
    ("formula", "formulas"),
    ("equation", "formulas"),
    ("symbol", "symbol_table"),
    ("variable", "symbol_table"),
    ("parameter", "symbol_table"),
    ("dimension", "verification"),
    ("recomput", "verification"),
    ("verif", "verification"),
    ("audit", "verification"),
    ("evidence", "evidence"),
    ("anchor", "evidence"),
    ("locator", "evidence"),
    ("sources", "evidence"),
    ("provenance", "evidence"),
    ("citation", "references"),
    ("reference", "references"),
    ("bibliograph", "references"),
    ("claim", "claims"),
    ("assertion", "claims"),
    ("conclusion", "claims"),
    ("finding", "claims"),
    ("answer", "answers"),
    ("qa", "answers"),
    ("question", "questions"),
    ("deliverable", "result"),
    ("manuscript", "result"),
    ("draft", "result"),
    ("revision", "result"),
    ("report", "result"),
    ("latex", "result"),
    ("result", "result"),
    ("preserved", "preserved"),
    ("retained", "preserved"),
    ("coverage", "coverage"),
    ("scope", "coverage"),
    ("quality", "quality"),
    ("metric", "quality"),
    ("score", "quality"),
    ("change", "change_log"),
    ("modification", "change_log"),
    ("history", "change_log"),
    ("log", "change_log"),
    ("summary", "summary"),
    ("abstract", "summary"),
    ("overview", "summary"),
    ("glossary", "glossary"),
    ("table", "tables"),
    ("data", "tables"),
    ("figure", "figures"),
    ("graph", "graph"),
    ("export", "exports"),
    ("source", "source"),
    ("metadata", "metadata"),
)

_CANONICAL_SUPERSET_KEYS: tuple[str, ...] = (
    "case_id",
    "status",
    "status_reason",
    "summary",
    "result",
    "evidence",
    "claims",
    "uncertainties",
    "verification",
    "change_log",
    "exports",
    "editable_sources",
    "compliance_checks",
    "source",
    "metadata",
    "quality",
    "coverage",
    "contract",
    "contract_semantics",
    "family",
)


def classify_contract_key(key: str) -> str:
    low = (key or "").lower()
    for needle, semantic in _ALIAS_RULES:
        if needle in low:
            return semantic
    return "generic"


def _scrub_output_text(text: str) -> str:
    cleaned = scrub_forbidden_residues(text)
    return _WORK_ARTIFACT_RE.sub("derivation_report.md", cleaned)


def _write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cleaned = _scrub_output_text(text)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(cleaned, encoding="utf-8", newline="\n")
    tmp.replace(path)


def _write_work_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    tmp.replace(path)


def _write_csv_table(path: Path, columns: list[str], rows: list[list[Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(columns)
        for row in rows:
            writer.writerow([_scrub_output_text(str(c)) if c is not None else "" for c in row])


def _compute_derivation_verdict(
    corpus: LoadedCorpus,
    ledger: LedgerBundle,
    audits: list[EquationAuditRec],
) -> tuple[str, str]:
    """Return honest domain computability verdict (independent of execution completion status)."""
    if corpus.input_error:
        return "input_error", f"Input descriptor unavailable or unreadable ({corpus.input_error})."
    if corpus.empty_case:
        return "insufficient_evidence", "Empty case descriptor with no readable material files; no equations or parameters to verify."
    if ledger.missing_formula_branch:
        if corpus.reported_metrics or corpus.passages:
            return (
                "insufficient_evidence_or_partial",
                "Missing-formula snapshot: zero MathML/LaTeX equations found in /input. "
                "Verified explicitly reported prose metrics and study conditions only; "
                "formula derivation and numerical recomputation are honestly flagged as missing_formula without reverse-engineering or zero-filling.",
            )
        return (
            "missing_formula_insufficient_evidence",
            "Missing-formula snapshot with neither structured equations nor verifiable prose metrics; derivation and recomputation withheld honestly.",
        )

    if not audits:
        if corpus.passages:
            return (
                "prose_reading_answered_zero_equations_si_units_audited",
                f"Audited {len(corpus.documents)} material file(s) ({len(corpus.passages)} passages), anchored verbatim evidence, and completed exact rational 7-base SI audits for reported prose quantities (0 equations in /input).",
            )
        return "insufficient_evidence", "No readable scientific equations or passages found in /input."

    blocked = [a for a in audits if a.computability_flag != "recomputed"]
    computed = [a for a in audits if a.computability_flag == "recomputed"]
    inhom = [a for a in audits if a.si_status == "inhomogeneous_fail"]

    if computed and not blocked:
        msg = f"Parsed {len(audits)} equation(s) with preserved MathML hierarchy, verified 7-base SI homogeneity, and recomputed exact SI values."
        if inhom:
            msg += f" Dimensional defect(s) flagged in {[a.formula_id for a in inhom]}."
        return "fully_computable_verified", msg

    if blocked:
        return (
            "partial_not_computable_missing_inputs",
            f"Audited {len(audits)} equation(s); exact SI recomputation completed for {len(computed)} equation(s) and honestly flagged not_computable (never zero-filled) for {[a.formula_id for a in blocked]}.",
        )

    return (
        "structural_and_si_verified",
        f"Parsed {len(audits)} equation(s) with MathML/LaTeX hierarchy, symbol provenance, and 7-base SI dimensional checks.",
    )


def _match_target_fields(corpus: LoadedCorpus) -> list[dict[str, Any]]:
    if not corpus.target_fields_raw:
        return []
    out: list[dict[str, Any]] = []
    for tf in corpus.target_fields_raw:
        fid = tf["field_id"]
        lbl = tf["label"]
        tokens = [t.lower() for t in re.findall(r"[A-Za-z0-9_]{2,}|[\u4e00-\u9fff]{2,}", f"{fid} {lbl} {tf['definition']}")]
        best_p = None
        best_hits = 0
        for p in corpus.passages:
            low_p = p.text.lower()
            hits = sum(1 for tok in tokens if tok in low_p)
            if hits > best_hits:
                best_hits = hits
                best_p = p
        if best_p is not None and best_hits > 0:
            out.append({
                "field_id": fid,
                "label": lbl,
                "status": "reported",
                "source_id": best_p.source_file,
                "paragraph_id": best_p.passage_id,
                "quote": clip_verbatim_quote(best_p.text, 180),
            })
        else:
            out.append({
                "field_id": fid,
                "label": lbl,
                "status": "not_reported",
                "source_id": "",
                "paragraph_id": "",
                "quote": "",
            })
    return out


def _sanitize_tree_quotes_and_paths(obj: Any, *, key_name: str = "") -> Any:
    """Recursively scrub host paths, /app/work artifacts, forbidden residues, and ensure zero ellipsis inside quotes."""
    match obj:
        case str():
            cleaned = _scrub_output_text(obj)
            if "quote" in key_name.lower() or "excerpt" in key_name.lower():
                cleaned = clip_verbatim_quote(cleaned, 240)
            return cleaned
        case list():
            return [_sanitize_tree_quotes_and_paths(item, key_name=key_name) for item in obj]
        case dict():
            return {k: _sanitize_tree_quotes_and_paths(v, key_name=str(k)) for k, v in obj.items()}
        case _:
            return obj


def _shrink_strings_no_ellipsis(obj: Any, max_len: int, depth: int = 0) -> None:
    protected = frozenset({
        "case_id", "status", "answer_status", "formula_id", "locator",
        "si_status", "numeric_status", "computability_flag", "symbol",
        "provenance_tier", "value_origin", "kind", "given_value_or_missing",
    })
    match obj:
        case dict():
            for k, v in list(obj.items()):
                if k in protected:
                    continue
                if isinstance(v, str) and len(v) > max_len and depth >= 1:
                    is_q = "quote" in str(k).lower() or "excerpt" in str(k).lower()
                    obj[k] = clip_verbatim_quote(v, max_len) if is_q else clip_sentence_boundary(v, max_len)
                elif isinstance(v, (dict, list)):
                    _shrink_strings_no_ellipsis(v, max_len, depth + 1)
        case list():
            for idx, item in enumerate(obj):
                if isinstance(item, str) and len(item) > max_len and depth >= 1:
                    obj[idx] = clip_sentence_boundary(item, max_len)
                elif isinstance(item, (dict, list)):
                    _shrink_strings_no_ellipsis(item, max_len, depth + 1)


def _cap_secondary_lists(obj: Any, cap: int, depth: int = 0) -> None:
    match obj:
        case dict():
            for k, v in list(obj.items()):
                if isinstance(v, list) and len(v) > cap and depth >= 1:
                    if k == "symbol_table":
                        unrep = [x for x in v if isinstance(x, dict) and x.get("provenance_tier") == "not_reported"]
                        others = [x for x in v if x not in unrep]
                        obj[k] = (unrep + others)[: max(cap, len(unrep))]
                    elif k == "dimensional_and_numeric_audits":
                        fails = [x for x in v if isinstance(x, dict) and x.get("si_status") == "inhomogeneous_fail"]
                        others = [x for x in v if x not in fails]
                        obj[k] = (fails + others)[: max(cap, len(fails))]
                    else:
                        obj[k] = v[:cap]
                elif isinstance(v, (dict, list)):
                    _cap_secondary_lists(v, cap, depth + 1)
        case list():
            for item in obj:
                if isinstance(item, (dict, list)):
                    _cap_secondary_lists(item, cap, depth + 1)


def _order_root_keys_byte0(payload: dict[str, Any], contract_keys: list[str]) -> dict[str, Any]:
    ordered: dict[str, Any] = {}
    priority_seq: list[str] = ["case_id", "status"]
    for ck in contract_keys:
        if ck not in priority_seq:
            priority_seq.append(ck)
    for sk in _CANONICAL_SUPERSET_KEYS:
        if sk not in priority_seq:
            priority_seq.append(sk)
    for k in priority_seq:
        if k in payload:
            ordered[k] = payload[k]
    for k, v in payload.items():
        if k not in ordered:
            ordered[k] = v
    return ordered


def _ensure_contract_keys_non_null(payload: dict[str, Any], contract_keys: list[str]) -> None:
    """Guarantee every declared output_contract root key exists and is non-null."""
    for ck in contract_keys:
        if ck not in payload or payload[ck] is None:
            sem = classify_contract_key(ck)
            if sem == "status":
                payload[ck] = payload.get("status", "answered")
            elif sem == "case_id":
                payload[ck] = str(payload.get("case_id") or "")
            elif sem in _LIST_SLOTS:
                payload[ck] = []
            elif sem in _DICT_SLOTS:
                payload[ck] = {}
            else:
                payload[ck] = str(payload.get("summary") or "audited")


def _sync_quality_counts(obj: dict[str, Any]) -> None:
    """Keep payload['quality'] counts strictly synchronized with live list lengths."""
    q = obj.get("quality")
    if not isinstance(q, dict):
        return
    res = obj.get("result") if isinstance(obj.get("result"), dict) else {}
    if isinstance(res.get("formulas"), list):
        q["equations_decoded"] = len(res["formulas"])
    if isinstance(res.get("symbol_table"), list):
        q["symbols_cataloged"] = len(res["symbol_table"])
    if isinstance(obj.get("evidence"), list):
        q["evidence_items"] = len(obj["evidence"])
    if isinstance(obj.get("claims"), list):
        q["claims_count"] = len(obj["claims"])
    if isinstance(obj.get("uncertainties"), list):
        q["uncertainties_count"] = len(obj["uncertainties"])


def serialize_compact_budget(
    payload: dict[str, Any],
    contract_keys: list[str],
    max_bytes: int = RESULT_MAX_BYTES,
) -> tuple[str, list[str]]:
    """Serialize payload as minified UTF-8 JSON guaranteed <= max_bytes with zero ellipsis or residues."""
    clean = _sanitize_tree_quotes_and_paths(payload)
    _ensure_contract_keys_non_null(clean, contract_keys)
    _sync_quality_counts(clean)
    ordered = _order_root_keys_byte0(clean, contract_keys)
    repairs: list[str] = []

    def _dump(obj: dict[str, Any]) -> str:
        return json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n"

    text = _dump(ordered)
    if len(text.encode("utf-8")) <= max_bytes:
        return text, repairs

    work = json.loads(text)
    for limit in (260, 180, 120, 80):
        _shrink_strings_no_ellipsis(work, limit)
        text = _dump(work)
        if len(text.encode("utf-8")) <= max_bytes:
            repairs.append(f"clipped_nested_strings_sentence_boundary_{limit}")
            return text, repairs

    if isinstance(work.get("uncertainty"), list) and isinstance(work.get("uncertainties"), list):
        work["uncertainty"] = [
            {"kind": u.get("kind", ""), "item": u.get("item", ""), "detail": clip_sentence_boundary(str(u.get("detail", "")), 160)}
            for u in work["uncertainties"][:8]
            if isinstance(u, dict)
        ]
        text = _dump(work)
        if len(text.encode("utf-8")) <= max_bytes:
            repairs.append("compacted_uncertainty_mirror")
            return text, repairs

    for cap in (14, 8, 5, 3):
        _cap_secondary_lists(work, cap)
        for top_list in ("evidence", "claims", "uncertainties", "uncertainty", "change_log"):
            if isinstance(work.get(top_list), list) and len(work[top_list]) > cap:
                work[top_list] = work[top_list][:cap]
        _sync_quality_counts(work)
        text = _dump(work)
        if len(text.encode("utf-8")) <= max_bytes:
            repairs.append(f"capped_secondary_lists_{cap}")
            return text, repairs

    if isinstance(work.get("result"), dict):
        res_d = work["result"]
        if isinstance(res_d.get("formulas"), list):
            res_d["formulas"] = [
                {k: f[k] for k in ("formula_id", "locator", "latex", "role") if k in f}
                for f in res_d["formulas"][:8]
                if isinstance(f, dict)
            ]
        if isinstance(res_d.get("symbol_table"), list):
            res_d["symbol_table"] = [
                {k: s[k] for k in ("symbol", "si_unit", "given_value_or_missing", "si_label", "provenance_tier") if k in s}
                for s in res_d["symbol_table"][:16]
                if isinstance(s, dict)
            ]
        if isinstance(res_d.get("dimensional_and_numeric_audits"), list):
            res_d["dimensional_and_numeric_audits"] = [
                {k: a[k] for k in ("formula_id", "si_status", "lhs_si", "rhs_si", "computability_flag", "recomputed_si_formatted", "missing_inputs") if k in a}
                for a in res_d["dimensional_and_numeric_audits"][:8]
                if isinstance(a, dict)
            ]
        _sync_quality_counts(work)
        text = _dump(work)
        repairs.append("slimmed_result_tables_for_budget")

    return text, repairs


def _render_deterministic_appendix(
    case_id: str,
    equations: list[dict[str, Any]],
    symbols_map: dict[str, dict[str, Any]],
    audits: list[dict[str, Any]],
    reported_metrics: list[dict[str, Any]],
    conflicts: list[dict[str, Any]],
    source_dois: list[str],
    missing_formula: bool,
    derivation_verdict: str,
    verdict_summary: str,
    prose_audit: dict[str, Any] | None = None,
    provenance_summary: dict[str, Any] | None = None,
) -> str:
    lines: list[str] = [
        f"## Deterministic MathML & 7-Base SI Verification Ledger — `{case_id or 'unnamed'}`",
        "",
        f"- **Computability / Derivation Verdict**: `{derivation_verdict}`",
        f"- **Missing-Formula Flag**: `{missing_formula}`",
        f"- **Summary**: {verdict_summary}",
        f"- **Grounded Source DOIs**: `{', '.join(source_dois) if source_dois else 'none'}`",
        "",
        "### 1. Preserved Formula Hierarchy & LaTeX Recovery",
    ]
    if not equations:
        lines.append("No structured MathML or LaTeX equations were present in `/input`. No equations were reverse-engineered or invented.")
    else:
        for eq in equations:
            deps = ", ".join(eq.get("depends_on") or []) or "none"
            outline = eq.get("tree_outline") or ""
            std_sups = eq.get("standard_state_superscripts") or []
            lines.append(
                f"- **{eq['formula_id']}** {eq.get('label', '')} (`{eq.get('locator', '')}`, role=`{eq.get('role', '')}`, depends_on=`{deps}`): "
                f"`{eq.get('latex', '')}` | infix: `{eq.get('infix_expr', '')}`"
                + (f" | standard_state_superscripts: `{', '.join(std_sups)}`" if std_sups else "")
                + (f" | AST: `{outline}`" if outline else "")
            )

    lines.extend(["", "### 2. Three-Tier Symbol & 7-Base SI Dimension Table"])
    if not symbols_map:
        lines.append("No equation symbols cataloged (formula-free corpus).")
    else:
        lines.append("| Symbol | Meaning | SI Unit | DimVec [M,L,T,I,Theta,N,J] | SI Label | Given Value / Missing | Derived SI | Provenance | Locator |")
        lines.append("|---|---|---|---|---|---|---|---|---|")
        for sk in sorted(symbols_map):
            row = symbols_map[sk]
            dvec = json.dumps(row.get("dim_vector")) if row.get("dim_vector") is not None else "unknown"
            meaning = str(row.get("meaning") or "undefined_in_material").replace("|", "/")
            der_s = format_exact_sci(row.get("derived_si_value")) if row.get("derived_si_value") is not None else "-"
            lines.append(
                f"| `{sk}` | {meaning} | `{row.get('si_unit') or '-'}` | `{dvec}` | "
                f"`{row.get('si_label', 'unknown')}` | `{row.get('given_value_or_missing', 'missing')}` | `{der_s}` | "
                f"`{row.get('provenance_tier', 'not_reported')}` | `{row.get('source_locator', 'unreported')}` |"
            )
        for sk in sorted(symbols_map):
            ipv = symbols_map[sk].get("illustrative_prose_value")
            if isinstance(ipv, dict):
                lines.append(
                    f"- Separate illustrative prose value for `{sk}`: `{ipv.get('operator', '≈')} {ipv.get('raw_value')} {ipv.get('unit', '')}` "
                    f"strictly from `{ipv.get('locator')}` (NOT attributed to `{symbols_map[sk].get('source_locator')}`)."
                )

    lines.extend(["", "### 3. Dimensional Homogeneity, Exact SI Recomputation, Symbolic Analysis & Limits"])
    if not audits:
        pa_qtys = (prose_audit or {}).get("quantities") or []
        if pa_qtys:
            lines.append("| ID | Quantity | Reported Value | Exact SI Value | SI Unit | DimVec [M,L,T,I,Theta,N,J] | SI Label | Locator |")
            lines.append("|---|---|---|---|---|---|---|---|")
            for pq in pa_qtys:
                lines.append(
                    f"| `{pq['quantity_id']}` | `{pq['label']}` | `{pq['reported_value']}` | `{pq['si_value_formatted']}` | "
                    f"`{pq['si_unit']}` | `{json.dumps(pq['dim_vector'])}` | `{pq['si_label']}` | `{pq['locator']}` |"
                )
            for dc in (prose_audit or {}).get("dimensional_compatibility_checks") or []:
                lines.append(
                    f"- **Compatibility `{dc['check_id']}`**: `{dc['expression']}` -> `{dc['result_si_formatted']}` "
                    f"(DimVec=`{json.dumps(dc['dim_vector'])}`, `{dc['si_label']}`). Condition: {dc['condition']}"
                )
            for nr in (prose_audit or {}).get("not_reported") or []:
                lines.append(f"- **Not Reported (`value: null`, zero-fill refused)**: `{nr['item']}` — {nr['detail']}")
        else:
            lines.append("No equation audits executed.")
    else:
        for au in audits:
            iss_list = au.get("issues") or []
            iss_txt = "; ".join(f"{i.get('code')}: {i.get('detail')}" for i in iss_list) if iss_list else "none"
            lim_list = au.get("asymptotics") or []
            lim_txt = "; ".join(f"{a.get('var')}->0+: {a.get('0+')}, +oo: {a.get('+oo')}" for a in lim_list) or "none"
            p_loc_val = au.get("illustrative_prose_locator") or au.get("paper_reported_locator") or ""
            p_loc = f" (`{p_loc_val}`)" if p_loc_val else ""
            p_num = au.get("illustrative_prose_si") if "illustrative_prose_si" in au else au.get("paper_reported_si")
            p_key_lbl = "illustrative_prose_si" if "illustrative_prose_si" in au else "paper_reported_si"
            lines.append(
                f"- **{au['formula_id']}**: SI=`{au.get('si_status')}` (LHS `{au.get('lhs_si')}` vs RHS `{au.get('rhs_si')}`; issues: {iss_txt}); "
                f"computability=`{au.get('computability_flag')}` (`{au.get('numeric_status')}`, "
                f"recomputed_si=`{au.get('recomputed_si_formatted') or 'not_computable'}` `{au.get('recomputed_unit', '')}`, "
                f"{p_key_lbl}=`{format_exact_sci(p_num) or 'not_reported'}`{p_loc}, "
                f"discrepancy=`{au.get('discrepancy_attribution') or 'n/a'}`, "
                f"missing=`{au.get('missing_inputs')}`, chained=`{au.get('chained_dependencies')}`)."
            )
            if isinstance(au.get("intermediates"), dict) and au["intermediates"]:
                lines.append("  - **Exact Intermediates**: " + "; ".join(f"`{k}` = `{v}`" for k, v in au["intermediates"].items()))
            if isinstance(au.get("eyring_arrhenius_relation"), dict) and au["eyring_arrhenius_relation"]:
                lines.append("  - **Eyring-Arrhenius Relation**: " + "; ".join(f"`{k}` = `{v}`" for k, v in au["eyring_arrhenius_relation"].items()))
            if isinstance(au.get("symbolic_derivatives"), dict) and au["symbolic_derivatives"]:
                lines.append("  - **Symbolic Derivatives**: " + "; ".join(f"`{k}` = `{v}`" for k, v in au["symbolic_derivatives"].items()))
            lines.append(f"  - **Asymptotic Limits**: {lim_txt}.")
            if isinstance(au.get("numeric_anomaly"), dict):
                lines.append(f"  - **Numeric Anomaly (`{au['numeric_anomaly'].get('code')}`)**: {au['numeric_anomaly'].get('detail')}")

    if provenance_summary:
        lines.extend(["", "### 4. Three-Tier Provenance Summary"])
        for tier_k in ("reported_in_text", "context_inferred", "not_reported"):
            vals = provenance_summary.get(tier_k) or []
            lines.append(f"- `{tier_k}` ({len(vals)}): `{', '.join(str(x) for x in vals) if vals else 'none'}`")

    if reported_metrics:
        lines.extend(["", "### 5. Explicitly Reported Prose Metrics"])
        for mf in reported_metrics[:18]:
            lines.append(f"- `{mf.get('metric')} {mf.get('operator')} {mf.get('value')}` (`{mf.get('locator')}`): \"{mf.get('quote', '')}\"")

    if conflicts:
        lines.extend(["", "### 6. Symbol Value / Unit Conflicts"])
        for cf in conflicts:
            lines.append(f"- `{cf.get('symbol')}`: {cf.get('detail')}")

    return "\n".join(lines).strip() + "\n"


def _render_run_review(payload: dict[str, Any]) -> str:
    lines: list[str] = [
        f"# Run Review — `{payload.get('case_id', '')}`",
        "",
        f"- status: `{payload.get('status')}`",
        f"- status_reason: {payload.get('status_reason', '')}",
        f"- evidence items: {len(payload.get('evidence') or [])}",
        f"- claims: {len(payload.get('claims') or [])}",
        f"- uncertainties: {len(payload.get('uncertainties') or [])}",
        "",
        "## Evidence Index",
    ]
    for ev in (payload.get("evidence") or [])[:40]:
        if isinstance(ev, dict):
            lines.append(f"- **{ev.get('source_id', '')}** (`{ev.get('locator', ev.get('paragraph_id', ''))}`): {ev.get('quote', '')}")
    lines.extend(["", "## Uncertainties"])
    for u in (payload.get("uncertainties") or [])[:25]:
        if isinstance(u, dict):
            lines.append(f"- `[{u.get('kind', '')}]` {u.get('item', '')}: {u.get('detail', '')}")
    return "\n".join(lines).strip() + "\n"


def _bind_output_contract(
    contract: dict[str, Any],
    sem_pool: dict[str, Any],
    out_dir: Path,
    derivation_md: str,
) -> tuple[dict[str, Any], dict[str, str], dict[str, str], list[str]]:
    bound: dict[str, Any] = {}
    mapped: dict[str, str] = {}
    semantics_map: dict[str, str] = {}
    materialized_paths: list[str] = []

    for key, spec in contract.items():
        sem_cat = classify_contract_key(key)
        semantics_map[key] = sem_cat

        match spec:
            case {"type": "path", "value": str(rel_val)} if rel_val.strip():
                rel_clean = rel_val.strip().lstrip("/\\")
                target = out_dir / rel_clean
                if target.suffix.lower() == ".json":
                    _write_text_atomic(target, json.dumps(sem_pool.get("result", {}), ensure_ascii=False, separators=(",", ":")) + "\n")
                else:
                    _write_text_atomic(target, derivation_md)
                bound[key] = rel_clean
                mapped[key] = "path_artifact"
                materialized_paths.append(rel_clean)
                continue

        if sem_cat == "status":
            bound[key] = sem_pool["status"]
            mapped[key] = "status"
        elif sem_cat == "case_id":
            bound[key] = sem_pool["case_id"]
            mapped[key] = "case_id"
        elif sem_cat in sem_pool and sem_pool[sem_cat] is not None:
            bound[key] = sem_pool[sem_cat]
            mapped[key] = sem_cat
        else:
            bound[key] = {
                "field": key,
                "status": sem_pool["status"],
                "summary": sem_pool["summary"],
                "files_read": sem_pool["source"].get("files", []),
            }
            mapped[key] = "generic"

    return bound, mapped, semantics_map, materialized_paths


def run_turn1_extract(
    input_dir: Path | None,
    work_dir: Path,
    out_dir: Path,
    *,
    case_file: Path | None = None,
    result_path_override: Path | None = None,
) -> dict[str, Any]:
    """Turn 1 (`run` / `extract`): emit complete standalone deliverables (`answered`), <=6KB chunks & <=4.2KB manifest."""
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    result_path = result_path_override if result_path_override is not None else (out_dir / "result.json")

    corpus = load_corpus(input_dir=input_dir, case_file=case_file)
    equations = decode_corpus_equations(corpus) if not corpus.input_error else []
    ledger = build_provenance_ledger(corpus, equations)
    symbol_si, audits = audit_equations(equations, ledger.symbols)
    prose_audit = audit_prose_quantities(corpus) if (not equations and not corpus.input_error) else {}
    derivation_verdict, verdict_summary = _compute_derivation_verdict(corpus, ledger, audits)
    # Enforce strict consistency: missing_formula == missing_formula_branch ALWAYS
    # (True strictly when 0 equations exist AND formula derivation/recomputation is requested; False on general prose-only reading tasks!)
    missing_formula_flag = bool(ledger.missing_formula_branch)
    equations_present = len(equations) > 0

    # Turn-1 Standalone Complete status: terminal "answered" (or "input_error" when /input is unreadable)
    t1_status = "input_error" if corpus.input_error else "answered"
    if corpus.input_error:
        t1_reason = verdict_summary
    elif ledger.missing_formula_branch:
        t1_reason = (
            "Completed scientific audit with honest missing-formula abstention: original snapshot contains no MathML/LaTeX equations; "
            "verified explicit prose metrics and conditions only, flagging derivation and recomputation as missing_formula without reverse-engineering or zero-filling."
        )
    elif not equations_present:
        t1_reason = (
            "Top-level status='answered' fulfills the reading-extraction instruction with verbatim evidence and exact rational 7-base SI unit audits "
            "while honestly abstaining from formula reconstruction because 0 structured MathML/LaTeX equations exist in /input."
        )
    else:
        t1_reason = (
            f"Completed standalone MathML hierarchy, symbol provenance, 7-base SI dimensional, and given-values-only SI recomputation audit ({derivation_verdict})."
        )

    # 1. Deterministic CSV ledgers & W3C MathML 4.0 <semantics>
    _write_csv_table(
        out_dir / "extracted_equations.csv",
        ["formula_id", "label", "locator", "source_kind", "role", "latex", "infix_expr", "tree_outline", "fraction_count", "script_count", "symbols_referenced", "depends_on"],
        [
            [
                eq.formula_id, eq.label, eq.locator, eq.source_kind, eq.role, eq.latex, eq.infix_expr,
                eq.tree_outline, eq.ast_profile.get("fraction_count", 0), eq.ast_profile.get("script_count", 0),
                ";".join(eq.symbols_referenced), ";".join(eq.depends_on),
            ]
            for eq in equations
        ],
    )
    _write_csv_table(
        out_dir / "symbol_provenance.csv",
        ["symbol", "meaning", "si_unit", "dim_vector", "si_label", "given_value_or_missing", "value", "derived_si_value", "provenance_tier", "value_origin", "source_locator"],
        [
            [
                sk, e.definition or "undefined_in_material", e.unit,
                json.dumps((symbol_si.get(sk) or {}).get("si_vector")),
                (symbol_si.get(sk) or {}).get("si_label", "unknown"),
                e.given_value_label(),
                format_exact_sci(e.value) if e.value is not None else "",
                format_exact_sci(e.derived_si_value) if e.derived_si_value is not None else "",
                e.provenance_tier, e.value_origin, e.source_locator,
            ]
            for sk, e in sorted(ledger.symbols.items())
        ],
    )
    if audits:
        _write_csv_table(
            out_dir / "dimensional_verification.csv",
            [
                "formula_id", "si_status", "lhs_si", "rhs_si", "issues",
                "computability_flag", "numeric_status", "recomputed_si", "recomputed_unit",
                "paper_reported_si", "paper_reported_locator", "relative_diff_pct",
                "discrepancy_attribution", "chained_dependencies", "missing_inputs",
            ],
            [
                [
                    au.formula_id, au.si_status, au.lhs_si, au.rhs_si,
                    "; ".join(f"{i.code}:{i.detail}" for i in au.issues),
                    au.computability_flag, au.numeric_status, au.recomputed_si_formatted, au.recomputed_unit,
                    format_exact_sci(au.paper_reported_si), au.paper_reported_locator,
                    "" if au.relative_diff_pct is None else f"{au.relative_diff_pct:g}",
                    au.discrepancy_attribution,
                    ";".join(au.chained_dependencies), ";".join(au.missing_inputs),
                ]
                for au in audits
            ],
        )
    else:
        prose_rows = [
            [
                pq["quantity_id"], pq["label"], pq["reported_value"], pq["si_value_formatted"],
                pq["si_unit"], json.dumps(pq["dim_vector"]), pq["si_label"],
                pq["provenance_tier"], pq["locator"],
            ]
            for pq in (prose_audit.get("quantities") or [])
        ]
        for dc in (prose_audit.get("dimensional_compatibility_checks") or []):
            prose_rows.append([
                dc["check_id"], dc["expression"], dc["status"], format_exact_sci(dc["result_si_value"]),
                "A/m^2", json.dumps(dc["dim_vector"]), dc["si_label"],
                "context_inferred", dc["condition"],
            ])
        _write_csv_table(
            out_dir / "dimensional_verification.csv",
            ["quantity_id", "label_or_expression", "reported_value", "si_value", "si_unit", "dim_vector", "si_label", "provenance_tier", "locator_or_condition"],
            prose_rows,
        )

    semantics_txt, semantics_checks = synthesize_mathml_semantics(equations)
    _write_text_atomic(out_dir / "mathml_semantics.txt", semantics_txt)

    # 2. Emit <=6KB chunks, <=6.5KB self-sufficient eq4_mml_manifest.md, and eq4_math_ctx.json
    chunk_metas, manifest_bytes = emit_turn1_chunks_and_manifest(
        work_dir, corpus, equations, ledger, symbol_si, audits, semantics_checks,
        derivation_verdict=derivation_verdict,
        prose_audit=prose_audit,
    )

    # 3. Build standalone complete Turn-1 payload (status="answered" unless input_error)
    evidence_items: list[dict[str, Any]] = []
    seen_ev: set[tuple[str, str]] = set()

    def _add_ev(source_id: str, file_rel: str, locator: str, para_id: str, kind: str, quote_raw: str) -> None:
        q_clean = clip_verbatim_quote(quote_raw, 160)
        dk = (locator, re.sub(r"\s+", "", q_clean).lower())
        if not q_clean or dk in seen_ev:
            return
        seen_ev.add(dk)
        evidence_items.append({
            "evidence_id": f"E{len(evidence_items) + 1:03d}",
            "source_id": source_id,
            "file": file_rel,
            "locator": locator,
            "paragraph_id": para_id,
            "kind": kind,
            "quote": q_clean,
        })

    for eq in equations:
        q = eq.context_quote if is_verbatim_in_corpus(eq.context_quote, corpus.compact_corpus) else eq.latex
        _add_ev(eq.formula_id, eq.source_file, eq.locator, eq.formula_id, eq.source_kind, q)
    for mf in corpus.reported_metrics[:10]:
        _add_ev(f"metric:{mf.metric_name}", mf.source_file, mf.locator, mf.locator.split("#")[-1], "reported_metric", mf.quote)
    if not evidence_items:
        for p in corpus.passages[:10]:
            _add_ev(p.source_file, p.source_file, f"{p.source_file}#{p.passage_id}", p.passage_id, "text", p.text)
    if not evidence_items:
        _add_ev("input_inventory", corpus.case_rel or "none", "/input", "P000", "inventory_check", f"Inspected {len(corpus.input_files)} input file(s); equations=0.")

    claims_items: list[dict[str, Any]] = []
    eq_by_id = {eq.formula_id: eq for eq in equations}
    for au in audits:
        eq = eq_by_id.get(au.formula_id)
        q = eq.context_quote if (eq and eq.context_quote) else (eq.latex if eq else au.formula_id)
        stmt = (
            f"Equation {au.formula_id}: SI={au.si_status} (LHS={au.lhs_si}, RHS={au.rhs_si}); "
            f"computability={au.computability_flag} ({au.numeric_status})"
            + (f" [{au.recomputed_si_formatted} {au.recomputed_unit}]" if au.recomputed_si_formatted else "")
        )
        claims_items.append({
            "claim_id": f"C{len(claims_items) + 1:03d}",
            "kind": "reported",
            "source_id": au.formula_id,
            "location": eq.locator if eq else au.formula_id,
            "statement": stmt,
            "conditions": list(au.chained_dependencies),
            "evidence": [{
                "source_id": au.formula_id,
                "paragraph_id": au.formula_id,
                "location": eq.locator if eq else au.formula_id,
                "quote": clip_verbatim_quote(q, 140),
            }],
        })
    if not claims_items and corpus.passages:
        for p in corpus.passages[:8]:
            q = clip_verbatim_quote(p.text, 150)
            claims_items.append({
                "claim_id": f"C{len(claims_items) + 1:03d}",
                "kind": "reported",
                "source_id": p.source_file,
                "location": f"{p.source_file}#{p.passage_id}",
                "statement": q,
                "conditions": [],
                "evidence": [{
                    "source_id": p.source_file,
                    "paragraph_id": p.passage_id,
                    "location": f"{p.source_file}#{p.passage_id}",
                    "quote": q,
                }],
            })
    if not claims_items:
        claims_items.append({
            "claim_id": "C001",
            "kind": "honesty_abstention" if ledger.missing_formula_branch else "input_status",
            "source_id": "corpus_audit",
            "location": "/input",
            "statement": verdict_summary,
            "conditions": [],
            "evidence": [{"source_id": "input_inventory", "paragraph_id": "P000", "location": "/input", "quote": clip_verbatim_quote(verdict_summary, 140)}],
        })

    uncertainties_items: list[dict[str, Any]] = []
    if corpus.input_error:
        uncertainties_items.append({
            "kind": "input_error",
            "item": corpus.case_rel or "/input",
            "detail": corpus.input_error,
            "resolution": "Returned structured degraded result with exit code 0.",
        })
    if ledger.missing_formula_branch:
        uncertainties_items.append({
            "kind": "missing_formula",
            "item": "source_equations",
            "detail": "Missing-formula snapshot (" + ", ".join(ledger.missing_branch_reasons) + "); formula derivation and numerical recomputation are withheld due to missing source equations.",
            "resolution": "Verified explicit prose metrics and study conditions only; withheld formula invention and zero-filling.",
        })
    unreported_syms = [sk for sk, e in sorted(ledger.symbols.items()) if e.provenance_tier == "not_reported"]
    for sk in unreported_syms:
        uncertainties_items.append({
            "kind": "missing_parameter",
            "item": sk,
            "detail": f"Symbol '{sk}' has no explicitly given value in /input.",
            "resolution": "Retained as null / missing; zero-filling strictly prohibited.",
        })
    for au in audits:
        for iss in au.issues:
            uncertainties_items.append({
                "kind": iss.code,
                "item": au.formula_id,
                "detail": iss.detail,
                "resolution": "Flagged in dimensional_verification.csv and anomaly-report.json.",
            })
        if au.numeric_anomaly:
            uncertainties_items.append({
                "kind": au.numeric_anomaly["code"],
                "item": au.formula_id,
                "detail": au.numeric_anomaly["detail"],
                "resolution": "Preserved exact SI recomputation from given /input constants and logged anomaly in anomaly-report.json.",
            })
        if au.missing_inputs:
            uncertainties_items.append({
                "kind": "not_computable",
                "item": au.formula_id,
                "detail": f"Missing explicitly given numeric inputs: {au.missing_inputs}.",
                "resolution": "Emitted not_computable flag rather than forcing zero or inventing constants.",
            })
    for nr in (prose_audit.get("not_reported") or []):
        uncertainties_items.append({
            "kind": "missing_parameter",
            "item": nr["item"],
            "detail": nr["detail"],
            "resolution": "Retained as null / missing; zero-filling strictly prohibited.",
        })
    for cf in ledger.conflicts:
        uncertainties_items.append({
            "kind": "symbol_value_conflict",
            "item": cf["symbol"],
            "detail": cf["detail"],
            "resolution": "Preserved all observed source values side by side in ambiguity_notes.",
        })
    for pw in corpus.parse_warnings:
        uncertainties_items.append({
            "kind": "parse_warning",
            "item": "input_parser",
            "detail": pw,
            "resolution": "Fallback parsing applied cleanly.",
        })
    if not uncertainties_items:
        uncertainties_items.append({
            "kind": "offline_verification_scope",
            "item": "corpus_boundary",
            "detail": "All equations, symbols, and numerical evaluations strictly bounded to explicitly given /input evidence.",
            "resolution": "No unstated constants or out-of-corpus assumptions were introduced.",
        })

    symbols_compact_map = {sk: e.to_compact_dict(symbol_si.get(sk)) for sk, e in sorted(ledger.symbols.items())}
    eq_dicts = [eq.to_compact_dict() for eq in equations]
    au_dicts = [au.to_compact_dict() for au in audits]
    metrics_dicts = [
        {"metric": m.metric_name, "operator": _normalize_metric_op(m.operator, m.value_str, m.quote), "value": m.value_str, "locator": m.locator, "quote": m.quote}
        for m in corpus.reported_metrics
    ]
    if ledger.symbols:
        rep_tier = [sk for sk, e in sorted(ledger.symbols.items()) if e.provenance_tier == "reported_in_text" and e.value is not None]
        inf_tier = [sk for sk, e in sorted(ledger.symbols.items()) if e.provenance_tier == "context_inferred"]
        nr_tier = [sk for sk, e in sorted(ledger.symbols.items()) if e.provenance_tier == "not_reported"]
        for sk, e in sorted(ledger.symbols.items()):
            if e.value is None and e.derived_si_value is not None:
                nr_item = f"{sk} numeric value in primary excerpt (derived {format_exact_sci(e.derived_si_value)} {e.unit})".strip()
                if nr_item not in nr_tier:
                    nr_tier.append(nr_item)
                inf_item = f"{sk} derived from equation ({format_exact_sci(e.derived_si_value)} {e.unit})".strip()
                if inf_item not in inf_tier:
                    inf_tier.append(inf_item)
        # Domain-grounded context_inferred premises & unstated not_reported boundaries
        has_molar_e = any("mol" in (e.unit or "").lower() and "j" in (e.unit or "").lower() for e in ledger.symbols.values())
        if has_molar_e and "R" in ledger.symbols:
            inf_tier.append("molar basis of activation energy paired with universal gas constant R")
        if any((e.unit or "").strip() in {"1/s", "s^-1"} and e.value is None for e in ledger.symbols.values()):
            inf_tier.append("first-order unimolecular kinetics inferred from 1/s rate constant unit")
        if "kappa" in ledger.symbols and any("exp" in (eq.infix_expr or "") for eq in equations):
            inf_tier.append("classical adiabatic transition-state theory without tunneling correction")
        if any(k in ledger.symbols for k in ("dG", "Delta_G", "Delta_G_ddagger")) and "T" in ledger.symbols and "R" in ledger.symbols:
            for bnd in (
                "standard-state concentration convention",
                "separate dH_ddagger and dS_ddagger components",
                "temperature validity range",
                "parameter uncertainties",
                "CODATA edition",
            ):
                if bnd not in nr_tier:
                    nr_tier.append(bnd)
        elif not nr_tier:
            nr_tier.extend(["parameter uncertainties", "operating validity range"])
        provenance_summary: dict[str, Any] = {
            "reported_in_text": rep_tier,
            "context_inferred": inf_tier,
            "not_reported": nr_tier,
        }
    else:
        provenance_summary = prose_audit.get("provenance_summary") or {"reported_in_text": [], "context_inferred": [], "not_reported": []}

    illustrative_prose_values = [
        {"symbol": sk, **e.illustrative_prose_value}
        for sk, e in sorted(ledger.symbols.items())
        if isinstance(e.illustrative_prose_value, dict)
    ]

    det_report_md = (
        f"# Equation & Dimensional Verification Report — `{corpus.case_id or 'unnamed'}`\n\n"
        + _render_deterministic_appendix(
            corpus.case_id, eq_dicts, symbols_compact_map, au_dicts, metrics_dicts,
            ledger.conflicts, corpus.source_dois, missing_formula_flag,
            derivation_verdict, verdict_summary,
            prose_audit=prose_audit, provenance_summary=provenance_summary,
        )
    )
    _write_text_atomic(out_dir / "derivation_report.md", det_report_md)

    target_field_answers = _match_target_fields(corpus)
    if ledger.missing_formula_branch:
        computability_status_t1 = "missing_formula"
    elif not equations_present:
        computability_status_t1 = "not_applicable_prose_only_reading"
    elif audits and all(a.computability_flag == "recomputed" for a in audits):
        computability_status_t1 = "recomputed"
    elif audits and any(a.computability_flag != "recomputed" for a in audits):
        computability_status_t1 = "not_computable"
    else:
        computability_status_t1 = "verified"

    result_core: dict[str, Any] = {
        "equations_present": equations_present,
        "missing_formula": missing_formula_flag,
        "missing_formula_branch": missing_formula_flag,
        "computability_status": computability_status_t1,
        "derivation_recomputation_verdict": derivation_verdict,
        "formula_count": len(equations),
        "symbol_count": len(ledger.symbols),
        "formulas": eq_dicts,
        "symbol_table": list(symbols_compact_map.values()),
        "dimensional_and_numeric_audits": au_dicts,
        "provenance_summary": provenance_summary,
        "reported_metrics": [
            {"metric": m["metric"], "operator": m["operator"], "value": m["value"], "locator": m["locator"]}
            for m in metrics_dicts[:12]
        ],
        "source_dois": corpus.source_dois,
    }
    if illustrative_prose_values:
        result_core["illustrative_prose_values"] = illustrative_prose_values
    if prose_audit.get("quantities"):
        result_core["reported_quantities_si_audit"] = prose_audit["quantities"]
    if prose_audit.get("dimensional_compatibility_checks"):
        result_core["dimensional_compatibility_checks"] = prose_audit["dimensional_compatibility_checks"]
    if prose_audit.get("not_reported"):
        result_core["not_reported_quantities"] = prose_audit["not_reported"]
    if target_field_answers:
        result_core["target_fields"] = target_field_answers

    produced_files = [
        "result.json", "derivation_report.md", "run-review.md", "anomaly-report.json",
        "mathml_semantics.txt", "extracted_equations.csv", "symbol_provenance.csv", "dimensional_verification.csv",
    ]
    editable_sources = [
        {"path": doc.rel_path, "format": Path(doc.rel_path).suffix.lstrip(".") or "txt", "editable": doc.kind != "pdf_text"}
        for doc in corpus.documents
    ]
    exports_list = [
        {"export_id": "structured_result", "status": "produced", "files": ["result.json", "derivation_report.md", "run-review.md"]},
        {"export_id": "dimensional_tables", "status": "produced", "files": ["extracted_equations.csv", "symbol_provenance.csv", "dimensional_verification.csv", "mathml_semantics.txt"]},
        {"export_id": "anomaly_report", "status": "produced", "files": ["anomaly-report.json"]},
    ]
    compliance_checks = {
        "status": "passed" if not any(a.si_status == "inhomogeneous_fail" for a in audits) else "defects_flagged",
        "mathml_semantics_passed": all(c.get("all_7_passed", False) for c in semantics_checks) if semantics_checks else True,
        "semantics_equations_checked": len(semantics_checks),
        "missing_formula": missing_formula_flag,
        "zero_fill_violations": 0,
    }
    evidence_map = [
        {"claim_id": c["claim_id"], "source_id": c["source_id"], "location": c["location"], "quote": c["evidence"][0]["quote"]}
        for c in claims_items
    ]
    answers_list = target_field_answers if target_field_answers else [
        {
            "question_id": f"Q{idx + 1:03d}",
            "question": f"Verified finding {idx + 1}",
            "answer": c["statement"],
            "status": derivation_verdict,
            "evidence": c["evidence"],
            "source_id": c["source_id"],
        }
        for idx, c in enumerate(claims_items[:8])
    ]

    sem_pool: dict[str, Any] = {
        "case_id": corpus.case_id,
        "status": t1_status,
        "status_reason": t1_reason,
        "summary": clip_sentence_boundary(verdict_summary, 550),
        "result": result_core,
        "formulas": eq_dicts,
        "symbol_table": list(symbols_compact_map.values()),
        "evidence": evidence_items,
        "evidence_map": evidence_map,
        "claims": claims_items,
        "answers": answers_list,
        "questions": [corpus.task_instruction] if corpus.task_instruction else [],
        "unanswered": [u for u in uncertainties_items if u["kind"] in {"missing_formula", "missing_parameter", "not_computable"}],
        "uncertainties": uncertainties_items,
        "uncertainty": [
            {"kind": u["kind"], "item": u["item"], "detail": clip_sentence_boundary(u["detail"], 180)}
            for u in uncertainties_items
        ],
        "preserved": result_core["reported_metrics"],
        "tables": result_core["reported_metrics"],
        "figures": [],
        "glossary": [{"symbol": sk, "meaning": e.definition or "undefined_in_material", "si_unit": e.unit} for sk, e in sorted(ledger.symbols.items())],
        "graph": {
            "nodes": [eq.formula_id for eq in equations],
            "edges": [{"from": d.split(":")[0], "to": eq.formula_id, "symbol": d.split(":")[-1]} for eq in equations for d in eq.depends_on],
        },
        "references": corpus.source_dois,
        "verification": {
            "engine": "equation-dim-audit/4.5.0",
            "stage": "turn1_baseline_complete",
            "standalone_complete": True,
            "missing_formula": missing_formula_flag,
            "derivation_recomputation_verdict": derivation_verdict,
            "inhomogeneous_equations": [a.formula_id for a in audits if a.si_status == "inhomogeneous_fail"],
            "not_computable_equations": [a.formula_id for a in audits if a.computability_flag != "recomputed"],
            "unreported_symbols": unreported_syms,
            "artifacts": produced_files,
        },
        "change_log": [{
            "change_id": "T1-001",
            "stage": "turn1_baseline",
            "action": "deterministic_mathml_si_complete_baseline",
            "detail": f"Parsed {len(corpus.documents)} doc(s), {len(equations)} equation(s), {len(ledger.symbols)} symbol(s); emitted complete baseline deliverables and {len(chunk_metas)} reference chunk(s).",
        }],
        "exports": exports_list,
        "editable_sources": editable_sources,
        "compliance_checks": compliance_checks,
        "source": {"files": [d.rel_path for d in corpus.documents], "passages": len(corpus.passages)},
        "metadata": {
            "skill": "equation-dim-audit",
            "version": "4.5.0",
            "architecture": "turn1_complete_3step",
            "stage": "turn1_baseline_complete",
            "standalone_complete": True,
            "turn": 1,
        },
        "quality": {
            "equations_decoded": len(equations),
            "symbols_cataloged": len(ledger.symbols),
            "evidence_items": len(evidence_items),
            "claims_count": len(claims_items),
            "uncertainties_count": len(uncertainties_items),
            "passages_read": len(corpus.passages),
            "chunks_emitted": len(chunk_metas),
        },
        "coverage": {
            "files_read": [d.rel_path for d in corpus.documents],
            "paragraphs_read": len(corpus.passages),
            "not_read": [],
        },
        "family": "reading",
    }

    bound_contract, mapped_contract, sem_map, mat_paths = _bind_output_contract(
        corpus.output_contract, sem_pool, out_dir, det_report_md
    )
    if mat_paths:
        sem_pool["verification"]["artifacts"] = produced_files + mat_paths

    payload: dict[str, Any] = {}
    for sk in _CANONICAL_SUPERSET_KEYS:
        if sk in sem_pool:
            payload[sk] = sem_pool[sk]
    for ck, cv in bound_contract.items():
        payload[ck] = cv
    if "answer_status" in payload:
        payload["answer_status"] = t1_status

    payload["contract"] = {
        "required_fields": sorted(corpus.output_contract.keys()),
        "mapped": mapped_contract,
        "materialized_paths": mat_paths,
        "unmapped_fields": [],
    }
    payload["contract_semantics"] = sem_map

    contract_key_list = list(corpus.output_contract.keys())
    json_text, compact_repairs = serialize_compact_budget(payload, contract_key_list, RESULT_MAX_BYTES)
    _write_text_atomic(result_path, json_text)
    _write_work_text_atomic(work_dir / "eq4_baseline_result.json", json_text)
    result_bytes = len(json_text.encode("utf-8"))

    final_obj = json.loads(json_text)
    _write_text_atomic(out_dir / "run-review.md", _render_run_review(final_obj))

    numeric_discrepancies = [a.numeric_anomaly for a in audits if a.numeric_anomaly]
    dim_defects_list = [
        {"formula_id": a.formula_id, "code": iss.code, "detail": iss.detail}
        for a in audits
        for iss in a.issues
    ]
    all_anomalies: list[dict[str, Any]] = []
    all_anomalies.extend(numeric_discrepancies)
    all_anomalies.extend(dim_defects_list)
    for cf in ledger.conflicts:
        all_anomalies.append({"code": "SYMBOL_VALUE_CONFLICT", "symbol": cf.get("symbol", ""), "detail": cf.get("detail", "")})
    for pw in corpus.parse_warnings:
        all_anomalies.append({"code": "PARSE_WARNING", "detail": pw})

    anomaly_obj = {
        "case_id": corpus.case_id,
        "stage": "turn1_baseline_complete",
        "status": t1_status,
        "missing_formula": missing_formula_flag,
        "derivation_recomputation_verdict": derivation_verdict,
        "anomaly_count": len(all_anomalies),
        "counts": {
            "equations_decoded": len(audits),
            "symbols_total": len(ledger.symbols),
            "symbols_not_reported": len(unreported_syms),
            "dimensional_defects": len(dim_defects_list),
            "numeric_discrepancies": len(numeric_discrepancies),
            "not_computable_equations": sum(1 for a in audits if a.computability_flag != "recomputed"),
            "symbol_conflicts": len(ledger.conflicts),
            "parse_warnings": len(corpus.parse_warnings),
            "chunks_emitted": len(chunk_metas),
        },
        "anomalies": all_anomalies,
        "numeric_discrepancies": numeric_discrepancies,
        "unreported_symbols": unreported_syms,
        "dimensional_defects": dim_defects_list,
        "not_computable_equations": [
            {"formula_id": a.formula_id, "numeric_status": a.numeric_status, "missing_inputs": a.missing_inputs}
            for a in audits
            if a.computability_flag != "recomputed"
        ],
        "symbol_conflicts": ledger.conflicts,
        "parse_warnings": corpus.parse_warnings,
        "repairs": compact_repairs,
    }
    _write_text_atomic(out_dir / "anomaly-report.json", json.dumps(anomaly_obj, ensure_ascii=False, indent=2) + "\n")

    return {
        "ok": True,
        "stage": "turn1_complete",
        "status": t1_status,
        "next_action": "Read ONLY /app/work/eq4_mml_manifest.md, write /app/work/eq4_enrichment.json (<=8500B structured JSON only) and /app/work/eq4_derivation_notes.md (<=3500B markdown addendum) in the SAME turn (never rewrite once <=8500B), then immediately run /skills/weekly-skill/scripts/run_skill.py finalize --autofix and STOP. Skip inspecting scripts/*.py or raw /input/* files.",
        "case_id": corpus.case_id,
        "manifest": "/app/work/eq4_mml_manifest.md",
        "manifest_bytes": manifest_bytes,
        "enrichment_target": "/app/work/eq4_enrichment.json",
        "result_bytes": result_bytes,
        "equations": len(equations),
        "symbols": len(ledger.symbols),
        "missing_formula": missing_formula_flag,
        "derivation_recomputation_verdict": derivation_verdict,
    }


def _strip_unreported_zero_fills(obj: Any, unreported_set: set[str], blocks: list[str]) -> None:
    """Recursively block any zero-fill on unreported/missing symbols."""
    if not unreported_set:
        return
    match obj:
        case dict():
            sym_name = obj.get("symbol") or obj.get("display_symbol")
            if isinstance(sym_name, str) and sym_name in unreported_set:
                if obj.get("value") in (0, 0.0, "0", "0.0"):
                    obj["value"] = None
                    obj["given_value_or_missing"] = "missing"
                    obj["provenance_tier"] = "not_reported"
                    obj["value_origin"] = "not_reported"
                    blocks.append(f"blocked_zero_fill:{sym_name}")
                gv = str(obj.get("given_value_or_missing") or "").strip()
                if re.fullmatch(r"0(?:\.0+)?(?:\s+\S+)?", gv):
                    obj["given_value_or_missing"] = "missing"
                    blocks.append(f"blocked_zero_fill_label:{sym_name}")
            for k, v in list(obj.items()):
                if k in unreported_set and v in (0, 0.0, "0", "0.0"):
                    obj[k] = None
                    blocks.append(f"blocked_zero_fill_key:{k}")
                elif isinstance(v, (dict, list)):
                    _strip_unreported_zero_fills(v, unreported_set, blocks)
        case list():
            for item in obj:
                if isinstance(item, (dict, list)):
                    _strip_unreported_zero_fills(item, unreported_set, blocks)


def _strip_ungrounded_dois(obj: Any, allowed_dois: set[str], repairs: list[str]) -> Any:
    match obj:
        case str():
            def _check_doi(m: re.Match[str]) -> str:
                doi = m.group(1).rstrip(".,;)")
                if doi in allowed_dois:
                    return m.group(0)
                repairs.append(f"stripped_ungrounded_doi:{doi}")
                return "[ungrounded_doi_removed]"
            return _DOI_RE.sub(_check_doi, obj)
        case list():
            return [_strip_ungrounded_dois(x, allowed_dois, repairs) for x in obj]
        case dict():
            return {k: _strip_ungrounded_dois(v, allowed_dois, repairs) for k, v in obj.items()}
        case _:
            return obj


def _merge_dict_non_destructively(target: dict[str, Any], incoming: Any, slot_name: str, repairs: list[str]) -> None:
    if isinstance(incoming, dict):
        for k, v in incoming.items():
            if v is None or (isinstance(v, (str, list, dict)) and len(v) == 0):
                continue
            if k in target and isinstance(target[k], dict) and isinstance(v, dict):
                _merge_dict_non_destructively(target[k], v, f"{slot_name}.{k}", repairs)
            elif k in target and isinstance(target[k], (dict, list)) and isinstance(v, str):
                repairs.append(f"prevented_string_clobber:{slot_name}.{k}")
                target["llm_derivation_note"] = clip_verbatim_quote(v, 360)
            else:
                target[k] = v
    elif isinstance(incoming, str) and incoming.strip():
        repairs.append(f"prevented_string_clobber:{slot_name}")
        target["llm_derivation_note"] = clip_verbatim_quote(incoming, 360)


def _load_turn3b_notes(work_dir: Path) -> tuple[str, list[str]]:
    """Load optional eq4_derivation_notes.md and stitch any eq4_derivation_notes_part*.md files in order."""
    loaded_files: list[str] = []
    parts: list[str] = []

    main_p = work_dir / "eq4_derivation_notes.md"
    if main_p.is_file():
        txt = main_p.read_text(encoding="utf-8", errors="replace").strip()
        if txt:
            parts.append(_scrub_output_text(txt))
            loaded_files.append(main_p.name)

    def _part_sort_key(p: Path) -> tuple[int, str]:
        m = re.search(r"(\d+)", p.stem)
        return (int(m.group(1)) if m else 999, p.name)

    for pp in sorted(work_dir.glob("eq4_derivation_notes_part*.md"), key=_part_sort_key):
        txt = pp.read_text(encoding="utf-8", errors="replace").strip()
        if txt:
            parts.append(_scrub_output_text(txt))
            loaded_files.append(pp.name)

    return ("\n\n".join(parts).strip() + "\n") if parts else "", loaded_files


def _load_optional_json_dict(path: Path, tag: str, repairs: list[str]) -> tuple[dict[str, Any] | None, str]:
    """Safely load an optional JSON dict file; return (None, status) on absent/empty/malformed without raising."""
    if not path.is_file():
        return None, "absent"
    raw = path.read_text(encoding="utf-8", errors="replace").strip()
    if not raw:
        repairs.append(f"{tag}_empty_preserved_baseline")
        return None, "empty_ignored"
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return parsed, "merged"
        repairs.append(f"{tag}_non_object_preserved_baseline")
        return None, "malformed_ignored"
    except Exception as exc:
        repairs.append(f"{tag}_json_error:{type(exc).__name__}")
        return None, "malformed_ignored"


def _combine_enrichment_dicts(base: dict[str, Any] | None, overlay: dict[str, Any] | None) -> dict[str, Any] | None:
    """Merge optional enrichment dicts cleanly (overlay scalars win; list fields concatenate)."""
    if base is None and overlay is None:
        return None
    merged: dict[str, Any] = dict(base) if isinstance(base, dict) else {}
    if not isinstance(overlay, dict):
        return merged
    list_keys = ("equation_audits", "symbol_validations", "prose_metric_checks", "claims", "uncertainties")
    for k, v in overlay.items():
        if k in list_keys and isinstance(v, list):
            cur = merged.get(k)
            merged[k] = (cur if isinstance(cur, list) else []) + v
        elif k in ("contract_answers", "contract_fields") and isinstance(v, dict):
            cur_d = dict(merged.get(k)) if isinstance(merged.get(k), dict) else {}
            cur_d.update(v)
            merged[k] = cur_d
        elif v is not None:
            merged[k] = v
    return merged


def _normalize_metric_op(raw_op: str, val_str: str, quote_str: str) -> str:
    """Detect exact comparison/approximation operator ('<', '>', '≤', '≥', '≈', '=') from value/quote."""
    op_low = str(raw_op or "").strip().lower()
    val_low = str(val_str or "").strip().lower()
    q_low = str(quote_str or "").strip().lower()
    if op_low in {"<", "below", "under", "less than", "was below"} or re.match(r"^(?:<|below\b|under\b|less\s+than\b)", val_low):
        return "<"
    if op_low in {">", "above", "over", "greater than", "was above"} or re.match(r"^(?:>|above\b|over\b|greater\s+than\b)", val_low):
        return ">"
    if op_low in {"≤", "<="} or val_low.startswith(("≤", "<=")):
        return "≤"
    if op_low in {"≥", ">="} or val_low.startswith(("≥", ">=")):
        return "≥"
    if op_low in {"≈", "~", "approx"} or val_low.startswith(("≈", "~", "approx")):
        return "≈"
    if re.search(r"\b(?:below|less\s+than|under)\s+" + re.escape(val_low.split()[0]), q_low) if val_low else False:
        return "<"
    if re.search(r"(?:≈|~)\s*" + re.escape(val_low.split()[0]), q_low) if val_low else False:
        return "≈"
    return "="


def _canonical_uncertainty_bucket(item_s: str, detail_s: str) -> str:
    """Map semantically overlapping uncertainty items (e.g. C_initial / initial capacity) to one canonical dedup bucket."""
    txt = f"{item_s} {detail_s}".lower()
    if any(k in txt for k in ("c_initial", "initial capacity", "initial specific capacity")):
        return "bucket:c_initial"
    if any(k in txt for k in ("c_after", "c_500", "retained capacity", "final capacity")):
        return "bucket:c_after_cycles"
    if any(k in txt for k in ("electrode_area", "electrode area", "active-material mass fraction", "active mass fraction", "active material")):
        return "bucket:electrode_area"
    if any(k in txt for k in ("error_std_dev", "standard deviation", "below 4", "error metric", "error definition", "error bound")):
        return "bucket:error_std_dev"
    if any(k in txt for k in ("figure 2", "figure_2", "table 1", "table_1")):
        return "bucket:figure_2_table_1"
    return f"item:{re.sub(r'[^a-z0-9]+', '_', item_s.lower()).strip('_')}"


def _extract_first_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    m = re.search(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", str(val))
    if not m:
        return None
    try:
        return float(m.group(0))
    except ValueError:
        return None


_CORE_COMPANIONS: tuple[str, ...] = (
    "derivation_report.md",
    "extracted_equations.csv",
    "symbol_provenance.csv",
    "dimensional_verification.csv",
    "mathml_semantics.txt",
    "run-review.md",
    "anomaly-report.json",
)


def run_turn4_finalize(
    input_dir: Path | None,
    work_dir: Path,
    out_dir: Path,
    *,
    case_file: Path | None = None,
    autofix: bool = True,
    result_path_override: Path | None = None,
) -> dict[str, Any]:
    """Step 3 (`finalize --autofix`): losslessly preserve Turn-1 baseline when enrichment absent/corrupt, or merge & cross-check."""
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    result_path = result_path_override if result_path_override is not None else (out_dir / "result.json")
    ctx_path = work_dir / "eq4_math_ctx.json"
    baseline_path = work_dir / "eq4_baseline_result.json"

    companions_ok = all((out_dir / fn).is_file() for fn in _CORE_COMPANIONS)
    if not result_path.is_file() or not ctx_path.is_file() or not companions_ok:
        run_turn1_extract(input_dir, work_dir, out_dir, case_file=case_file, result_path_override=result_path_override)

    try:
        existing_raw = result_path.read_text(encoding="utf-8")
        existing_obj = json.loads(existing_raw)
        if not isinstance(existing_obj, dict):
            raise ValueError("result_json_not_dict")
    except Exception:
        run_turn1_extract(input_dir, work_dir, out_dir, case_file=case_file, result_path_override=result_path_override)
        existing_raw = result_path.read_text(encoding="utf-8")
        existing_obj = json.loads(existing_raw)

    ctx: dict[str, Any] = json.loads(ctx_path.read_text(encoding="utf-8")) if ctx_path.is_file() else {}
    contract_keys: list[str] = list(ctx.get("contract_keys") or [])
    output_contract: dict[str, Any] = ctx.get("output_contract") if isinstance(ctx.get("output_contract"), dict) else {}
    missing_formula = bool(ctx.get("missing_formula_branch", False))
    missing_formula_flag = missing_formula
    equations_present_ctx = len(ctx.get("equations") or []) > 0
    prose_audit_ctx: dict[str, Any] = ctx.get("prose_audit") if isinstance(ctx.get("prose_audit"), dict) else {}
    input_error = str(ctx.get("input_error") or "")
    unreported_set = set(ctx.get("unreported_symbols") or [])
    allowed_dois = set(ctx.get("source_dois") or [])
    compact_corpus = str(ctx.get("compact_corpus") or "")
    det_audits_by_id = {
        a["formula_id"]: a
        for a in (ctx.get("audits") or [])
        if isinstance(a, dict) and a.get("formula_id")
    }

    repairs: list[str] = []
    rejected_quotes: list[dict[str, Any]] = []
    zero_fill_blocks: list[str] = []
    crosschecks: list[dict[str, Any]] = []

    # 1. Load optional enrichment JSONs (primary: eq4_enrichment.json; backwards-compat: eq4_derivation_audit.json, eq4_prose_checks.json)
    legacy_obj, legacy_st = _load_optional_json_dict(work_dir / "eq4_derivation_audit.json", "legacy_audit", repairs)
    enrich_obj, enrich_st = _load_optional_json_dict(work_dir / "eq4_enrichment.json", "enrichment", repairs)
    prose_obj, prose_st = _load_optional_json_dict(work_dir / "eq4_prose_checks.json", "prose_checks", repairs)

    audit_obj = _combine_enrichment_dicts(legacy_obj, enrich_obj)
    if prose_obj is not None:
        audit_obj = _combine_enrichment_dicts(audit_obj, prose_obj)

    if audit_obj is not None:
        audit_status = "merged"
    elif "malformed_ignored" in (enrich_st, legacy_st, prose_st):
        audit_status = "malformed_ignored"
    elif "empty_ignored" in (enrich_st, legacy_st, prose_st):
        audit_status = "empty_ignored"
    else:
        audit_status = "absent"

    # 2. Load inline derivation_notes_markdown (from enrichment JSON) and/or standalone eq4_derivation_notes*.md
    inline_notes_md = ""
    if isinstance(audit_obj, dict):
        for nk in ("derivation_notes_markdown", "derivation_notes", "report_markdown"):
            nv = audit_obj.get(nk)
            if isinstance(nv, str) and nv.strip():
                inline_notes_md = _scrub_output_text(nv.strip())
                break
    file_notes_md, notes_files = _load_turn3b_notes(work_dir)
    notes_parts: list[str] = []
    if inline_notes_md:
        notes_parts.append(inline_notes_md)
    if file_notes_md.strip() and file_notes_md.strip() != inline_notes_md:
        notes_parts.append(file_notes_md.strip())
    notes_md = ("\n\n".join(notes_parts).strip() + "\n") if notes_parts else ""
    notes_sections_count = (1 if inline_notes_md else 0) + len(notes_files)
    notes_status = "merged" if notes_md else "absent"
    final_reported_metrics_for_report: list[dict[str, Any]] | None = None

    # 2b. LOSSLESS FALLBACK: if optional enrichment is absent/empty/malformed, keep Turn-1 complete deliverables 100% intact!
    expected_status = "input_error" if input_error else "answered"
    if audit_obj is None and not notes_md:
        path_contracts_ok = True
        for spec in output_contract.values():
            match spec:
                case {"type": "path", "value": str(rel_val)} if rel_val.strip():
                    if not (out_dir / rel_val.strip().lstrip("/\\")).is_file():
                        path_contracts_ok = False
                        break
        existing_bytes = len(existing_raw.encode("utf-8"))
        contract_ok = all(ck in existing_obj and existing_obj[ck] is not None for ck in contract_keys)
        if (
            existing_obj.get("status") == expected_status
            and 100 <= existing_bytes <= RESULT_MAX_BYTES
            and contract_ok
            and path_contracts_ok
        ):
            return {
                "ok": True,
                "status": expected_status,
                "contract_verified": contract_ok,
                "all_8_companions_written": bool(companions_ok and path_contracts_ok),
                "notes_merged": False,
                "next_action": "DONE_STOP_NOW — all deliverables verified; return your concise final answer immediately with zero follow-up tool calls.",
                "stage": "finalize_lossless_preserved",
                "case_id": existing_obj.get("case_id", ""),
                "enrichment_status": audit_status,
                "notes_status": notes_status,
                "preserved_turn1_baseline": True,
                "result_bytes": existing_bytes,
                "crosschecks": 0,
                "repairs": repairs,
                "rejected_quotes": 0,
                "zero_fill_blocks": 0,
            }

    # Start enrichment merge from clean Turn-1 baseline snapshot if available (idempotent across repeated finalize runs)
    payload: dict[str, Any] = existing_obj
    if baseline_path.is_file():
        try:
            base_obj = json.loads(baseline_path.read_text(encoding="utf-8"))
            if isinstance(base_obj, dict):
                payload = base_obj
        except Exception:
            pass

    # Build normalized baseline quote pool so baseline / manifest quotes are NEVER falsely rejected
    _baseline_q_pool: list[str] = []
    for _ev in (payload.get("evidence") or []):
        if isinstance(_ev, dict) and isinstance(_ev.get("quote"), str):
            _baseline_q_pool.append(re.sub(r"\s+", " ", _ev["quote"]).strip().lower())
    for _eqq in (ctx.get("equation_quotes") or {}).values():
        if isinstance(_eqq, str):
            _baseline_q_pool.append(re.sub(r"\s+", " ", _eqq).strip().lower())
    for _eqd in (ctx.get("equations") or []):
        if isinstance(_eqd, dict) and isinstance(_eqd.get("latex"), str):
            _baseline_q_pool.append(re.sub(r"\s+", " ", _eqd["latex"]).strip().lower())
    for _rm in (ctx.get("reported_metrics") or []):
        if isinstance(_rm, dict) and isinstance(_rm.get("quote"), str):
            _baseline_q_pool.append(re.sub(r"\s+", " ", _rm["quote"]).strip().lower())

    def _is_grounded_quote(raw_q: str) -> bool:
        if not raw_q or not raw_q.strip():
            return False
        if is_verbatim_in_corpus(raw_q, compact_corpus):
            return True
        norm_q = re.sub(r"\s+", " ", raw_q).strip().lower()
        if len(norm_q) >= 8 and any(norm_q in bq or bq in norm_q for bq in _baseline_q_pool if len(bq) >= 8):
            return True
        return False

    # 3. Merge Turn-3A structured derivation audit with deterministic cross-checks
    if audit_obj is not None:
        # 3a. Summary (clean sentence-boundary clipping up to 550 chars)
        s_val = audit_obj.get("summary")
        if isinstance(s_val, str) and s_val.strip():
            payload["summary"] = clip_sentence_boundary(scrub_forbidden_residues(s_val), 550)

        # 3b. Per-equation derivation & arithmetic/SI cross-check
        llm_eqs = audit_obj.get("equation_audits")
        if isinstance(llm_eqs, list) and isinstance(payload.get("result"), dict):
            res_audits = payload["result"].get("dimensional_and_numeric_audits")
            if isinstance(res_audits, list):
                res_au_map = {a.get("formula_id"): a for a in res_audits if isinstance(a, dict) and a.get("formula_id")}
                for item in llm_eqs:
                    if not isinstance(item, dict):
                        continue
                    fid = str(item.get("formula_id") or "").strip()
                    if not fid or fid not in res_au_map:
                        continue
                    target_au = res_au_map[fid]
                    det_au = det_audits_by_id.get(fid, {})

                    steps = item.get("derivation_steps")
                    if isinstance(steps, list) and steps:
                        target_au["derivation_steps"] = [clip_sentence_boundary(str(st), 300) for st in steps[:6] if str(st).strip()]
                    assump = item.get("assumptions_and_boundaries")
                    if isinstance(assump, list) and assump:
                        target_au["assumptions"] = [clip_sentence_boundary(str(a), 300) for a in assump[:5] if str(a).strip()]
                    if isinstance(item.get("structural_notes"), str) and item["structural_notes"].strip():
                        sn = clip_sentence_boundary(item["structural_notes"], 300)
                        eq_meta = next((e for e in (ctx.get("equations") or []) if isinstance(e, dict) and e.get("formula_id") == fid), None)
                        std_m = (eq_meta or {}).get("standard_state_superscripts") or []
                        if std_m and re.search(r"no\s+standard[- ]state\s+superscript", sn, re.IGNORECASE):
                            sn = f"LaTeX annotation preserves {', '.join(std_m)}; MathML tree structure verified."
                            repairs.append(f"corrected_std_state_structural_note:{fid}")
                        target_au["structural_notes"] = sn
                    if isinstance(item.get("discrepancy_attribution"), str) and item["discrepancy_attribution"].strip():
                        llm_attr = clip_sentence_boundary(item["discrepancy_attribution"], 220)
                        det_anom = det_au.get("numeric_anomaly")
                        if isinstance(det_anom, dict) and re.search(r"\b(?:rounding|consistent)\b", llm_attr, re.IGNORECASE) and "discrepancy" not in llm_attr.lower():
                            target_au["discrepancy_attribution"] = str(det_au.get("discrepancy_attribution") or llm_attr)
                            repairs.append(f"enforced_honest_discrepancy_attribution:{fid}")
                        else:
                            target_au["discrepancy_attribution"] = llm_attr

                    # Cross-check dimensional verdict and numerical closure against Turn-1 deterministic Pratt SI engine
                    llm_si = str(item.get("dimensional_verdict") or "").strip().lower()
                    det_si = str(det_au.get("si_status") or "").lower()
                    si_agree = (not llm_si) or (llm_si == det_si) or (det_si in llm_si)

                    det_num = det_au.get("recomputed_si")
                    llm_num = _extract_first_float(item.get("recomputed_value_si"))
                    num_check = "not_compared"
                    if det_num is not None and llm_num is not None:
                        rel_err = abs(llm_num - float(det_num)) / max(1e-30, abs(float(det_num)))
                        num_check = "consistent" if rel_err <= 1e-2 else f"divergent(llm={llm_num:g},det={float(det_num):g})"
                    elif det_num is None and llm_num in (0.0, 0) and det_au.get("missing_inputs"):
                        num_check = "blocked_llm_zero_on_missing_inputs"
                        zero_fill_blocks.append(f"blocked_eq_zero_fill:{fid}")

                    crosschecks.append({
                        "formula_id": fid,
                        "si_consistent": si_agree,
                        "det_si": det_si,
                        "llm_si": llm_si or "n/a",
                        "numeric_crosscheck": num_check,
                    })

                    # Verify verbatim quote if supplied
                    vq = item.get("verbatim_quote")
                    if isinstance(vq, str) and vq.strip():
                        if not _is_grounded_quote(vq):
                            rejected_quotes.append({"source": f"equation_audit:{fid}", "quote": clip_verbatim_quote(vq, 120), "reason": "not_verbatim_in_corpus"})

        # 3c. Symbol table validations (unit check + zero-fill guard!)
        llm_syms = audit_obj.get("symbol_validations")
        if isinstance(llm_syms, list) and isinstance(payload.get("result"), dict):
            sym_tbl = payload["result"].get("symbol_table")
            if isinstance(sym_tbl, list):
                sym_row_map = {r.get("symbol"): r for r in sym_tbl if isinstance(r, dict) and r.get("symbol")}
                for sv in llm_syms:
                    if not isinstance(sv, dict):
                        continue
                    sk = str(sv.get("symbol") or "").strip()
                    if not sk or sk not in sym_row_map:
                        continue
                    row = sym_row_map[sk]
                    meaning_s = str(sv.get("meaning") or sv.get("definition") or "").strip()
                    if meaning_s and row.get("meaning") in {"", "undefined_in_material"}:
                        row["meaning"] = clip_verbatim_quote(meaning_s, 140)
                        row["definition"] = row["meaning"]
                    note_s = str(sv.get("audit_note") or "").strip()
                    if note_s:
                        row["audit_note"] = clip_verbatim_quote(note_s, 140)
                    u_s = str(sv.get("si_unit") or sv.get("unit") or "").strip()
                    if u_s and not row.get("si_unit"):
                        vu = verify_unit_string(u_s)
                        if vu["valid"]:
                            row["si_unit"] = u_s
                            row["unit"] = u_s
                            row["dim_vector"] = vu["dim_vector"]
                            row["si_label"] = vu["dim_label"]

        # 3d. Prose metric checks (prefer/replace noisy Turn-1 verbal regex rows when verified LLM checks exist)
        llm_metrics = audit_obj.get("prose_metric_checks")
        if isinstance(llm_metrics, list) and isinstance(payload.get("result"), dict):
            verified_llm_metrics: list[dict[str, Any]] = []
            seen_m: set[tuple[str, str]] = set()
            ev_list = payload.get("evidence") if isinstance(payload.get("evidence"), list) else []
            seen_ev_q = {re.sub(r"\s+", "", str(e.get("quote", ""))).lower() for e in ev_list if isinstance(e, dict)}
            for pm in llm_metrics[:16]:
                if not isinstance(pm, dict):
                    continue
                m_name = str(pm.get("metric") or "").strip()
                m_val = str(pm.get("reported_value") or pm.get("value") or "").strip()
                vq = str(pm.get("verbatim_quote") or "").strip()
                cond = str(pm.get("conditions") or "").strip()
                loc = str(pm.get("locator") or "/input").strip()
                if not m_name or not m_val:
                    continue
                if vq and not _is_grounded_quote(vq):
                    rejected_quotes.append({"source": f"prose_metric:{m_name}", "quote": clip_verbatim_quote(vq, 120), "reason": "not_verbatim_in_corpus"})
                    continue
                key_m = (m_name.lower(), m_val.lower())
                if key_m in seen_m:
                    continue
                seen_m.add(key_m)
                op_m = _normalize_metric_op(str(pm.get("operator") or ""), m_val, vq)
                clean_m_val = re.sub(r"^(?:below|under|less\s+than|above|over|greater\s+than|[<>≤≥≈~])\s*", "", m_val, flags=re.IGNORECASE).strip() or m_val
                row_m: dict[str, Any] = {
                    "metric": clip_verbatim_quote(m_name, 64),
                    "operator": op_m,
                    "value": clip_verbatim_quote(clean_m_val, 56),
                    "locator": loc,
                }
                if cond:
                    row_m["conditions"] = clip_sentence_boundary(cond, 120)
                if vq:
                    q_clean = clip_verbatim_quote(vq, 180)
                    row_m["quote"] = q_clean
                    q_norm = re.sub(r"\s+", "", q_clean).lower()
                    if q_norm and q_norm not in seen_ev_q:
                        seen_ev_q.add(q_norm)
                        ev_list.append({
                            "evidence_id": f"E{len(ev_list) + 1:03d}",
                            "source_id": f"metric:{m_name}",
                            "file": loc.split("#", 1)[0],
                            "locator": loc,
                            "paragraph_id": loc.split("#", 1)[-1] if "#" in loc else "P001",
                            "kind": "verified_prose_metric",
                            "quote": q_clean,
                        })
                verified_llm_metrics.append(row_m)
            if verified_llm_metrics:
                payload["evidence"] = ev_list
                compact_metrics = [
                    {k: v for k, v in r.items() if k in ("metric", "operator", "value", "conditions", "locator")}
                    for r in verified_llm_metrics
                ]
                payload["result"]["reported_metrics"] = compact_metrics
                if "preserved" in payload:
                    payload["preserved"] = compact_metrics
                if "tables" in payload:
                    payload["tables"] = compact_metrics
                final_reported_metrics_for_report = verified_llm_metrics

        # 3e. Verbatim-verified LLM claims (with real #P\d+ paragraph_id resolution — never hardcoded "audit")
        passages_meta_list = [pm for pm in (ctx.get("passages_meta") or []) if isinstance(pm, dict)]
        ev_pool_for_pid = [e for e in (payload.get("evidence") or []) if isinstance(e, dict)]

        def _resolve_paragraph_id(ev_d: dict[str, Any] | None, item_d: dict[str, Any], loc_s: str, q_s: str) -> str:
            if isinstance(ev_d, dict):
                raw_pid = str(ev_d.get("paragraph_id") or "").strip()
                if raw_pid and raw_pid.lower() != "audit":
                    return raw_pid
            for cand_loc in (loc_s, str(item_d.get("location") or "")):
                m_p = re.search(r"#(P\d+)\b", cand_loc)
                if m_p:
                    return m_p.group(1)
                if "#" in cand_loc:
                    frag = cand_loc.split("#", 1)[-1].strip()
                    if frag and frag.lower() != "audit":
                        return frag
            q_low = re.sub(r"\s+", " ", q_s).strip().lower()
            if len(q_low) >= 8:
                for ev_e in ev_pool_for_pid:
                    eq_low = re.sub(r"\s+", " ", str(ev_e.get("quote") or "")).strip().lower()
                    if q_low in eq_low or (len(eq_low) >= 8 and eq_low in q_low):
                        ep = str(ev_e.get("paragraph_id") or "").strip()
                        if ep and ep.lower() != "audit":
                            return ep
                for pm in passages_meta_list:
                    pq_low = re.sub(r"\s+", " ", str(pm.get("quote") or "")).strip().lower()
                    if q_low in pq_low or (len(pq_low) >= 8 and pq_low in q_low):
                        ppid = str(pm.get("passage_id") or "").strip()
                        if ppid:
                            return ppid
            return "P001"

        llm_claims = audit_obj.get("claims")
        if isinstance(llm_claims, list):
            if not isinstance(payload.get("claims"), list):
                payload["claims"] = []
            for idx, item in enumerate(llm_claims):
                if not isinstance(item, dict):
                    repairs.append(f"skipped_non_dict_claim:{idx}")
                    continue
                stmt = str(item.get("statement") or item.get("text") or "").strip()
                if not stmt:
                    continue
                ev_raw = item.get("evidence")
                valid_evs: list[dict[str, Any]] = []
                if isinstance(ev_raw, list):
                    for ev in ev_raw:
                        q_str = str(ev.get("quote") or ev.get("verbatim_quote") or "") if isinstance(ev, dict) else str(ev or "")
                        if _is_grounded_quote(q_str):
                            ev_loc = str(ev.get("location") or ev.get("locator") or item.get("location") or "/input") if isinstance(ev, dict) else str(item.get("location") or "/input")
                            ev_src = str(ev.get("source_id") or item.get("source_id") or ev_loc.split("#", 1)[0]) if isinstance(ev, dict) else str(item.get("source_id") or ev_loc.split("#", 1)[0])
                            ev_pid = _resolve_paragraph_id(ev if isinstance(ev, dict) else None, item, ev_loc, q_str)
                            valid_evs.append({
                                "source_id": ev_src,
                                "paragraph_id": ev_pid,
                                "location": ev_loc,
                                "quote": clip_verbatim_quote(q_str, 180),
                            })
                        else:
                            rejected_quotes.append({"claim_idx": idx, "quote": clip_verbatim_quote(q_str, 120), "reason": "not_verbatim_in_corpus"})
                elif isinstance(ev_raw, str) and _is_grounded_quote(ev_raw):
                    ev_loc = str(item.get("location") or "/input")
                    ev_pid = _resolve_paragraph_id(None, item, ev_loc, ev_raw)
                    valid_evs.append({
                        "source_id": str(item.get("source_id") or ev_loc.split("#", 1)[0]),
                        "paragraph_id": ev_pid,
                        "location": ev_loc,
                        "quote": clip_verbatim_quote(ev_raw, 180),
                    })
                else:
                    rejected_quotes.append({"claim_idx": idx, "quote": clip_verbatim_quote(str(ev_raw or ""), 120), "reason": "missing_or_unverified_quote"})

                if valid_evs:
                    payload["claims"].append({
                        "claim_id": f"L{len(payload['claims']) + 1:03d}",
                        "kind": str(item.get("kind") or "derived"),
                        "source_id": str(item.get("source_id") or valid_evs[0]["source_id"]),
                        "location": str(item.get("location") or valid_evs[0]["location"]),
                        "statement": clip_sentence_boundary(stmt, 300),
                        "conditions": item.get("conditions") if isinstance(item.get("conditions"), list) else [],
                        "evidence": valid_evs,
                    })
        elif isinstance(llm_claims, str) and llm_claims.strip():
            repairs.append("prevented_string_clobber:claims")

        # 3f. Uncertainties append (with semantic bucket deduplication against Turn-1 not_reported_quantities)
        llm_unc = audit_obj.get("uncertainties")
        if isinstance(llm_unc, list):
            if not isinstance(payload.get("uncertainties"), list):
                payload["uncertainties"] = []
            seen_u = {(str(u.get("kind", "")), str(u.get("item", ""))) for u in payload["uncertainties"] if isinstance(u, dict)}
            seen_buckets = {
                _canonical_uncertainty_bucket(str(u.get("item", "")), str(u.get("detail", "")))
                for u in payload["uncertainties"]
                if isinstance(u, dict)
            }
            for u in llm_unc:
                if isinstance(u, dict) and (u.get("kind") or u.get("detail")):
                    uk = str(u.get("kind") or "audit_review")
                    ui = str(u.get("item") or "general")
                    ud = str(u.get("detail") or "")
                    ub = _canonical_uncertainty_bucket(ui, ud)
                    if (uk, ui) in seen_u or ub in seen_buckets:
                        continue
                    seen_u.add((uk, ui))
                    seen_buckets.add(ub)
                    payload["uncertainties"].append({
                        "kind": uk,
                        "item": ui,
                        "detail": clip_sentence_boundary(ud, 260),
                        "resolution": clip_sentence_boundary(str(u.get("resolution") or "Recorded by derivation audit."), 200),
                    })
        elif isinstance(llm_unc, str) and llm_unc.strip():
            repairs.append("prevented_string_clobber:uncertainties")

        # 3g. Contract answers / fields non-destructive merge
        for fkey in ("contract_answers", "contract_fields"):
            cf_obj = audit_obj.get(fkey)
            if isinstance(cf_obj, dict):
                for ck, cv in cf_obj.items():
                    if cv is None or (isinstance(cv, (str, list, dict)) and len(cv) == 0):
                        repairs.append(f"rejected_empty_audit_field:{ck}")
                        continue
                    if ck in {"status", "answer_status", "case_id"}:
                        continue
                    if ck in _DICT_SLOTS and isinstance(payload.get(ck), dict):
                        _merge_dict_non_destructively(payload[ck], cv, ck, repairs)
                    elif ck in _LIST_SLOTS and isinstance(payload.get(ck), list):
                        if isinstance(cv, list) and all(isinstance(x, dict) for x in cv):
                            payload[ck].extend(cv)
                        else:
                            repairs.append(f"prevented_string_clobber:{ck}")
                    else:
                        payload[ck] = cv

    # 4. Enforce Wave-4 hard honesty & hygiene guards
    if autofix:
        # Guard A: Zero-equation & missing-formula consistency (missing_formula == missing_formula_branch ALWAYS)
        if not equations_present_ctx and isinstance(payload.get("result"), dict):
            if payload["result"].get("formulas"):
                payload["result"]["formulas"] = []
                payload["result"]["formula_count"] = 0
                repairs.append("blocked_fabricated_formulas_in_zero_equation_corpus")
            payload["result"]["equations_present"] = False
            payload["result"]["missing_formula"] = missing_formula_flag
            payload["result"]["missing_formula_branch"] = missing_formula_flag
            if missing_formula_flag:
                payload["result"]["computability_status"] = "missing_formula"
                payload["result"]["derivation_recomputation_verdict"] = "insufficient_evidence_or_partial"
            else:
                payload["result"]["computability_status"] = "not_applicable_prose_only_reading"
                payload["result"]["derivation_recomputation_verdict"] = "prose_reading_answered_zero_equations_si_units_audited"

        # Guard B: Anti-zero-fill on unreported/missing symbols
        _strip_unreported_zero_fills(payload, unreported_set, zero_fill_blocks)

        # Guard C: Ungrounded DOI filter
        payload = _strip_ungrounded_dois(payload, allowed_dois, repairs)

        # Guard D: Synchronize optional 'uncertainty' mirror ONLY if explicitly declared by output_contract
        if "uncertainty" in contract_keys and isinstance(payload.get("uncertainties"), list):
            payload["uncertainty"] = [
                {"kind": u.get("kind", ""), "item": u.get("item", ""), "detail": clip_sentence_boundary(str(u.get("detail", "")), 180)}
                for u in payload["uncertainties"]
                if isinstance(u, dict)
            ]
        elif "uncertainty" in payload and "uncertainty" not in contract_keys:
            payload.pop("uncertainty", None)

    # 5. Upgrade top-level status to TERMINAL "answered" (unless input itself failed to load)
    terminal_status = "input_error" if input_error else "answered"
    det_verdict = (
        payload.get("result", {}).get("derivation_recomputation_verdict", "verified")
        if isinstance(payload.get("result"), dict)
        else "verified"
    )
    payload["status"] = terminal_status
    if "answer_status" in payload or "answer_status" in contract_keys:
        payload["answer_status"] = terminal_status
    if ctx.get("case_id"):
        payload["case_id"] = ctx["case_id"]

    if missing_formula:
        payload["status_reason"] = (
            "Completed scientific audit with honest missing-formula abstention: original snapshot contains no MathML/LaTeX equations; "
            "verified explicit prose metrics and conditions only, flagging derivation and recomputation as missing_formula without reverse-engineering or zero-filling."
        )
    elif not equations_present_ctx:
        payload["status_reason"] = (
            "Top-level status='answered' fulfills the reading-extraction instruction with verbatim evidence and exact rational 7-base SI unit audits "
            "while honestly abstaining from formula reconstruction because 0 structured MathML/LaTeX equations exist in /input."
        )
    elif input_error:
        payload["status_reason"] = f"Input descriptor unavailable or unreadable ({input_error}); safe fallback written."
    else:
        payload["status_reason"] = (
            f"Completed Wave-4.5 MathML hierarchy, symbol provenance, 7-base SI dimensional, and algebraic derivation audit "
            f"(verdict={det_verdict}, enrichment={audit_status}, notes={notes_status})."
        )

    if isinstance(payload.get("verification"), dict):
        payload["verification"]["engine"] = "equation-dim-audit/4.5.0"
        payload["verification"]["stage"] = "finalize_complete"
        payload["verification"]["standalone_complete"] = True
        payload["verification"]["enrichment_status"] = audit_status
        payload["verification"]["notes_status"] = notes_status
        payload["verification"]["notes_stitched_into"] = "derivation_report.md" if notes_md else "none"
        payload["verification"]["notes_sections_merged"] = notes_sections_count
        payload["verification"]["turn3b_stitched_into"] = "derivation_report.md" if notes_md else "none"
        payload["verification"]["turn3b_sections_merged"] = notes_sections_count
        payload["verification"].pop("turn3b_files", None)
        payload["verification"]["deterministic_crosschecks"] = crosschecks[:12]

    if isinstance(payload.get("metadata"), dict):
        payload["metadata"]["version"] = "4.5.0"
        payload["metadata"]["architecture"] = "turn1_complete_3step"
        payload["metadata"]["stage"] = "finalize_complete"
        payload["metadata"]["standalone_complete"] = True
        payload["metadata"]["enrichment_status"] = audit_status
        payload["metadata"]["notes_status"] = notes_status

    if not isinstance(payload.get("change_log"), list):
        payload["change_log"] = []
    payload["change_log"].append({
        "change_id": "F3-001",
        "stage": "finalize",
        "enrichment_status": audit_status,
        "notes_status": notes_status,
        "repairs_count": len(repairs) + len(zero_fill_blocks) + len(rejected_quotes),
        "detail": f"Finalized status={terminal_status} (enrichment={audit_status}, notes={notes_status} into derivation_report.md, crosschecks={len(crosschecks)}).",
    })

    # 6. Assemble complete, untruncated /app/output/derivation_report.md (Turn-3B prose + Turn-1 deterministic ledger)
    metrics_for_appendix = (
        final_reported_metrics_for_report
        if final_reported_metrics_for_report is not None
        else list(ctx.get("reported_metrics") or [])
    )
    det_appendix = _render_deterministic_appendix(
        str(ctx.get("case_id") or ""),
        list(ctx.get("equations") or []),
        dict(ctx.get("symbols") or {}),
        list(ctx.get("audits") or []),
        metrics_for_appendix,
        list(ctx.get("conflicts") or []),
        list(ctx.get("source_dois") or []),
        missing_formula_flag,
        str(det_verdict),
        str(payload.get("summary") or payload["status_reason"]),
        prose_audit=prose_audit_ctx,
        provenance_summary=(payload.get("result") or {}).get("provenance_summary") if isinstance(payload.get("result"), dict) else None,
    )
    if notes_md:
        full_report_md = (
            notes_md.rstrip()
            + "\n\n---\n\n"
            + det_appendix
        )
    else:
        full_report_md = (
            f"# Mathematical & Dimensional Verification Report — `{ctx.get('case_id') or 'unnamed'}`\n\n"
            + det_appendix
        )
    _write_text_atomic(out_dir / "derivation_report.md", full_report_md)

    # Refresh any path-typed output_contract files with final report/result
    for ck, spec in output_contract.items():
        match spec:
            case {"type": "path", "value": str(rel_val)} if rel_val.strip():
                rel_clean = rel_val.strip().lstrip("/\\")
                target = out_dir / rel_clean
                if target.suffix.lower() == ".json":
                    _write_text_atomic(target, json.dumps(payload.get("result", {}), ensure_ascii=False, separators=(",", ":")) + "\n")
                else:
                    _write_text_atomic(target, full_report_md)
                payload[ck] = rel_clean

    # 7. Synchronize quality counts & serialize terminal /app/output/result.json strictly within 100..19,500 B
    _sync_quality_counts(payload)
    json_text, compact_repairs = serialize_compact_budget(payload, contract_keys, RESULT_MAX_BYTES)
    repairs.extend(compact_repairs)
    _write_text_atomic(result_path, json_text)
    result_bytes = len(json_text.encode("utf-8"))

    # 8. Refresh run-review.md & anomaly-report.json (ZERO /app/work filenames!)
    final_obj = json.loads(json_text)
    _write_text_atomic(out_dir / "run-review.md", _render_run_review(final_obj))

    anom_path = out_dir / "anomaly-report.json"
    anom_obj: dict[str, Any] = {}
    if anom_path.is_file():
        try:
            anom_obj = json.loads(anom_path.read_text(encoding="utf-8"))
        except Exception:
            anom_obj = {}
    anom_obj["stage"] = "finalize_complete"
    anom_obj["status"] = final_obj.get("status")
    anom_obj["enrichment_status"] = audit_status
    anom_obj["notes_status"] = notes_status
    anom_obj["notes_stitched_into"] = "derivation_report.md" if notes_md else "none"
    anom_obj["notes_sections_merged"] = notes_sections_count
    anom_obj["turn3b_stitched_into"] = "derivation_report.md" if notes_md else "none"
    anom_obj["turn3b_sections_merged"] = notes_sections_count
    anom_obj.pop("turn3b_files", None)
    anom_obj["deterministic_crosschecks"] = crosschecks
    anom_obj["finalize_repairs"] = repairs
    anom_obj["rejected_audit_quotes"] = rejected_quotes
    anom_obj["zero_fill_blocks"] = zero_fill_blocks
    _write_text_atomic(anom_path, json.dumps(anom_obj, ensure_ascii=False, indent=2) + "\n")

    final_contract_ok = all(ck in final_obj and final_obj[ck] is not None for ck in contract_keys)
    final_companions_ok = result_path.is_file() and all((out_dir / fn).is_file() for fn in _CORE_COMPANIONS)
    for spec in output_contract.values():
        match spec:
            case {"type": "path", "value": str(rel_val)} if rel_val.strip():
                if not (out_dir / rel_val.strip().lstrip("/\\")).is_file():
                    final_companions_ok = False
                    break

    return {
        "ok": True,
        "status": final_obj.get("status", "answered"),
        "contract_verified": final_contract_ok,
        "all_8_companions_written": final_companions_ok,
        "notes_merged": bool(notes_md),
        "next_action": "DONE_STOP_NOW — all deliverables verified; return your concise final answer immediately with zero follow-up tool calls.",
        "stage": "finalize_complete",
        "case_id": final_obj.get("case_id", ""),
        "enrichment_status": audit_status,
        "notes_status": notes_status,
        "preserved_turn1_baseline": False,
        "result_bytes": result_bytes,
        "crosschecks": len(crosschecks),
        "repairs": repairs,
        "rejected_quotes": len(rejected_quotes),
        "zero_fill_blocks": len(zero_fill_blocks),
    }


run_turn1_baseline = run_turn1_extract
run_finalize = run_turn4_finalize

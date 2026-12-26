"""Work-dossier generator, non-blocking contract autofix auditor, CSV exporter, and 22 KiB guard.

Key invariants:
  1. Stage 1 (`build_work_dossier`) writes ONLY under `/app/work` — NEVER pre-writes `/app/output/result.json`.
  2. Stage 3 (`finalize_output_contract`) NEVER overwrites `/app/output/derivation_audit.md` or
     `/app/output/formula_report.md`, NEVER exits non-zero, NEVER prints Windows host paths,
     enforces Case-3 honest abstention & anti-zero-fill checks, and keeps `result.json <= 22,528 B`.
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any

from .abstention_probe import AbstentionAssessment, SymbolRecord
from .mml_parser import CorpusBundle, FormulaNode
from .si_algebra import EquationAudit

RESULT_MAX_BYTES = 22_528
ALLOWED_STATUSES: frozenset[str] = frozenset(
    {"answered", "partial", "insufficient_evidence", "input_error"}
)


def parse_contract_keys(case_payload: dict[str, Any]) -> list[tuple[str, str]]:
    """Extract (key_name, description) pairs from either dict or list `output_contract`."""
    raw = case_payload.get("output_contract")
    pairs: list[tuple[str, str]] = []
    if isinstance(raw, dict):
        for k, v in raw.items():
            desc = json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v or "")
            pairs.append((str(k), desc))
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict) and item.get("name"):
                pairs.append((str(item["name"]), str(item.get("description") or "")))
            elif isinstance(item, str) and item.strip():
                pairs.append((item.strip(), ""))
    return pairs


def _build_state_payload(
    bundle: CorpusBundle,
    symbols: list[SymbolRecord],
    audits: list[EquationAudit],
    abstention: AbstentionAssessment,
) -> dict[str, Any]:
    return {
        "case_id": bundle.case_id,
        "contract_keys": [k for k, _ in parse_contract_keys(bundle.case_payload)],
        "has_publisher_xml": bundle.has_publisher_xml,
        "has_source_formulas_xml": bundle.has_source_formulas_xml,
        "files_inventoried": bundle.files_inventoried,
        "files_unreadable": bundle.files_unreadable,
        "raw_numeric_tables": bundle.raw_numeric_tables,
        "abstention": abstention.as_dict(),
        "formulas": [f.as_dict() for f in bundle.formulas],
        "symbols": [s.as_dict() for s in symbols],
        "audits": [a.as_dict() for a in audits],
        "paragraphs_count": len(bundle.paragraphs),
    }


def build_work_dossier(
    bundle: CorpusBundle,
    symbols: list[SymbolRecord],
    audits: list[EquationAudit],
    abstention: AbstentionAssessment,
    work_dir: Path,
) -> dict[str, Any]:
    """Write Stage-1 inspection artifacts ONLY inside `work_dir` (never pre-write result.json)."""
    work_dir.mkdir(parents=True, exist_ok=True)
    state = _build_state_payload(bundle, symbols, audits, abstention)

    (work_dir / "extracted_state.json").write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    # Compact high-SNR Chinese dossier for Turn-2 parallel read
    lines: list[str] = [
        f"# 公式解析与量纲预审简报 | `{bundle.case_id}`",
        "",
        f"- **契约键**：`{', '.join(state['contract_keys']) or '(未声明，默认 case_id/status/result/evidence/claims/uncertainties)'}`",
        f"- **XML 源**：`publisher-source.xml={bundle.has_publisher_xml}`, `source-formulas.xml={bundle.has_source_formulas_xml}`",
        f"- **提取统计**：公式 `{len(bundle.formulas)}` 条 | 符号 `{len(symbols)}` 个 | 段落 `{len(bundle.paragraphs)}` 段 | 原始数据表 `{len(bundle.raw_numeric_tables)}` 份",
        f"- **缺失分支警报（Case-3 诚实边界）**：`missing_formula_branch={abstention.missing_formula_branch}` | 推荐状态：`{abstention.recommended_status}`",
        f"- **判定说明**：{abstention.rationale}",
    ]
    if abstention.missing_artifacts:
        lines.append(f"- **缺失对象清单**：`{', '.join(abstention.missing_artifacts)}`")
    if bundle.files_unreadable:
        lines.append(f"- **不可读/跳过文件**：`{json.dumps(bundle.files_unreadable, ensure_ascii=False)}`")

    lines.extend(["", "## 1. 提取公式与结构核验"])
    if not bundle.formulas:
        lines.append("- 未检测到 MathML/LaTeX 公式节点。请仅核对正文明确指标与条件，严禁反推公式或填 0。")
    else:
        audit_by_id = {a.formula_id: a for a in audits}
        for fn in bundle.formulas:
            au = audit_by_id.get(fn.formula_id)
            lines.append(f"### `{fn.formula_id}` {fn.label} — `{fn.locator}` (`{fn.representation}`)")
            lines.append(f"- LaTeX: `{fn.latex_canonical}`")
            if fn.annotation_tex and fn.annotation_tex != fn.latex_canonical:
                lines.append(f"- Annotation TeX: `{fn.annotation_tex}`")
            lines.append(f"- Algebraic Expr: `{fn.expr_canonical}`")
            lines.append(f"- 符号集合: `{', '.join(fn.symbols) or '(none)'}`")
            if au is not None:
                lines.append(
                    f"- 7 维 SI 齐次: `{au.si_status}` (LHS=`{au.lhs_si}`, RHS=`{au.rhs_si}`, issues=`{au.si_issues}`)"
                )
                lines.append(
                    f"- 数值复算: `{au.numeric_status}` | SI 值=`{au.numeric_value_formatted or 'N/A'}` | "
                    f"链式输入=`{au.chained_inputs}` | 缺失值符号=`{au.missing_numeric_symbols}`"
                )
                if au.reported_comparison:
                    lines.append(f"- 与论文报告值比对: `{json.dumps(au.reported_comparison, ensure_ascii=False)}`")
                if au.asymptotic_limits:
                    lim_txt = "; ".join(
                        f"{x['symbol']}->0+:{x['limit_to_0_plus']}, ->oo:{x['limit_to_infinity']}"
                        for x in au.asymptotic_limits
                    )
                    lines.append(f"- SymPy 渐近极限: `{lim_txt}`")

    lines.extend(["", "## 2. 符号三态溯源表（禁止对 `not_reported` 填 0）"])
    if not symbols:
        lines.append("- 未提取到结构化符号。")
    else:
        lines.append("| 符号 | 定义 | 报告值 | 原单位 | SI 换算值 | 7 维 SI 向量 [M,L,T,I,Θ,N,J] | 来源三态 | 定位 |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for s in symbols[:45]:
            val_s = f"{s.reported_value:.12g}" if s.reported_value is not None else "null"
            si_s = f"{s.si_value:.12g}" if s.si_value is not None else "null"
            vec_s = json.dumps(s.si_vector_7dim) if s.si_vector_7dim is not None else "null"
            lines.append(
                f"| `{s.symbol}` | {s.definition[:45]} | `{val_s}` | `{s.reported_unit or '-'}` | "
                f"`{si_s}` | `{vec_s}` | `{s.provenance}` | `{s.source_locator}` |"
            )

    dossier_text = "\n".join(lines) + "\n"
    (work_dir / "formula_dossier.md").write_text(dossier_text[:10000], encoding="utf-8")

    # Source digest with stable paragraph IDs for verbatim quoting
    digest_lines: list[str] = []
    for p in bundle.paragraphs[:80]:
        digest_lines.append(f"[{p.paragraph_id} | {p.source_rel} | {p.section}] {p.text}")
    if not digest_lines:
        for rel, txt in list(bundle.source_texts_by_rel.items())[:8]:
            digest_lines.append(f"=== {rel} ===\n{txt[:2500]}")
    (work_dir / "source_excerpts.txt").write_text(
        ("\n\n".join(digest_lines) + "\n")[:18000],
        encoding="utf-8",
    )

    inhomogeneous_cnt = sum(1 for a in audits if a.si_status == "inhomogeneous_violation")
    return {
        "stage": "inspect_complete",
        "case_id": bundle.case_id,
        "recommended_status": abstention.recommended_status,
        "missing_formula_branch": abstention.missing_formula_branch,
        "has_publisher_xml": bundle.has_publisher_xml,
        "has_source_formulas_xml": bundle.has_source_formulas_xml,
        "formulas_extracted": len(bundle.formulas),
        "symbols_cataloged": len(symbols),
        "inhomogeneous_count": inhomogeneous_cnt,
        "read_next": [
            "/input/case.json",
            "/input/task.md",
            "/app/work/formula_dossier.md",
            "/app/work/source_excerpts.txt",
        ],
        "next_action": "READ_FOUR_FILES_THEN_WRITE_REPORT_MD_FIRST_THEN_RESULT_JSON_NEXT",
    }


def _write_companion_csvs(
    output_dir: Path,
    formulas: list[FormulaNode],
    symbols: list[SymbolRecord],
    audits: list[EquationAudit],
) -> list[str]:
    written: list[str] = []

    f_csv = output_dir / "formulas_catalog.csv"
    if not f_csv.is_file():
        with f_csv.open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["formula_id", "locator", "label", "representation", "latex", "expr", "symbols"])
            for fn in formulas:
                w.writerow([fn.formula_id, fn.locator, fn.label, fn.representation, fn.latex_canonical, fn.expr_canonical, ";".join(fn.symbols)])
        written.append("formulas_catalog.csv")

    s_csv = output_dir / "symbols_ledger.csv"
    if not s_csv.is_file():
        with s_csv.open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["symbol", "definition", "reported_value", "reported_unit", "si_value", "si_label", "si_vector_7dim", "provenance", "source_locator"])
            for s in symbols:
                w.writerow([
                    s.symbol,
                    s.definition,
                    "" if s.reported_value is None else f"{s.reported_value:.12g}",
                    s.reported_unit,
                    "" if s.si_value is None else f"{s.si_value:.12g}",
                    s.si_label,
                    json.dumps(s.si_vector_7dim) if s.si_vector_7dim is not None else "",
                    s.provenance,
                    s.source_locator,
                ])
        written.append("symbols_ledger.csv")

    d_csv = output_dir / "dimensional_checks.csv"
    if not d_csv.is_file():
        with d_csv.open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["formula_id", "locator", "si_status", "lhs_si", "rhs_si", "si_issues", "numeric_status", "numeric_value_si", "chained_inputs", "missing_numeric_symbols"])
            for a in audits:
                w.writerow([
                    a.formula_id,
                    a.locator,
                    a.si_status,
                    a.lhs_si,
                    a.rhs_si,
                    ";".join(a.si_issues),
                    a.numeric_status,
                    a.numeric_value_formatted,
                    ";".join(a.chained_inputs),
                    ";".join(a.missing_numeric_symbols),
                ])
        written.append("dimensional_checks.csv")

    return written


def _default_for_contract_key(
    key: str,
    bundle: CorpusBundle,
    symbols: list[SymbolRecord],
    audits: list[EquationAudit],
    abstention: AbstentionAssessment,
) -> Any:
    lk = key.lower()
    if lk in {"case_id", "case_identifiers"}:
        return bundle.case_id
    if lk in {"status", "answer_status", "state"}:
        return abstention.recommended_status
    if "status_reason" in lk:
        return abstention.rationale
    if "uncertain" in lk or "limit" in lk or "missing" in lk or "conflict" in lk:
        items: list[dict[str, str]] = []
        for ma in abstention.missing_artifacts:
            items.append({
                "kind": "missing_source_artifact",
                "item": ma,
                "detail": abstention.rationale,
                "resolution": "已如实标记为缺失，未反推公式亦未以 0 替代未知量。",
            })
        for s in symbols:
            if s.provenance == "not_reported":
                items.append({
                    "kind": "symbol_not_reported",
                    "item": s.symbol,
                    "detail": f"符号 {s.symbol} 在输入材料中未给出完整定义或数值。",
                    "resolution": "保留为 null，未进行零值填充或猜测性代入。",
                })
        return items
    if "evidence" in lk or "anchor" in lk or "locator" in lk or lk == "sources":
        ev: list[dict[str, str]] = []
        for fn in bundle.formulas[:10]:
            ev.append({
                "source_id": fn.source_rel,
                "location": fn.locator,
                "quote": (fn.context_excerpt or fn.latex_canonical)[:220],
            })
        for p in bundle.paragraphs[:8]:
            ev.append({
                "source_id": p.source_rel,
                "location": f"{p.source_rel}#{p.paragraph_id}",
                "quote": p.text[:220],
            })
        return ev or [{"source_id": "input", "location": "input_inventory", "quote": "输入目录未包含可读正文段落。"}]
    if "claim" in lk or "finding" in lk or "conclusion" in lk:
        claims: list[dict[str, Any]] = []
        for fn in bundle.formulas[:8]:
            au = next((a for a in audits if a.formula_id == fn.formula_id), None)
            claims.append({
                "kind": "reported",
                "source_id": fn.source_rel,
                "location": fn.locator,
                "text": f"公式 {fn.formula_id} ({fn.label}): {fn.latex_canonical}；量纲状态={au.si_status if au else 'extracted'}",
                "evidence": (fn.context_excerpt or fn.latex_canonical)[:200],
            })
        if not claims:
            claims.append({
                "kind": "reported",
                "source_id": bundle.paragraphs[0].source_rel if bundle.paragraphs else "input",
                "location": f"{bundle.paragraphs[0].source_rel}#{bundle.paragraphs[0].paragraph_id}" if bundle.paragraphs else "input",
                "text": abstention.rationale,
                "evidence": bundle.paragraphs[0].text[:200] if bundle.paragraphs else "missing_source_materials",
            })
        return claims
    if "change" in lk or "log" in lk:
        return [{"step": "formula_ledger_autofix", "action": "verified_contract_and_abstention_boundary"}]
    if "coverage" in lk or "scope" in lk:
        return {
            "files_read": [f["path"] for f in bundle.files_inventoried],
            "files_unreadable": bundle.files_unreadable,
            "paragraphs_read": len(bundle.paragraphs),
            "formulas_extracted": len(bundle.formulas),
        }
    if "summary" in lk or "abstract" in lk:
        return abstention.rationale
    if lk in {"result", "deliverable", "report", "analysis", "formulas"}:
        return {
            "missing_formula_branch": abstention.missing_formula_branch,
            "missing_artifacts": abstention.missing_artifacts,
            "formulas": [f.as_dict() for f in bundle.formulas],
            "symbols": [s.as_dict() for s in symbols],
            "dimensional_and_numeric_audits": [a.as_dict() for a in audits],
        }
    return {
        "status": abstention.recommended_status,
        "summary": abstention.rationale,
        "formula_count": len(bundle.formulas),
        "symbol_count": len(symbols),
    }


def _check_verbatim_evidence(result_obj: dict[str, Any], bundle: CorpusBundle) -> dict[str, int]:
    corpus_flat = re.sub(r"\s+", " ", "\n".join(bundle.source_texts_by_rel.values())).lower()
    checked = 0
    matched = 0
    ev = result_obj.get("evidence")
    if isinstance(ev, list):
        for item in ev:
            if not isinstance(item, dict):
                continue
            q = re.sub(r"\s+", " ", str(item.get("quote") or "")).strip()
            if len(q) < 6:
                continue
            checked += 1
            probe = q[:80].lower()
            if probe in corpus_flat:
                matched += 1
    return {"quotes_checked": checked, "quotes_verbatim_matched": matched}


def _detect_zero_fill_violations(result_obj: dict[str, Any], symbols: list[SymbolRecord]) -> list[str]:
    """Flag if any symbol marked `not_reported` was illicitly assigned numeric 0 in result.json."""
    unreported = {s.symbol for s in symbols if s.provenance == "not_reported"}
    if not unreported:
        return []
    hits: list[str] = []

    def _scan(obj: Any) -> None:
        if isinstance(obj, dict):
            sym_nm = obj.get("symbol") or obj.get("name")
            if isinstance(sym_nm, str) and sym_nm in unreported:
                for vk in ("value", "reported_value", "si_value", "numeric_value"):
                    if vk in obj and obj[vk] in (0, 0.0, "0", "0.0"):
                        hits.append(f"suspected_zero_fill:{sym_nm}.{vk}={obj[vk]}")
            for v in obj.values():
                _scan(v)
        elif isinstance(obj, list):
            for el in obj:
                _scan(el)

    _scan(result_obj)
    return hits


def _serialize_within_budget(payload: dict[str, Any], max_bytes: int = RESULT_MAX_BYTES) -> tuple[str, list[str]]:
    repairs: list[str] = []
    pretty = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if len(pretty.encode("utf-8")) <= max_bytes:
        return pretty, repairs

    compact = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
    repairs.append("switched_to_compact_json_to_meet_22528B_limit")
    if len(compact.encode("utf-8")) <= max_bytes:
        return compact, repairs

    # Gentle progressive trimming of secondary verbose fields while preserving all top-level keys
    trimmed = json.loads(compact)
    for field_name in ("context_excerpt", "verbatim_quote", "quote", "evidence"):
        def _trim_strings(obj: Any, lim: int = 140) -> None:
            if isinstance(obj, dict):
                for k, v in list(obj.items()):
                    if k == field_name and isinstance(v, str) and len(v) > lim:
                        obj[k] = v[:lim]
                    else:
                        _trim_strings(v, lim)
            elif isinstance(obj, list):
                for el in obj:
                    _trim_strings(el, lim)

        _trim_strings(trimmed)
        cand = json.dumps(trimmed, ensure_ascii=False, separators=(",", ":")) + "\n"
        if len(cand.encode("utf-8")) <= max_bytes:
            repairs.append(f"trimmed_secondary_field:{field_name}")
            return cand, repairs

    # Trim oversized prose string fields only as last resort
    for k, v in list(trimmed.items()):
        if isinstance(v, str) and len(v) > 1500:
            trimmed[k] = v[:1500]
            repairs.append(f"capped_long_string:{k}")
    cand = json.dumps(trimmed, ensure_ascii=False, separators=(",", ":")) + "\n"
    if len(cand.encode("utf-8")) > max_bytes and isinstance(trimmed.get("result"), dict):
        for subk in ("formulas", "symbols", "dimensional_and_numeric_audits"):
            if isinstance(trimmed["result"].get(subk), list) and len(trimmed["result"][subk]) > 12:
                trimmed["result"][subk] = trimmed["result"][subk][:12]
                repairs.append(f"capped_result_list:{subk}")
        cand = json.dumps(trimmed, ensure_ascii=False, separators=(",", ":")) + "\n"
    return cand, repairs


def finalize_output_contract(
    bundle: CorpusBundle,
    symbols: list[SymbolRecord],
    audits: list[EquationAudit],
    abstention: AbstentionAssessment,
    output_dir: Path,
    autofix: bool = True,
    target_result_path: Path | None = None,
) -> dict[str, Any]:
    """Non-blocking contract & abstention auditor. Always returns clean dict; never exits != 0."""
    output_dir.mkdir(parents=True, exist_ok=True)
    res_path = target_result_path if target_result_path is not None else (output_dir / "result.json")

    issues: list[str] = []
    soft_repairs: list[str] = []

    result_obj: dict[str, Any] = {}
    if res_path.is_file():
        try:
            loaded = json.loads(res_path.read_text(encoding="utf-8-sig"))
            if isinstance(loaded, dict):
                result_obj = loaded
            else:
                issues.append("result_json_root_not_object")
        except Exception as exc:
            issues.append(f"result_json_parse_error:{type(exc).__name__}")
    else:
        if autofix:
            soft_repairs.append("synthesized_missing_result_json_from_extracted_state")
        else:
            issues.append("result_json_missing")

    # 1. Exact case_id enforcement
    if result_obj.get("case_id") != bundle.case_id:
        if autofix:
            result_obj["case_id"] = bundle.case_id
            soft_repairs.append("aligned_case_id")
        else:
            issues.append("case_id_mismatch")

    # 2. Enforce declared output_contract keys (or default minimal reading contract)
    contract_pairs = parse_contract_keys(bundle.case_payload)
    required_keys = [k for k, _ in contract_pairs] or [
        "case_id",
        "status",
        "result",
        "evidence",
        "claims",
        "uncertainties",
    ]
    missing_before: list[str] = []
    for k in required_keys:
        if k not in result_obj or result_obj[k] is None:
            missing_before.append(k)
            if autofix:
                result_obj[k] = _default_for_contract_key(k, bundle, symbols, audits, abstention)
                soft_repairs.append(f"autofilled_contract_key:{k}")
            else:
                issues.append(f"missing_contract_key:{k}")

    # 3. Honest status & Case-3 Adversarial Abstention Guard
    cur_status = str(result_obj.get("status") or "").strip()
    if cur_status not in ALLOWED_STATUSES:
        if autofix:
            result_obj["status"] = abstention.recommended_status
            soft_repairs.append(f"normalized_status:{abstention.recommended_status}")
            cur_status = abstention.recommended_status
        else:
            issues.append(f"invalid_status:{cur_status}")

    if abstention.missing_formula_branch and cur_status == "answered":
        if autofix:
            result_obj["status"] = abstention.recommended_status
            soft_repairs.append(f"enforced_case3_abstention_status:{abstention.recommended_status}")
            unc = result_obj.get("uncertainties")
            if not isinstance(unc, list):
                unc = []
            unc.append({
                "kind": "missing_formula_or_raw_data_branch",
                "item": ", ".join(abstention.missing_artifacts) or "source_formulas_and_raw_data",
                "detail": abstention.rationale,
                "resolution": f"按诚实弃权原则降级为 {abstention.recommended_status}，未反推公式或填 0。",
            })
            result_obj["uncertainties"] = unc
        else:
            issues.append("case3_missing_branch_cannot_be_answered")

    # 4. Anti-zero-fill check for unreported symbols
    zero_hits = _detect_zero_fill_violations(result_obj, symbols)
    if zero_hits:
        issues.extend(zero_hits)

    # 5. Verbatim quote verification metric
    quote_stats = _check_verbatim_evidence(result_obj, bundle)

    # 6. Serialize result.json within <= 22,528 B budget
    serialized, size_repairs = _serialize_within_budget(result_obj, max_bytes=RESULT_MAX_BYTES)
    soft_repairs.extend(size_repairs)
    res_path.parent.mkdir(parents=True, exist_ok=True)
    res_path.write_text(serialized, encoding="utf-8")
    final_bytes = len(serialized.encode("utf-8"))

    # 7. Write companion CSV tables (non-destructive: only if absent) when writing to an output directory
    companion_written: list[str] = []
    if target_result_path is None:
        companion_written = _write_companion_csvs(output_dir, bundle.formulas, symbols, audits)

    # Check if human-readable derivation report exists (never overwrite it!)
    report_bytes = 0
    for cand_name in ("derivation_audit.md", "formula_report.md", "formula_analysis.md"):
        rp = output_dir / cand_name
        if rp.is_file():
            report_bytes = rp.stat().st_size
            break

    missing_after = [k for k in required_keys if k not in result_obj or result_obj[k] is None]
    audit_ok = (len(issues) == 0) and (len(missing_after) == 0) and (final_bytes <= RESULT_MAX_BYTES)

    return {
        "stage": "audit_verified",
        "case_id": bundle.case_id,
        "status": result_obj.get("status"),
        "audit_ok": audit_ok,
        "missing_formula_branch": abstention.missing_formula_branch,
        "result_json_bytes": final_bytes,
        "result_json_within_22kib": final_bytes <= RESULT_MAX_BYTES,
        "report_md_bytes": report_bytes,
        "contract_keys_missing": missing_after,
        "quote_verification": quote_stats,
        "companion_csvs_created": companion_written,
        "soft_repairs": soft_repairs,
        "issues": issues,
        "next_action": "STOP_AND_SUMMARIZE" if audit_ok else "REVIEW_ISSUES_AND_RETRY_ONCE",
    }

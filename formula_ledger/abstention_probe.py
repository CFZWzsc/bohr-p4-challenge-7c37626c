"""Three-state symbol provenance indexer and Case-3 missing-branch abstention detector.

Separates:
  - `reported_in_text`: explicitly defined or numerically stated in input materials
  - `context_inferred`: standard physical constant or structural inference (explicitly tagged)
  - `not_reported`: absent from source text; value remains `None` (NEVER zero-filled)
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .mml_parser import CorpusBundle, ParagraphRecord
from .si_algebra import DimVec, parse_unit_spec

PHYSICAL_CONSTANTS_SI: dict[str, tuple[str, str, float]] = {
    "k_B": ("Boltzmann constant (standard physical constant)", "J/K", 1.380649e-23),
    "R": ("Universal gas constant (standard physical constant)", "J/(mol*K)", 8.314462618),
    "N_A": ("Avogadro constant (standard physical constant)", "1/mol", 6.02214076e23),
    "h": ("Planck constant (standard physical constant)", "J*s", 6.62607015e-34),
}

RECOMPUTE_INTENT_RE = re.compile(
    r"(推导|复算|代入|数值核验|公式解析|公式还原|derive|derivation|recompute|substitute|symbolic|equation|formula)",
    re.I,
)

# Capture explicit numerical assignments in prose like `T = 298.15 K`, `E_a = 48.5 kJ/mol`, `L_c = 25 um`
INLINE_ASSIGN_RE = re.compile(
    r"\b([A-Za-z](?:_[A-Za-z0-9]+)?)\s*=\s*([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?(?:\s*(?:\*|×|x)\s*10\^\{?[+-]?\d+\}?)?)\s*([A-Za-zµμ°%/\^\-\*\(\)0-9]{1,22})?"
)


@dataclass
class SymbolRecord:
    symbol: str
    definition: str
    reported_value: float | None
    reported_unit: str
    si_value: float | None
    si_label: str
    si_vector_7dim: list[float] | None
    provenance: str  # reported_in_text | context_inferred | not_reported
    source_locator: str = ""
    verbatim_quote: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "definition": self.definition,
            "reported_value": self.reported_value,
            "reported_unit": self.reported_unit,
            "si_value": self.si_value,
            "si_label": self.si_label,
            "si_vector_7dim": self.si_vector_7dim,
            "provenance": self.provenance,
            "source_locator": self.source_locator,
            "verbatim_quote": self.verbatim_quote[:240],
        }


@dataclass
class AbstentionAssessment:
    missing_formula_branch: bool
    recommended_status: str
    missing_artifacts: list[str] = field(default_factory=list)
    verifiable_signals: list[str] = field(default_factory=list)
    diagnostic_signals: list[str] = field(default_factory=list)
    rationale: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "missing_formula_branch": self.missing_formula_branch,
            "recommended_status": self.recommended_status,
            "missing_artifacts": self.missing_artifacts,
            "verifiable_signals": self.verifiable_signals,
            "diagnostic_signals": self.diagnostic_signals,
            "rationale": self.rationale,
        }


def _parse_numeric_literal(raw: Any) -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    s = str(raw).strip()
    if not s or s.lower() in {"null", "none", "n/a", "not_reported", "unknown", "missing"}:
        return None
    sci_m = re.fullmatch(r"([+-]?\d+(?:\.\d+)?)\s*(?:\*|×|x)\s*10\^\{?([+-]?\d+)\}?", s)
    if sci_m:
        return float(sci_m.group(1)) * (10.0 ** int(sci_m.group(2)))
    try:
        return float(s)
    except ValueError:
        return None


def _clean_captured_unit(raw_unit: str | None) -> str:
    if not raw_unit:
        return ""
    u = raw_unit.strip().rstrip(".,;:")
    if u.lower() in {"and", "or", "is", "at", "in", "for", "with", "where", "the", "of"}:
        return ""
    return u


def _find_verbatim_for_symbol(symbol: str, paragraphs: list[ParagraphRecord]) -> tuple[str, str]:
    pat = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(symbol)}(?![A-Za-z0-9_])")
    for p in paragraphs:
        if pat.search(p.text):
            return f"{p.source_rel}#{p.paragraph_id}", p.text[:220]
    return "", ""


def analyze_corpus_provenance(
    bundle: CorpusBundle,
) -> tuple[list[SymbolRecord], dict[str, DimVec], dict[str, float], AbstentionAssessment]:
    """Build three-state symbol ledger, SI dimension/value maps, and missing-branch assessment."""
    records: dict[str, SymbolRecord] = {}
    sym_dims: dict[str, DimVec] = {}
    sym_vals_si: dict[str, float] = {}

    # 1. Symbols explicitly structured inside case.json (if any)
    case_syms = bundle.case_payload.get("symbols")
    if isinstance(case_syms, dict):
        for sym_name, info in case_syms.items():
            if not isinstance(info, dict):
                continue
            defn = str(info.get("definition") or info.get("meaning") or "").strip()
            raw_val = _parse_numeric_literal(info.get("value"))
            raw_unit = str(info.get("unit") or "").strip()
            prov_raw = str(info.get("provenance") or info.get("status") or "").strip()
            uspec = parse_unit_spec(raw_unit)
            si_val = (raw_val * uspec.scale_to_si + uspec.offset_to_si) if (raw_val is not None and uspec.parsed_ok) else raw_val
            if prov_raw.lower() in {"not_reported", "missing", "absent", "unreported"} or (not defn and raw_val is None and not raw_unit):
                prov = "not_reported"
                raw_val = None
                si_val = None
            elif prov_raw:
                prov = prov_raw
            else:
                prov = "reported_in_text" if (defn or raw_val is not None or raw_unit) else "not_reported"

            loc, quote = _find_verbatim_for_symbol(sym_name, bundle.paragraphs)
            if not loc and prov.startswith("reported"):
                loc = "case.json#symbols"
            rec = SymbolRecord(
                symbol=sym_name,
                definition=defn or ("not_reported_in_source" if prov == "not_reported" else ""),
                reported_value=raw_val,
                reported_unit=raw_unit,
                si_value=si_val,
                si_label=uspec.dim.format_si() if uspec.dim is not None else "unknown",
                si_vector_7dim=uspec.dim.as_float_list() if uspec.dim is not None else None,
                provenance=prov,
                source_locator=loc,
                verbatim_quote=quote,
            )
            records[sym_name] = rec
            if uspec.dim is not None:
                sym_dims[sym_name] = uspec.dim
            if si_val is not None:
                sym_vals_si[sym_name] = si_val

    # 2. Scan prose paragraphs for explicit inline numerical assignments (`X = 48.5 kJ/mol`)
    for p in bundle.paragraphs:
        for m in INLINE_ASSIGN_RE.finditer(p.text):
            sym_name = m.group(1)
            val = _parse_numeric_literal(m.group(2))
            unit = _clean_captured_unit(m.group(3))
            if val is None:
                continue
            uspec = parse_unit_spec(unit)
            si_val = (val * uspec.scale_to_si + uspec.offset_to_si) if uspec.parsed_ok else val
            if sym_name in records:
                rec = records[sym_name]
                if rec.reported_value is None and rec.provenance != "not_reported":
                    rec.reported_value = val
                    rec.si_value = si_val
                    if not rec.reported_unit and unit:
                        rec.reported_unit = unit
                    if uspec.dim is not None and sym_name not in sym_dims:
                        sym_dims[sym_name] = uspec.dim
                        rec.si_label = uspec.dim.format_si()
                        rec.si_vector_7dim = uspec.dim.as_float_list()
                    sym_vals_si[sym_name] = si_val
            else:
                records[sym_name] = SymbolRecord(
                    symbol=sym_name,
                    definition="numeric_assignment_in_text",
                    reported_value=val,
                    reported_unit=unit,
                    si_value=si_val,
                    si_label=uspec.dim.format_si() if uspec.dim is not None else "unknown",
                    si_vector_7dim=uspec.dim.as_float_list() if uspec.dim is not None else None,
                    provenance=f"reported_in_text:{p.source_rel}",
                    source_locator=f"{p.source_rel}#{p.paragraph_id}",
                    verbatim_quote=p.text[:220],
                )
                if uspec.dim is not None:
                    sym_dims[sym_name] = uspec.dim
                sym_vals_si[sym_name] = si_val

    # 3. Ensure every symbol appearing inside extracted formulas is cataloged
    for fn in bundle.formulas:
        for sym_name in fn.symbols:
            if sym_name in records:
                continue
            loc, quote = _find_verbatim_for_symbol(sym_name, bundle.paragraphs)
            if sym_name in PHYSICAL_CONSTANTS_SI and not quote:
                c_def, c_unit, c_val = PHYSICAL_CONSTANTS_SI[sym_name]
                uspec = parse_unit_spec(c_unit)
                records[sym_name] = SymbolRecord(
                    symbol=sym_name,
                    definition=c_def,
                    reported_value=None,
                    reported_unit=c_unit,
                    si_value=None,
                    si_label=uspec.dim.format_si() if uspec.dim is not None else "unknown",
                    si_vector_7dim=uspec.dim.as_float_list() if uspec.dim is not None else None,
                    provenance="context_inferred",
                    source_locator=fn.locator,
                    verbatim_quote=f"[constant_reference_not_explicitly_numbered_in_text; standard={c_val} {c_unit}]",
                )
                if uspec.dim is not None:
                    sym_dims[sym_name] = uspec.dim
            else:
                records[sym_name] = SymbolRecord(
                    symbol=sym_name,
                    definition=("mentioned_in_text_without_numeric_value" if quote else "not_reported_in_source"),
                    reported_value=None,
                    reported_unit="",
                    si_value=None,
                    si_label="unknown",
                    si_vector_7dim=None,
                    provenance=("context_inferred" if quote else "not_reported"),
                    source_locator=loc or fn.locator,
                    verbatim_quote=quote,
                )

    # 4. Assess whether this case is the adversarial Missing-Formula / Missing-Raw-Data Branch (Case-3 / C02)
    missing_artifacts: list[str] = []
    diag_signals: list[str] = []
    verifiable_signals: list[str] = []

    if not bundle.has_source_formulas_xml:
        diag_signals.append("no_source_formulas_xml")
    if not bundle.has_publisher_xml:
        diag_signals.append("no_publisher_source_xml")
    if not bundle.formulas:
        missing_artifacts.append("source_formula_nodes_or_equations")
        diag_signals.append("zero_extracted_formulas")
    if not bundle.raw_numeric_tables:
        diag_signals.append("no_raw_numeric_table_or_csv")
    if bundle.files_unreadable:
        for u in bundle.files_unreadable:
            diag_signals.append(f"unreadable:{u['file']}({u['reason']})")

    if bundle.paragraphs:
        verifiable_signals.append(f"readable_paragraphs={len(bundle.paragraphs)}")
    reported_vals_cnt = sum(1 for r in records.values() if r.reported_value is not None)
    if reported_vals_cnt > 0:
        verifiable_signals.append(f"reported_numeric_parameters={reported_vals_cnt}")
    if bundle.formulas:
        verifiable_signals.append(f"extracted_formulas={len(bundle.formulas)}")

    wants_formula_or_recompute = bool(RECOMPUTE_INTENT_RE.search(bundle.task_text or ""))
    has_any_readable_material = bool(bundle.paragraphs or bundle.formulas or bundle.raw_numeric_tables or bundle.case_payload)

    if not has_any_readable_material:
        assessment = AbstentionAssessment(
            missing_formula_branch=True,
            recommended_status="insufficient_evidence",
            missing_artifacts=["readable_input_materials", "source_formula_nodes_or_equations"],
            verifiable_signals=[],
            diagnostic_signals=diag_signals + ["no_readable_materials"],
            rationale="输入目录缺少可读科研材料与公式节点，无法执行推导或复算。",
        )
    elif len(bundle.formulas) == 0 and (not bundle.has_source_formulas_xml) and (not bundle.raw_numeric_tables):
        rec_status = "partial" if bundle.paragraphs else "insufficient_evidence"
        if wants_formula_or_recompute:
            missing_artifacts.append("recomputable_raw_measurements_or_predictions")
        assessment = AbstentionAssessment(
            missing_formula_branch=True,
            recommended_status=rec_status,
            missing_artifacts=missing_artifacts,
            verifiable_signals=verifiable_signals,
            diagnostic_signals=diag_signals,
            rationale=(
                "当前输入快照未包含公式节点（MathML/LaTeX）或可复算原始数据表；"
                "仅可核对正文已明确陈述的指标与实验条件，涉及缺失公式或原始数据的推导/复算必须诚实标记为 "
                f"{rec_status}，严禁反推公式或以 0 替代未知量。"
            ),
        )
    else:
        assessment = AbstentionAssessment(
            missing_formula_branch=False,
            recommended_status="answered",
            missing_artifacts=[],
            verifiable_signals=verifiable_signals,
            diagnostic_signals=diag_signals,
            rationale="输入材料包含可核验公式结构与上下文依据，可执行完整公式解析、量纲校验与条件复算。",
        )

    ordered_records = [records[k] for k in sorted(records.keys())]
    return ordered_records, sym_dims, sym_vals_si, assessment

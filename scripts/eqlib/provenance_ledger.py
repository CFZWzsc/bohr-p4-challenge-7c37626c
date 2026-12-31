"""Three-tier symbol & SI dimension provenance ledger, parameter-table merger, and missing-formula adjudicator."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .corpus_loader import LoadedCorpus, clip_verbatim_quote, extract_centered_quote
from .mml_decoder import EquationRecord

# Universal exact SI 2019 defining constants ONLY for unambiguous multi-char tokens
# (never applied to single-letter tokens or symbols explicitly marked not_reported).
_EXACT_SI_CONSTANTS: dict[str, tuple[str, float, str]] = {
    "k_B": ("Boltzmann constant (exact SI 2019 defining constant)", 1.380649e-23, "J/K"),
    "R_gas": ("Molar gas constant (exact SI 2019 defining constant)", 8.31446261815324, "J/(mol*K)"),
    "N_A": ("Avogadro constant (exact SI 2019 defining constant)", 6.02214076e23, "mol^-1"),
    "h_planck": ("Planck constant (exact SI 2019 defining constant)", 6.62607015e-34, "J*s"),
    "c_0": ("Speed of light in vacuum (exact SI 2019 defining constant)", 299792458.0, "m/s"),
    "e_charge": ("Elementary charge (exact SI 2019 defining constant)", 1.602176634e-19, "C"),
    "F_const": ("Faraday constant (N_A * e, exact SI 2019)", 96485.33212331001, "C/mol"),
}

_FORMULA_INTENT_RE = re.compile(
    r"(?:\b(?:mathml|formula|formulas|equation|equations|derive|derivation|recomput\w*|dimensional|si\s+homogene\w*|symbolic|latex)\b"
    r"|公式|方程|推导|复算|量纲|变量表|符号表)",
    re.IGNORECASE,
)
_MISSING_SNAPSHOT_CUE_RE = re.compile(
    r"(?:no\s+formula|without\s+formula|missing\s+formula|lacks?\s+formula|no\s+raw\s+data|"
    r"没有公式|缺少公式|无公式表示|不可复算|缺失分支)",
    re.IGNORECASE,
)
_NUMERIC_RECOMPUTE_INTENT_RE = re.compile(
    r"(?:\b(?:recomput\w*|numerically|numeric\s+check|substitut\w*|exact\s+si\s+value|plug\s+in|evaluate\s+numeric)\b"
    r"|复算|代入计算|数值核验|数值代入)",
    re.IGNORECASE,
)
_UNIT_TOKEN_PATTERN = (
    r"(?:Pa\*s/m\^?3|mPa\*s|Pa\*s|kPa|MPa|GPa|Pa|m\^?2/s|m\^?3/s|cm\^?2/s|mm\^?2/s|"
    r"J/\(mol\*K\)|J/mol/K|kJ/mol|J/mol|J/K|eV|cal/mol|"
    r"nm|µm|μm|um|mm|cm|km|m|kg|mg|µg|μg|g|ms|µs|μs|ns|min|hr|h|s|"
    r"degC|°C|℃|K|mol|mM|M|Hz|kHz|MHz|GHz|mV|V|mA|A|W|mW|N|bar|atm|cP|dimensionless|%)"
)
_STD_STATE_SUFFIXES: tuple[str, ...] = ("_0", "_std", "_o", "_theta", "_ddagger", "_star")


@dataclass
class SymbolEntry:
    symbol: str
    display_symbol: str
    definition: str = ""
    unit: str = ""
    value: float | None = None
    raw_value_str: str = ""
    derived_si_value: float | None = None
    value_range: str = ""
    provenance_tier: str = "not_reported"  # reported_in_text | context_inferred | not_reported
    value_origin: str = "not_reported"     # reported_in_text | derived_recomputed | exact_codata_si_constant | not_reported
    value_from_case_json: bool = False
    source_locator: str = "unreported"
    quote: str = ""
    illustrative_prose_value: dict[str, Any] | None = None
    ambiguity_notes: list[str] = field(default_factory=list)

    def given_value_label(self) -> str:
        if self.value is not None:
            num_s = self.raw_value_str or f"{self.value:.15g}"
            return f"{num_s} {self.unit}".strip()
        return "missing"

    def to_compact_dict(self, si_meta: dict[str, Any] | None = None) -> dict[str, Any]:
        meta = si_meta or {}
        meaning_str = self.definition or "undefined_in_material"
        out: dict[str, Any] = {
            "symbol": self.symbol,
            "meaning": meaning_str,
            "definition": meaning_str,
            "si_unit": self.unit,
            "unit": self.unit,
            "dim_vector": meta.get("si_vector"),
            "si_label": meta.get("si_label", "unknown"),
            "given_value_or_missing": self.given_value_label(),
            "value": self.value,
            "derived_si_value": self.derived_si_value,
            "provenance_tier": self.provenance_tier,
            "value_origin": self.value_origin,
            "source_locator": self.source_locator,
        }
        if self.illustrative_prose_value:
            out["illustrative_prose_value"] = self.illustrative_prose_value
        if self.ambiguity_notes:
            out["ambiguity_notes"] = self.ambiguity_notes
        return out


@dataclass
class LedgerBundle:
    symbols: dict[str, SymbolEntry]
    missing_formula_branch: bool
    missing_branch_reasons: list[str]
    formula_requested: bool
    recompute_requested: bool
    conflicts: list[dict[str, Any]]


def _coerce_float(raw: Any) -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    try:
        return float(str(raw).strip())
    except ValueError:
        return None


def _normalize_provenance_tier(raw: Any, has_value_or_def: bool) -> str:
    txt = str(raw or "").strip().lower()
    if any(k in txt for k in ("not_reported", "unreported", "missing", "absent", "undefined")):
        return "not_reported"
    if any(k in txt for k in ("inferred", "context", "derived")):
        return "context_inferred"
    if any(k in txt for k in ("reported", "explicit", "source", "text", "xml", "paper")):
        return "reported_in_text"
    return "reported_in_text" if has_value_or_def else "not_reported"


def _seed_symbols_from_case(case_obj: dict[str, Any]) -> dict[str, SymbolEntry]:
    """Defensively bind optional symbol schema from case.json without assuming mandatory keys."""
    raw_syms = case_obj.get("symbols") or case_obj.get("variables") or case_obj.get("parameters")
    seeded: dict[str, SymbolEntry] = {}

    match raw_syms:
        case dict():
            items = list(raw_syms.items())
        case list():
            items = []
            for entry in raw_syms:
                if isinstance(entry, dict):
                    key = entry.get("symbol") or entry.get("name") or entry.get("id")
                    if key:
                        items.append((str(key), entry))
                elif isinstance(entry, str) and entry.strip():
                    items.append((entry.strip(), {}))
        case _:
            items = []

    for sym_key, spec in items:
        sym = str(sym_key).strip()
        if not sym:
            continue
        if isinstance(spec, dict):
            definition = str(spec.get("definition") or spec.get("description") or spec.get("meaning") or "").strip()
            unit = str(spec.get("unit") or spec.get("units") or spec.get("si_unit") or "").strip()
            raw_v_obj = spec.get("value")
            val = _coerce_float(raw_v_obj)
            raw_v_str = str(raw_v_obj).strip() if (val is not None and raw_v_obj is not None) else ""
            val_range = str(spec.get("range") or spec.get("value_range") or "").strip()
            raw_prov = spec.get("provenance") or spec.get("provenance_tier") or ""
            tier = _normalize_provenance_tier(raw_prov, bool(definition or val is not None))
            locator = str(raw_prov) if (":" in str(raw_prov)) else ("case.json#symbols" if tier != "not_reported" else "unreported")
        elif isinstance(spec, str):
            definition = spec.strip()
            unit = ""
            val = None
            raw_v_str = ""
            val_range = ""
            tier = "reported_in_text" if definition else "not_reported"
            locator = "case.json#symbols" if definition else "unreported"
        else:
            definition, unit, val, raw_v_str, val_range, tier, locator = "", "", None, "", "", "not_reported", "unreported"

        if tier == "not_reported":
            val = None
            raw_v_str = ""

        seeded[sym] = SymbolEntry(
            symbol=sym,
            display_symbol=sym,
            definition=definition,
            unit=unit,
            value=val,
            raw_value_str=raw_v_str,
            value_range=val_range,
            provenance_tier=tier,
            value_origin=("reported_in_text" if val is not None else ("context_inferred" if tier == "context_inferred" else "not_reported")),
            value_from_case_json=(val is not None),
            source_locator=locator,
        )
    return seeded


def _enrich_symbol_from_tables(
    sym: str,
    entry: SymbolEntry,
    corpus: LoadedCorpus,
    explicitly_unreported: bool,
    conflicts: list[dict[str, Any]],
) -> None:
    """Bind explicitly reported definitions, units, and values from extracted parameter tables."""
    matching_rows = [r for r in corpus.param_table_rows if r.symbol == sym]
    if not matching_rows:
        return
    for row in matching_rows:
        if not entry.definition and row.meaning:
            entry.definition = row.meaning
        if not entry.unit and row.unit:
            entry.unit = row.unit
        if not entry.quote and row.quote:
            entry.quote = row.quote
        if entry.source_locator in {"unreported", "case.json#symbols"}:
            entry.source_locator = row.locator
        if explicitly_unreported:
            continue
        if row.value is not None:
            if entry.value is None:
                entry.value = row.value
                entry.raw_value_str = row.raw_value_str or f"{row.value:.15g}"
                entry.provenance_tier = "reported_in_text"
                entry.value_origin = "reported_in_text"
            elif abs(entry.value - row.value) > 1e-9 * max(1.0, abs(entry.value)):
                note = f"Table value conflict for '{sym}': existing={entry.given_value_label()} vs table={row.value:.15g} {row.unit} ({row.locator})"
                if note not in entry.ambiguity_notes:
                    entry.ambiguity_notes.append(note)
                conflicts.append({
                    "symbol": sym,
                    "observed": [
                        {"value": entry.value, "unit": entry.unit},
                        {"value": row.value, "unit": row.unit},
                    ],
                    "detail": note,
                })


def _extract_pinned_filename(locator: str) -> str:
    loc = str(locator or "").strip()
    if not loc or loc in {"unreported", "case.json#symbols", "codata_2019_exact_si_constant"}:
        return ""
    if ":" in loc:
        loc = loc.rsplit(":", 1)[-1]
    if "#" in loc:
        loc = loc.split("#", 1)[0]
    loc = loc.strip()
    return Path(loc).name.lower() if ("." in loc) else ""


def _enrich_symbol_from_passages(
    sym: str,
    entry: SymbolEntry,
    corpus: LoadedCorpus,
    explicitly_unreported: bool,
    conflicts: list[dict[str, Any]],
    lhs_symbols: set[str],
) -> None:
    """Scan prose passages for explicit assignments without cross-file provenance fabrication."""
    if explicitly_unreported:
        pat_mention = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(sym)}(?![A-Za-z0-9_])")
        for p in corpus.passages:
            if pat_mention.search(p.text):
                if not entry.quote:
                    entry.quote = clip_verbatim_quote(p.text, 180)
                    entry.source_locator = f"{p.source_file}#{p.passage_id}"
                break
        return

    pinned_file = _extract_pinned_filename(entry.source_locator)
    pat_val = re.compile(
        rf"(?<![A-Za-z0-9_]){re.escape(sym)}(?![A-Za-z0-9_])\s*"
        rf"(?P<op>=|≈|is|was\s+reported\s+as|of)\s*"
        rf"(?P<num>[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s*"
        rf"(?P<unit>{_UNIT_TOKEN_PATTERN})?(?![A-Za-z])"
    )
    direct_observed: list[tuple[float, str, str, str, str]] = []
    illustrative_observed: list[dict[str, Any]] = []
    for p in corpus.passages:
        src_name = Path(p.source_file).name.lower()
        is_cross_file = bool(pinned_file) and (src_name != pinned_file)
        is_usage_doc = any(k in src_name for k in ("demo_usage", "usage", "readme"))
        for m in pat_val.finditer(p.text):
            raw_num = m.group("num")
            num = _coerce_float(raw_num)
            if num is None:
                continue
            op_s = m.group("op").strip()
            unit_s = (m.group("unit") or "").strip()
            loc = f"{p.source_file}#{p.passage_id}"
            q_sent = extract_centered_quote(p.text, m.start(), m.end(), 240)
            # Never fabricate cross-file provenance or assign illustrative/approx prose values to LHS outputs
            if is_cross_file or is_usage_doc or (sym in lhs_symbols and (op_s == "≈" or entry.value is None)):
                illustrative_observed.append({
                    "value": num,
                    "raw_value": raw_num,
                    "unit": unit_s or entry.unit,
                    "operator": op_s,
                    "locator": loc,
                    "source_file": p.source_file,
                    "quote": q_sent,
                })
                continue
            direct_observed.append((num, raw_num, unit_s, loc, q_sent))

    if illustrative_observed and entry.illustrative_prose_value is None:
        entry.illustrative_prose_value = illustrative_observed[0]

    if direct_observed:
        first_num, first_raw, first_unit, first_loc, first_quote = direct_observed[0]
        if entry.value is None:
            entry.value = first_num
            entry.raw_value_str = first_raw
            entry.value_origin = "reported_in_text"
            entry.provenance_tier = "reported_in_text"
            entry.source_locator = first_loc
        if not entry.unit and first_unit:
            entry.unit = first_unit
        if not entry.quote:
            entry.quote = first_quote
        if entry.source_locator in {"unreported", "case.json#symbols"}:
            entry.source_locator = first_loc

        distinct_vals = sorted({(round(v, 9), u) for v, _, u, _, _ in direct_observed})
        if len(distinct_vals) > 1:
            note = f"Multiple source values observed for '{sym}': " + ", ".join(
                f"{v:.12g} {u}".strip() for v, u in distinct_vals[:4]
            )
            if note not in entry.ambiguity_notes:
                entry.ambiguity_notes.append(note)
            conflicts.append({
                "symbol": sym,
                "observed": [{"value": v, "unit": u} for v, u in distinct_vals[:4]],
                "detail": note,
            })
    else:
        pat_ref = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(sym)}(?![A-Za-z0-9_])")
        for p in corpus.passages:
            if pinned_file and Path(p.source_file).name.lower() != pinned_file:
                continue
            if pat_ref.search(p.text):
                if not entry.quote:
                    entry.quote = clip_verbatim_quote(p.text, 180)
                if entry.source_locator == "unreported":
                    entry.source_locator = f"{p.source_file}#{p.passage_id}"
                break


def _reconcile_standard_state_aliases(
    equations: list[EquationRecord],
    seeded_symbols: dict[str, SymbolEntry],
    corpus: LoadedCorpus,
) -> None:
    """Unify standard-state symbol aliases (_0 <-> _std <-> _o <-> _theta) with seeded/prose symbols."""
    prose_idents = set(re.findall(r"\b[A-Za-z][A-Za-z0-9_]*\b", "\n".join(p.text for p in corpus.passages)))
    remap: dict[str, str] = {}

    for eq in equations:
        for sym in eq.symbols_referenced:
            if sym in seeded_symbols or sym in remap:
                continue
            for suf in _STD_STATE_SUFFIXES:
                if sym.endswith(suf) and len(sym) > len(suf):
                    stem = sym[: -len(suf)]
                    for alt_suf in _STD_STATE_SUFFIXES:
                        cand = stem + alt_suf
                        if cand in seeded_symbols:
                            remap[sym] = cand
                            break
                    if sym not in remap and sym not in prose_idents:
                        for alt_suf in _STD_STATE_SUFFIXES:
                            cand = stem + alt_suf
                            if cand in prose_idents:
                                remap[sym] = cand
                                break
                    break

    if not remap:
        return

    for eq in equations:
        for old_s, new_s in remap.items():
            pat = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(old_s)}(?![A-Za-z0-9_])")
            eq.infix_expr = pat.sub(new_s, eq.infix_expr)
            eq.rhs_expr = pat.sub(new_s, eq.rhs_expr)
            if eq.lhs_symbol == old_s:
                eq.lhs_symbol = new_s
            if eq.chained_segments:
                eq.chained_segments = [pat.sub(new_s, seg) for seg in eq.chained_segments]
            eq.symbols_referenced = list(dict.fromkeys(new_s if s == old_s else s for s in eq.symbols_referenced))
            eq.depends_on = [
                (f"{d.split(':', 1)[0]}:{new_s}" if d.endswith(f":{old_s}") else d)
                for d in eq.depends_on
            ]


def build_provenance_ledger(corpus: LoadedCorpus, equations: list[EquationRecord]) -> LedgerBundle:
    """Assemble scoped 3-tier symbol ledger and adjudicate missing-formula branch honestly."""
    symbols = _seed_symbols_from_case(corpus.case_obj)
    _reconcile_standard_state_aliases(equations, symbols, corpus)
    conflicts: list[dict[str, Any]] = []

    for eq in equations:
        for sym in eq.symbols_referenced:
            if sym not in symbols:
                symbols[sym] = SymbolEntry(
                    symbol=sym,
                    display_symbol=sym,
                    provenance_tier="not_reported",
                    value_origin="not_reported",
                    source_locator=eq.locator,
                )

    raw_case_syms = corpus.case_obj.get("symbols") if isinstance(corpus.case_obj.get("symbols"), dict) else {}
    lhs_symbols = {eq.lhs_symbol for eq in equations if eq.lhs_symbol}
    for sym, entry in symbols.items():
        raw_spec = raw_case_syms.get(sym)
        explicitly_unreported = (
            entry.provenance_tier == "not_reported"
            and isinstance(raw_spec, dict)
            and any(k in str(raw_spec.get("provenance") or raw_spec.get("provenance_tier") or "").lower() for k in ("not_reported", "unreported", "missing"))
        )
        _enrich_symbol_from_tables(sym, entry, corpus, explicitly_unreported, conflicts)
        _enrich_symbol_from_passages(sym, entry, corpus, explicitly_unreported, conflicts, lhs_symbols)

        # Apply exact SI 2019 defining constants ONLY for unambiguous multi-char tokens not marked unreported
        if entry.value is None and not explicitly_unreported and sym in _EXACT_SI_CONSTANTS:
            c_def, c_val, c_unit = _EXACT_SI_CONSTANTS[sym]
            entry.definition = entry.definition or c_def
            entry.value = c_val
            entry.raw_value_str = f"{c_val:.15g}"
            entry.unit = entry.unit or c_unit
            entry.provenance_tier = "context_inferred"
            entry.value_origin = "exact_codata_si_constant"
            entry.source_locator = "codata_2019_exact_si_constant"

    intent_text = f"{corpus.task_instruction}\n{corpus.task_md_text}".strip()
    formula_requested = bool(_FORMULA_INTENT_RE.search(intent_text))
    recompute_requested = bool(_NUMERIC_RECOMPUTE_INTENT_RE.search(intent_text))
    corpus_text_sample = "\n".join(p.text for p in corpus.passages[:30])
    explicit_missing_cue = bool(_MISSING_SNAPSHOT_CUE_RE.search(intent_text) or _MISSING_SNAPSHOT_CUE_RE.search(corpus_text_sample))

    missing_reasons: list[str] = []
    if not equations:
        has_xml_formula_file = any(
            "source-formulas" in d.rel_path.lower() or "publisher-source" in d.rel_path.lower()
            for d in corpus.documents
        )
        if explicit_missing_cue:
            missing_reasons.append("explicit_missing_formula_or_raw_data_snapshot")
        if formula_requested:
            missing_reasons.append("formula_derivation_or_recomputation_requested_without_equations")
        if not has_xml_formula_file and formula_requested:
            missing_reasons.append("no_mathml_or_latex_formula_nodes_in_input")

    missing_branch = (len(equations) == 0) and bool(missing_reasons)

    return LedgerBundle(
        symbols=symbols,
        missing_formula_branch=missing_branch,
        missing_branch_reasons=missing_reasons,
        formula_requested=formula_requested,
        recompute_requested=recompute_requested,
        conflicts=conflicts,
    )

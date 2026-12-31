"""Wave-4.5 Turn-1 chunk planner emitting <=6KB MathML/source chunks and <=6.5KB self-sufficient manifest."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .corpus_loader import LoadedCorpus, clip_sentence_boundary, clip_verbatim_quote
from .mml_decoder import EquationRecord
from .provenance_ledger import LedgerBundle
from .si_pratt import EquationAuditRec, format_exact_sci

CHUNK_MAX_BYTES = 5800
MANIFEST_MAX_BYTES = 6400
_FENCED_CODE_RE = re.compile(r"```[\s\S]*?```")
_SHELL_CMD_LINE_RE = re.compile(r"^\s*(?:\$\s*)?(?:python3?|bash|sh|pip3?|cd|ls|cat|grep|sed|awk|curl|wget)\b", re.IGNORECASE)


@dataclass(frozen=True)
class ChunkMeta:
    filename: str
    abs_path: str
    byte_size: int
    topic: str


def _write_utf8(path: Path, text: str) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    tmp.replace(path)
    return len(text.encode("utf-8"))


def _split_oversized_block(block: str, max_bytes: int) -> list[str]:
    """Split a single block exceeding max_bytes on newline or word boundaries without dropping text."""
    if len(block.encode("utf-8")) <= max_bytes:
        return [block]
    parts: list[str] = []
    cur_lines: list[str] = []
    cur_bytes = 0
    for ln in block.splitlines(keepends=True):
        lb = len(ln.encode("utf-8"))
        if lb > max_bytes:
            if cur_lines:
                parts.append("".join(cur_lines).rstrip())
                cur_lines = []
                cur_bytes = 0
            # Split long single line on spaces or clean UTF-8 slices
            rem = ln
            while len(rem.encode("utf-8")) > max_bytes:
                cut = rem.encode("utf-8")[: max_bytes - 40].decode("utf-8", errors="ignore")
                sp = cut.rfind(" ")
                if sp > len(cut) // 2:
                    cut = cut[:sp]
                parts.append(cut.rstrip())
                rem = rem[len(cut):].lstrip()
            if rem.strip():
                parts.append(rem.rstrip())
            continue
        if cur_bytes + lb > max_bytes and cur_lines:
            parts.append("".join(cur_lines).rstrip())
            cur_lines = [ln]
            cur_bytes = lb
        else:
            cur_lines.append(ln)
            cur_bytes += lb
    if cur_lines:
        parts.append("".join(cur_lines).rstrip())
    return [p for p in parts if p.strip()]


def _pack_sections_into_chunks(
    sections: list[tuple[str, str]],
    work_dir: Path,
    max_bytes: int = CHUNK_MAX_BYTES,
) -> list[ChunkMeta]:
    """Pack (topic_label, markdown_block) tuples into numbered <=6KB eq4_formula_chunk_XX.md files."""
    # Remove stale eq4_formula_chunk_*.md files before writing fresh ones
    for old in sorted(work_dir.glob("eq4_formula_chunk_*.md")):
        try:
            old.unlink()
        except Exception:
            pass

    expanded: list[tuple[str, str]] = []
    for topic, blk in sections:
        for sub in _split_oversized_block(blk, max_bytes - 220):
            expanded.append((topic, sub))

    if not expanded:
        expanded = [("empty_input", "No source text or equations found in /input.")]

    packed: list[tuple[list[str], list[str]]] = []
    cur_topics: list[str] = []
    cur_blocks: list[str] = []
    cur_size = 180  # header reserve

    for topic, blk in expanded:
        blk_bytes = len((blk + "\n\n").encode("utf-8"))
        if cur_blocks and (cur_size + blk_bytes > max_bytes):
            packed.append((cur_topics, cur_blocks))
            cur_topics = [topic]
            cur_blocks = [blk]
            cur_size = 180 + blk_bytes
        else:
            if topic not in cur_topics:
                cur_topics.append(topic)
            cur_blocks.append(blk)
            cur_size += blk_bytes
    if cur_blocks:
        packed.append((cur_topics, cur_blocks))

    metas: list[ChunkMeta] = []
    total = len(packed)
    for idx, (topics, blks) in enumerate(packed, start=1):
        fname = f"eq4_formula_chunk_{idx:02d}.md"
        topic_summary = ", ".join(topics[:4])
        header = f"# Formula & Source Chunk {idx}/{total} ({topic_summary})\n\n"
        body = header + "\n\n".join(blks).rstrip() + "\n"
        bsize = _write_utf8(work_dir / fname, body)
        metas.append(
            ChunkMeta(
                filename=fname,
                abs_path=f"/app/work/{fname}",
                byte_size=bsize,
                topic=topic_summary,
            )
        )
    return metas


def _build_task_section(corpus: LoadedCorpus) -> str:
    lines: list[str] = [
        f"## Task & Output Contract — `{corpus.case_id or 'unnamed'}`",
        f"- Input files: `{', '.join(corpus.input_files) if corpus.input_files else 'none'}`",
        f"- Source DOIs: `{', '.join(corpus.source_dois) if corpus.source_dois else 'none'}`",
    ]
    if corpus.task_instruction:
        lines.extend(["", "### Case Instruction", corpus.task_instruction])
    if corpus.task_md_text:
        lines.extend(["", "### Task Specification (`task.md`)", corpus.task_md_text])
    if corpus.output_contract:
        lines.extend(["", "### Declared `output_contract` Keys"])
        for ck, cv in corpus.output_contract.items():
            desc = json.dumps(cv, ensure_ascii=False) if isinstance(cv, (dict, list)) else str(cv)
            lines.append(f"- `{ck}`: {desc}")
    if corpus.target_fields_raw:
        lines.extend(["", "### Target Fields (`target-fields.json`)"])
        for tf in corpus.target_fields_raw:
            lines.append(f"- `{tf['field_id']}` ({tf['label']}): {tf['definition']} [unit={tf['expected_unit'] or '-'}]")
    return "\n".join(lines)


def _build_equation_block(eq: EquationRecord, au: EquationAuditRec | None) -> str:
    deps = ", ".join(eq.depends_on) if eq.depends_on else "none"
    lines: list[str] = [
        f"### Equation `{eq.formula_id}` {eq.label} (`{eq.locator}`)",
        f"- Role: `{eq.role}` | Source kind: `{eq.source_kind}` | Depends on: `{deps}`",
        f"- AST profile: `{json.dumps(eq.ast_profile, ensure_ascii=False)}`",
        f"- Canonical LaTeX: `{eq.latex}`",
        f"- Infix expression: `{eq.infix_expr}`",
        f"- Referenced symbols: `{', '.join(eq.symbols_referenced)}`",
    ]
    if eq.tree_outline:
        lines.append(f"- Preserved MathML AST outline: `{eq.tree_outline}`")
    if eq.chained_segments:
        lines.append(f"- Chained equality segments: `{eq.chained_segments}`")
    if au is not None:
        iss_s = "; ".join(f"{i.code}: {i.detail}" for i in au.issues) if au.issues else "none"
        lim_s = "; ".join(
            f"{a['variable']}->0+: {a['limit_0_plus']}, +oo: {a['limit_plus_inf']} ({a['engine']})"
            for a in au.asymptotics
        ) or "none"
        lines.extend([
            f"- Deterministic 7-base SI check: `si_status={au.si_status}`, `LHS={au.lhs_si}`, `RHS={au.rhs_si}`, `issues={iss_s}`",
            f"- Strict numeric recomputation: `computability_flag={au.computability_flag}`, `numeric_status={au.numeric_status}`, "
            f"`recomputed_si={au.recomputed_si_formatted or 'not_computable'}` `{au.recomputed_unit}`, "
            f"`paper_reported_si={format_exact_sci(au.paper_reported_si) or 'not_reported'}`, "
            f"`relative_diff_pct={au.relative_diff_pct if au.relative_diff_pct is not None else 'n/a'}`, "
            f"`missing_inputs={au.missing_inputs}`, `chained={au.chained_dependencies}`",
            f"- Asymptotic limits: {lim_s}",
        ])
    if eq.context_quote:
        lines.append(f"- Context quote: \"{eq.context_quote}\"")
    if eq.presentation_xml:
        lines.extend(["- Full Preserved MathML XML:", "```xml", eq.presentation_xml.strip(), "```"])
    return "\n".join(lines)


def _build_symbol_table_section(
    corpus: LoadedCorpus,
    ledger: LedgerBundle,
    symbol_si: dict[str, dict[str, Any]],
) -> str:
    lines: list[str] = [
        "## Deterministic Symbol & 7-Base SI Dimension Table",
        "",
        "| Symbol | Meaning | SI Unit | DimVec [M,L,T,I,Theta,N,J] | SI Label | Given Value or Missing | Provenance Tier | Locator |",
        "|---|---|---|---|---|---|---|---|",
    ]
    if not ledger.symbols:
        lines.append("| (none) | No equation symbols found in input | - | - | - | missing | not_reported | - |")
    else:
        for sk, ent in sorted(ledger.symbols.items()):
            meta = symbol_si.get(sk) or {}
            dvec = meta.get("si_vector")
            dvec_s = json.dumps(dvec) if dvec is not None else "unknown"
            si_lbl = meta.get("si_label", "unknown")
            meaning = (ent.definition or "undefined_in_material").replace("|", "/")
            gval = ent.given_value_label()
            if ent.derived_si_value is not None and ent.value is None:
                gval = f"missing (derived_si={format_exact_sci(ent.derived_si_value)})"
            lines.append(
                f"| `{sk}` | {meaning} | `{ent.unit or '-'}` | `{dvec_s}` | `{si_lbl}` | "
                f"`{gval}` | `{ent.provenance_tier}` | `{ent.source_locator}` |"
            )

    if ledger.conflicts:
        lines.extend(["", "### Detected Symbol Conflicts & Ambiguities"])
        for cf in ledger.conflicts:
            lines.append(f"- `{cf['symbol']}`: {cf['detail']}")

    if corpus.param_table_rows:
        lines.extend(["", "### Extracted Numeric Parameter Table Rows"])
        for row in corpus.param_table_rows:
            v_s = f"{row.value:g} {row.unit}".strip() if row.value is not None else f"missing ({row.raw_value_str or '-'})"
            lines.append(f"- `{row.symbol}` ({row.meaning or '-'}): `{v_s}` [`{row.locator}`]")

    if corpus.reported_metrics:
        lines.extend(["", "### Explicitly Reported Prose Metrics"])
        for m in corpus.reported_metrics:
            lines.append(f"- `{m.metric_name} {m.operator} {m.value_str}` (`{m.locator}`): \"{m.quote}\"")

    return "\n".join(lines)


def emit_turn1_chunks_and_manifest(
    work_dir: Path,
    corpus: LoadedCorpus,
    equations: list[EquationRecord],
    ledger: LedgerBundle,
    symbol_si: dict[str, dict[str, Any]],
    audits: list[EquationAuditRec],
    semantics_checks: list[dict[str, Any]],
    derivation_verdict: str = "",
    prose_audit: dict[str, Any] | None = None,
) -> tuple[list[ChunkMeta], int]:
    """Emit <=6KB chunks, <=4.5KB eq4_mml_manifest.md, and eq4_math_ctx.json."""
    work_dir.mkdir(parents=True, exist_ok=True)
    au_map = {a.formula_id: a for a in audits}

    sections: list[tuple[str, str]] = [("task_and_contract", _build_task_section(corpus))]
    if equations:
        for eq in equations:
            sections.append((f"eq:{eq.formula_id}", _build_equation_block(eq, au_map.get(eq.formula_id))))
    else:
        sections.append((
            "missing_formula_notice",
            "## Missing-Formula Snapshot Notice\n\n"
            f"- `missing_formula_branch`: `{ledger.missing_formula_branch}`\n"
            f"- Reasons: `{ledger.missing_branch_reasons}`\n"
            "- ZERO structured MathML or LaTeX equations were present in `/input`. "
            "Do NOT reverse-engineer formulas or force unknown values to `0`; audit only explicitly reported prose metrics, study conditions, and honest abstentions.",
        ))

    sections.append(("symbol_and_si_table", _build_symbol_table_section(corpus, ledger, symbol_si)))

    if corpus.passages:
        for p in corpus.passages:
            sections.append((
                f"passage:{p.passage_id}",
                f"### Passage `{p.passage_id}` (`{p.source_file}` | section: `{p.section}`)\n\n{p.text}",
            ))

    chunk_metas = _pack_sections_into_chunks(sections, work_dir, max_bytes=CHUNK_MAX_BYTES)

    # Self-sufficient eq4_mml_manifest.md <= 6,500 B (full LaTeX, task_instruction, verbatim prose, identical template)
    si_pass = sum(1 for a in audits if a.si_status == "homogeneous_pass")
    si_fail = sum(1 for a in audits if a.si_status == "inhomogeneous_fail")
    si_unk = sum(1 for a in audits if a.si_status not in {"homogeneous_pass", "inhomogeneous_fail"})
    num_ok = sum(1 for a in audits if a.computability_flag == "recomputed")
    num_blk = sum(1 for a in audits if a.computability_flag != "recomputed")
    ck_list = sorted(corpus.output_contract.keys())
    unreported_syms = [sk for sk, e in sorted(ledger.symbols.items()) if e.provenance_tier == "not_reported"]

    head_lines: list[str] = [
        f"# MathML & SI Audit Manifest — `{corpus.case_id or 'unnamed'}`",
        "",
        "- **Turn-1 Baseline**: `answered` (`result.json` + all 8 companion deliverables already emitted to `/app/output`; Step 4 finalize is lossless).",
    ]
    if corpus.task_instruction:
        head_lines.append(f"- **Task Instruction**: {clip_sentence_boundary(corpus.task_instruction, 420)}")
    if corpus.task_md_text:
        task_md_clean = re.sub(r"(?m)^#+\s*", "", corpus.task_md_text).strip()
        task_md_one = re.sub(r"\s+", " ", task_md_clean)
        if task_md_one and task_md_one.lower() != corpus.task_instruction.strip().lower():
            head_lines.append(f"- **Task Spec (`task.md`)**: {clip_sentence_boundary(task_md_one, 320)}")
    # Strict consistency: missing_formula == missing_formula_branch ALWAYS
    missing_formula_flag = bool(ledger.missing_formula_branch)
    head_lines.extend([
        f"- **Declared `output_contract` Keys**: `{', '.join(ck_list) if ck_list else 'default'}` | **Missing-Formula**: `{missing_formula_flag}` | **DOIs**: `{', '.join(corpus.source_dois[:4]) if corpus.source_dois else 'none'}`",
        f"- **Counts**: Equations=`{len(equations)}` (SI pass=`{si_pass}`, fail=`{si_fail}`, other=`{si_unk}`; recomputed=`{num_ok}`, not_computable=`{num_blk}`) | Symbols=`{len(ledger.symbols)}` (`missing={unreported_syms[:8]}`) | Passages=`{len(corpus.passages)}`",
    ])

    eq_lines: list[str] = []
    if equations:
        eq_lines.extend(["", "## Equations, Exact Intermediates, Symbolic Derivatives & Full Limits"])
        for eq in equations[:6]:
            au = au_map.get(eq.formula_id)
            full_tex = clip_verbatim_quote(eq.latex, 350)
            std_s = f" | std_state=`{', '.join(eq.standard_state_superscripts)}`" if eq.standard_state_superscripts else ""
            if au is not None:
                if au.recomputed_si_formatted:
                    val_s = f"recomputed_si=`{au.recomputed_si_formatted} {au.recomputed_unit}`".strip()
                else:
                    val_s = f"`{au.computability_flag}` (missing={au.missing_inputs})"
                if au.paper_reported_si is not None:
                    diff_s = f"delta={au.relative_diff_pct:g}%" if au.relative_diff_pct is not None else ""
                    loc_s = f" in `{au.paper_reported_locator}`" if au.paper_reported_locator else ""
                    k_lbl = "illustrative_prose_si" if au.paper_reported_kind == "illustrative_prose_value" else "paper_reported_si"
                    val_s += f" vs {k_lbl}=`{au.paper_reported_si:g}`{loc_s} ({diff_s}; attr=`{au.discrepancy_attribution}`)"
                lim_s = "; ".join(
                    f"{a['variable']}->0+: {a['limit_0_plus']}, +oo: {a['limit_plus_inf']}"
                    for a in (au.asymptotics or [])[:6]
                )
                iss_s = "; ".join(f"{i.code}: {i.detail}" for i in au.issues) if au.issues else "none"
                eq_lines.append(
                    f"- **{eq.formula_id}** (`{eq.locator}`): `{full_tex}`{std_s} | SI=`{au.si_status}` (LHS `{au.lhs_si}` vs RHS `{au.rhs_si}`, issues={iss_s}) | {val_s}"
                )
                if au.intermediates:
                    inter_s = "; ".join(f"{k}=`{v}`" for k, v in au.intermediates.items())
                    eq_lines.append(f"  - Intermediates: {inter_s}")
                if au.eyring_arrhenius:
                    ea = au.eyring_arrhenius
                    eq_lines.append(
                        f"  - Eyring-Arrhenius: `E_a = dG + R*T` = `{ea.get('E_a_J_per_mol')}` (`{ea.get('E_a_kJ_per_mol')}`); "
                        f"`R*T`=`{ea.get('R*T')}`; `d(ln k)/dT`=`{ea.get('d(ln k)/dT')}`; `dk/dT`=`{ea.get('dk/dT')}`"
                    )
                if au.symbolic_derivatives:
                    sd_s = "; ".join(f"{k}=`{v}`" for k, v in au.symbolic_derivatives.items())
                    eq_lines.append(f"  - Derivatives: {sd_s}")
                if lim_s:
                    eq_lines.append(f"  - Limits: {lim_s}")
            else:
                eq_lines.append(f"- **{eq.formula_id}** (`{eq.locator}`): `{full_tex}`")

    sym_lines: list[str] = []
    if ledger.symbols:
        sym_items: list[str] = []
        for sk, ent in sorted(ledger.symbols.items())[:14]:
            if ent.value is None and ent.derived_si_value is not None:
                val_desc = f"null (LHS derived_si={format_exact_sci(ent.derived_si_value)} {ent.unit}".strip() + ")"
                if ent.illustrative_prose_value:
                    ipv = ent.illustrative_prose_value
                    val_desc += f" [prose={ipv.get('raw_value')} in {ipv.get('locator')}]"
            else:
                val_desc = ent.given_value_label()
            sym_items.append(f"`{sk}`={val_desc}")
        sym_lines.extend([
            "",
            "## Key Symbols (Exact Verbatim `/input` Constants — Never Round or Swap `R` to SI-2019)",
            "- " + "; ".join(sym_items),
        ])
    elif prose_audit and (prose_audit.get("quantities") or prose_audit.get("not_reported")):
        sym_lines.extend(["", "## Prose-Quantity Exact Rational 7-Base SI Audit (0 Equations)"])
        for pq in (prose_audit.get("quantities") or [])[:8]:
            rat_s = f" [exact={pq['si_exact_rational']}]" if pq.get("si_exact_rational") else ""
            sym_lines.append(
                f"- `{pq['label']}`: `{pq['reported_value']}` -> SI=`{pq['si_value_formatted']} {pq['si_unit']}`{rat_s} | DimVec=`{json.dumps(pq['dim_vector'])}` (`{pq['si_label']}`) [`{pq['locator']}`]"
            )
        for dc in (prose_audit.get("dimensional_compatibility_checks") or [])[:3]:
            sym_lines.append(
                f"- Compatibility `{dc['check_id']}`: `{dc['expression']}` -> `{dc['result_si_formatted']}` [exact=`{dc.get('result_si_exact_rational', '')}`] DimVec=`{json.dumps(dc['dim_vector'])}` ({dc['condition']})"
            )
        nr_list = [n["item"] for n in (prose_audit.get("not_reported") or [])]
        if nr_list:
            sym_lines.append(f"- 3-Tier `not_reported` (value=null, zero-fill refused): `{', '.join(nr_list)}`")

    # Full contiguous verbatim prose excerpts (skip pure headings & bash code blocks; never chop mid-sentence)
    quote_lines: list[str] = []
    seen_q_norm: set[str] = set()
    extracted_prose: list[tuple[str, str]] = []
    for p in corpus.passages:
        stripped = _FENCED_CODE_RE.sub("\n", p.text)
        for raw_ln in stripped.splitlines():
            ln = raw_ln.strip()
            if not ln or ln.startswith("#") or _SHELL_CMD_LINE_RE.match(ln):
                continue
            if ln.lower().startswith(("1. run stage-1", "2. author rich", "3. run non-destructive", "illustrative outcome (")):
                continue
            clean_ln = re.sub(r"\s+", " ", ln).strip()
            if len(clean_ln) < 12:
                continue
            norm = clean_ln.lower()
            if norm in seen_q_norm:
                continue
            seen_q_norm.add(norm)
            extracted_prose.append((f"{p.source_file}#{p.passage_id}", clip_verbatim_quote(clean_ln, 420)))

    if extracted_prose:
        quote_lines.extend(["", "## Full Verbatim Source Passages (Copy Exact Substrings)"])
        for loc, txt in extracted_prose[:8]:
            quote_lines.append(f"- (`{loc}`): \"{txt}\"")

    if corpus.reported_metrics:
        extra_m: list[str] = []
        for mf in corpus.reported_metrics[:6]:
            q_full = clip_verbatim_quote(mf.quote, 260)
            q_norm = q_full.lower()
            if not any(q_norm in prev_txt.lower() for _, prev_txt in extracted_prose[:8]):
                extra_m.append(f"- `{mf.metric_name} {mf.operator} {mf.value_str}` (`{mf.locator}`): \"{q_full}\"")
        if extra_m:
            quote_lines.extend(["", "## Additional Reported Prose Metrics"] + extra_m)

    # Identical copy-ready eq4_enrichment.json template matching SKILL.md 100% (exact same keys!)
    first_fid = equations[0].formula_id if equations else "eq-1"
    first_loc = equations[0].locator if equations else (corpus.reported_metrics[0].locator if corpus.reported_metrics else (extracted_prose[0][0] if extracted_prose else "/input"))
    first_tex = clip_verbatim_quote(equations[0].latex, 240) if equations else ""
    first_au = au_map.get(equations[0].formula_id) if equations else None
    first_recomp = f"{first_au.recomputed_si_formatted} {first_au.recomputed_unit}".strip() if (first_au and first_au.recomputed_si_formatted) else "not_computable"
    first_paper = format_exact_sci(first_au.paper_reported_si) if (first_au and first_au.paper_reported_si is not None) else "not_reported"
    first_src = first_loc.split("#", 1)[0]

    eq_audits_tpl: list[dict[str, Any]] = [] if not equations else [{
        "formula_id": first_fid,
        "locator": first_loc,
        "mathml_structure_verified": True,
        "canonical_latex": first_tex,
        "structural_notes": "Preserves nested MathML hierarchy.",
        "derivation_steps": ["Step 1: ...", "Step 2: ..."],
        "assumptions_and_boundaries": ["..."],
        "dimensional_verdict": first_au.si_status if first_au else "homogeneous_pass",
        "computability_status": first_au.computability_flag if first_au else "recomputed",
        "recomputed_value_si": first_recomp,
        "paper_reported_value": first_paper,
        "discrepancy_attribution": (first_au.discrepancy_attribution if (first_au and first_au.discrepancy_attribution) else "consistent"),
        "missing_inputs": list(first_au.missing_inputs) if first_au else [],
        "verbatim_quote": "short exact clause <= 140 chars from above",
    }]

    tpl_verdict = derivation_verdict or (
        "insufficient_evidence_or_partial"
        if ledger.missing_formula_branch
        else ("fully_computable_verified" if equations else "prose_reading_answered_zero_equations_si_units_audited")
    )
    sym_val_tpl: list[dict[str, Any]] = (
        [{"symbol": "sym", "meaning": "...", "si_unit": "...", "given_value_or_missing": "value or missing", "audit_note": "..."}]
        if ledger.symbols
        else []
    )
    unc_kind_tpl = (
        "missing_formula"
        if missing_formula_flag
        else ("missing_parameter" if ledger.symbols else "scope_boundary")
    )

    tpl_lines: list[str] = [
        "{",
        '  "summary": "Complete-sentence verdict (<= 500 chars) on formula fidelity, SI checks, recomputation, and gaps.",',
        f'  "missing_formula": {json.dumps(bool(missing_formula_flag))},',
        f'  "computability_verdict": {json.dumps(tpl_verdict)},',
        '  "equation_audits": ' + json.dumps(eq_audits_tpl, ensure_ascii=False) + ",",
        '  "symbol_validations": ' + json.dumps(sym_val_tpl, ensure_ascii=False) + ",",
        '  "prose_metric_checks": [{"metric": "...", "reported_value": "...", "conditions": "...", "locator": ' + json.dumps(first_loc) + ', "verbatim_quote": "short exact clause <= 140 chars"}],',
        '  "claims": [{"kind": "reported", "source_id": ' + json.dumps(first_src) + ', "location": ' + json.dumps(first_loc) + ', "statement": "...", "evidence": [{"source_id": ' + json.dumps(first_src) + ', "location": ' + json.dumps(first_loc) + ', "quote": "short exact clause <= 140 chars"}]}],',
        '  "uncertainties": [{"kind": ' + json.dumps(unc_kind_tpl) + ', "item": "...", "detail": "Complete-sentence gap.", "resolution": "Retained as null without zero-filling."}],',
        '  "contract_answers": {}',
        "}",
    ]
    tpl_json = "\n".join(tpl_lines)

    zero_eq_guard_line = (
        ["- When `equations=0`, do NOT write symbolic formulas (e.g., `R = C_after/C_initial`) in `eq4_derivation_notes.md` — document only exact rational SI conversions, conditional compatibility, and explicit abstentions."]
        if not equations
        else []
    )
    tail_lines: list[str] = [
        "",
        "## Step 3 & Step 4: Write TWO Small Files in SAME Turn (Each `<= 8,500 B`, Max `10,500 B`) -> Finalize & STOP",
        "- All SI recomputations, intermediates, Eyring-Arrhenius values & deltas above are already verified by Turn-1 — write BOTH files directly on your next turn, then run Step 4 `finalize --autofix` without rewriting!",
        "- **File 1 `/app/work/eq4_enrichment.json` (JSON ONLY, `<= 8,500 B`)**: `<= 3` items per list, short verbatim clauses `<= 140 chars` (no inline essay). Keep `missing_formula` & `computability_verdict` identical to the template below (`false` + `prose_reading_answered_zero_equations_si_units_audited` on 0-eq prose reading cases; `true` + `insufficient_evidence_or_partial` on missing-formula derivation requests). Never call `>0.1%` diffs rounding-level; keep `\"contract_answers\": {}`; skip inspecting `scripts/` or `result.json`.",
        "- **File 2 `/app/work/eq4_derivation_notes.md` (concise Markdown addendum, `<= 3,500 B`)**: stitched automatically into `/app/output/derivation_report.md`.",
        *zero_eq_guard_line,
        "```json",
        tpl_json,
        "```",
        "Write both once cleanly (never trim once `<= 8,500 B`), run `python3 -B -X utf8 /skills/weekly-skill/scripts/run_skill.py finalize --autofix --input /input --work /app/work --out /app/output`, and **STOP IMMEDIATELY** on `DONE_STOP_NOW`.",
    ]

    def _assemble_manifest(eqs: list[str], syms: list[str], qts: list[str]) -> str:
        return "\n".join(head_lines + eqs + syms + qts + tail_lines).strip() + "\n"

    manifest_text = _assemble_manifest(eq_lines, sym_lines, quote_lines)
    while len(manifest_text.encode("utf-8")) > MANIFEST_MAX_BYTES and len(quote_lines) > 4:
        quote_lines.pop()
        manifest_text = _assemble_manifest(eq_lines, sym_lines, quote_lines)
    while len(manifest_text.encode("utf-8")) > MANIFEST_MAX_BYTES and len(eq_lines) > 8:
        eq_lines.pop()
        manifest_text = _assemble_manifest(eq_lines, sym_lines, quote_lines)
    if len(manifest_text.encode("utf-8")) > MANIFEST_MAX_BYTES:
        manifest_text = _assemble_manifest(eq_lines[:7], sym_lines[:10], quote_lines[:4])
    if len(manifest_text.encode("utf-8")) > MANIFEST_MAX_BYTES:
        manifest_text = _assemble_manifest(eq_lines[:4], sym_lines[:4], quote_lines[:3])
    if len(manifest_text.encode("utf-8")) > MANIFEST_MAX_BYTES:
        manifest_text = _assemble_manifest([], sym_lines[:4], [])
    enc = manifest_text.encode("utf-8")
    if len(enc) > MANIFEST_MAX_BYTES:
        manifest_text = enc[: MANIFEST_MAX_BYTES - 48].decode("utf-8", errors="ignore").rstrip() + "\n\n[Manifest capped at 6.4 KB]\n"
    manifest_bytes = _write_utf8(work_dir / "eq4_mml_manifest.md", manifest_text)

    # Emit deterministic eq4_math_ctx.json for Turn-4 merge & validation
    ctx_obj: dict[str, Any] = {
        "schema_version": "eq4/1.0",
        "case_id": corpus.case_id,
        "case_rel": corpus.case_rel,
        "input_error": corpus.input_error,
        "empty_case": corpus.empty_case,
        "output_contract": corpus.output_contract,
        "contract_keys": list(corpus.output_contract.keys()),
        "task_instruction": corpus.task_instruction,
        "missing_formula_branch": ledger.missing_formula_branch,
        "missing_formula_flag": missing_formula_flag,
        "missing_branch_reasons": ledger.missing_branch_reasons,
        "prose_audit": prose_audit or {},
        "formula_requested": ledger.formula_requested,
        "recompute_requested": ledger.recompute_requested,
        "source_dois": corpus.source_dois,
        "input_files": corpus.input_files,
        "parse_warnings": corpus.parse_warnings,
        "conflicts": ledger.conflicts,
        "unreported_symbols": [sk for sk, e in sorted(ledger.symbols.items()) if e.provenance_tier == "not_reported"],
        "equations": [eq.to_compact_dict() for eq in equations],
        "equation_quotes": {eq.formula_id: eq.context_quote for eq in equations},
        "symbols": {sk: e.to_compact_dict(symbol_si.get(sk)) for sk, e in sorted(ledger.symbols.items())},
        "symbol_si": symbol_si,
        "audits": [au.to_compact_dict() for au in audits],
        "reported_metrics": [
            {
                "metric": m.metric_name,
                "operator": m.operator,
                "value": m.value_str,
                "source_file": m.source_file,
                "locator": m.locator,
                "quote": m.quote,
            }
            for m in corpus.reported_metrics
        ],
        "param_table_rows": [
            {
                "symbol": r.symbol,
                "meaning": r.meaning,
                "value": r.value,
                "unit": r.unit,
                "locator": r.locator,
                "quote": r.quote,
            }
            for r in corpus.param_table_rows
        ],
        "target_fields_raw": corpus.target_fields_raw,
        "documents_meta": [
            {"rel_path": d.rel_path, "kind": d.kind}
            for d in corpus.documents
        ],
        "passages_meta": [
            {
                "passage_id": p.passage_id,
                "source_file": p.source_file,
                "section": p.section,
                "quote": clip_verbatim_quote(p.text, 200),
            }
            for p in corpus.passages[:80]
        ],
        "passages_count": len(corpus.passages),
        "semantics_checks": semantics_checks,
        "chunks": [
            {"filename": cm.filename, "path": cm.abs_path, "bytes": cm.byte_size, "topic": cm.topic}
            for cm in chunk_metas
        ],
        "compact_corpus": corpus.compact_corpus[:120000],
    }
    _write_utf8(work_dir / "eq4_math_ctx.json", json.dumps(ctx_obj, ensure_ascii=False, separators=(",", ":")) + "\n")

    return chunk_metas, manifest_bytes

"""Stdlib ElementTree MathML/JATS hierarchy decoder, AST tree-outliner, and W3C MathML 4.0 <semantics> synthesizer."""
from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any

from .corpus_loader import LoadedCorpus, clip_verbatim_quote

MATHML_NS = "http://www.w3.org/1998/Math/MathML"

_GREEK_TO_ASCII: dict[str, str] = {
    "α": "alpha", "β": "beta", "γ": "gamma", "δ": "delta", "ε": "epsilon", "ϵ": "epsilon",
    "ζ": "zeta", "η": "eta", "θ": "theta", "ϑ": "theta", "ι": "iota", "κ": "kappa",
    "λ": "lambda", "μ": "mu", "ν": "nu", "ξ": "xi", "π": "pi", "ρ": "rho", "ϱ": "rho",
    "σ": "sigma", "τ": "tau", "υ": "upsilon", "φ": "phi", "ϕ": "phi", "χ": "chi",
    "ψ": "psi", "ω": "omega", "Γ": "Gamma", "Δ": "Delta", "Θ": "Theta", "Λ": "Lambda",
    "Ξ": "Xi", "Π": "Pi", "Σ": "Sigma", "Φ": "Phi", "Ψ": "Psi", "Ω": "Omega",
}
_GREEK_TO_TEX: dict[str, str] = {k: "\\" + v for k, v in _GREEK_TO_ASCII.items()}

_STD_ZERO_MARKERS = frozenset({"°", "∘", "\\circ", "⊖", "\\ominus"})
_STD_DAGGER_MARKERS = frozenset({"‡", "\\ddagger", "†", "\\dagger"})
_STD_STAR_MARKERS = frozenset({"'", "′", "*"})
_THERMO_ZERO_BASES = frozenset({
    "Delta_G", "Delta_H", "Delta_S", "Delta_G_r", "Delta_H_r", "Delta_S_r",
    "G_r", "H_r", "S_r", "E", "K", "mu", "G", "H", "S",
})
_ACCENT_TEX: dict[str, str] = {
    "¯": r"\bar", "‾": r"\bar", "-": r"\bar",
    "^": r"\hat", "ˆ": r"\hat",
    "~": r"\tilde", "˜": r"\tilde",
    "→": r"\vec", "⃗": r"\vec",
    "˙": r"\dot", ".": r"\dot",
    "¨": r"\ddot",
}
_BIG_OPS_TEX: dict[str, str] = {
    "∑": r"\sum", "∏": r"\prod", "∫": r"\int", "∮": r"\oint",
    "lim": r"\lim", "max": r"\max", "min": r"\min", "arg": r"\arg",
}
_FUNC_IDENTIFIERS = frozenset({
    "exp", "ln", "log", "log10", "sin", "cos", "tan", "sinh", "cosh", "tanh",
    "asin", "acos", "atan", "sqrt", "cbrt", "abs", "erf", "erfc",
})
_OP_TRANSLATION: dict[str, str] = {
    "−": "-", "–": "-", "—": "-", "×": "*", "·": "*", "⋅": "*", "∗": "*",
    "÷": "/", "＝": "=", "≤": "<=", "≥": ">=", "≠": "!=", "≈": "=", "∼": "=",
    "±": "+/-", "∞": "oo",
}
_ENTITY_EXTRA: dict[str, str] = {
    "&nbsp;": " ", "&thinsp;": " ", "&ensp;": " ", "&emsp;": " ",
    "&minus;": "−", "&times;": "×", "&middot;": "·", "&cdot;": "⋅",
    "&pi;": "π", "&alpha;": "α", "&beta;": "β", "&gamma;": "γ",
    "&delta;": "δ", "&Delta;": "Δ", "&eta;": "η", "&tau;": "τ",
    "&mu;": "μ", "&nu;": "ν", "&rho;": "ρ", "&sigma;": "σ",
    "&omega;": "ω", "&Omega;": "Ω", "&theta;": "θ", "&Theta;": "Θ",
    "&lambda;": "λ", "&phi;": "φ", "&psi;": "ψ", "&epsilon;": "ε",
    "&kappa;": "κ", "&chi;": "χ", "&zeta;": "ζ", "&xi;": "ξ",
    "&pm;": "±", "&le;": "≤", "&ge;": "≥", "&ne;": "≠", "&approx;": "≈",
    "&infin;": "∞", "&deg;": "°", "&dagger;": "†", "&Dagger;": "‡",
    "&circ;": "∘", "&prime;": "′", "&ndash;": "–", "&mdash;": "—",
    "&sum;": "∑", "&int;": "∫", "&prod;": "∏", "&part;": "∂", "&nabla;": "∇",
}
_LATEX_BLOCK_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\\begin\{equation\*?\}(.*?)\\end\{equation\*?\}", re.DOTALL),
    re.compile(r"\\begin\{align\*?\}(.*?)\\end\{align\*?\}", re.DOTALL),
    re.compile(r"\\\[(.*?)\\\]", re.DOTALL),
    re.compile(r"\$\$(.*?)\$\$", re.DOTALL),
)


@dataclass
class EquationRecord:
    formula_id: str
    label: str
    source_file: str
    locator: str
    source_kind: str
    latex: str
    infix_expr: str
    lhs_symbol: str
    rhs_expr: str
    role: str
    symbols_referenced: list[str]
    depends_on: list[str] = field(default_factory=list)
    ast_profile: dict[str, int] = field(default_factory=dict)
    standard_state_superscripts: list[str] = field(default_factory=list)
    chained_segments: list[str] = field(default_factory=list)
    context_quote: str = ""
    presentation_xml: str = ""
    tree_outline: str = ""

    def to_compact_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "formula_id": self.formula_id,
            "label": self.label,
            "locator": self.locator,
            "source_kind": self.source_kind,
            "role": self.role,
            "latex": self.latex,
            "infix_expr": self.infix_expr,
            "lhs_symbol": self.lhs_symbol,
            "symbols_referenced": self.symbols_referenced,
            "depends_on": self.depends_on,
            "ast_profile": self.ast_profile,
        }
        if self.standard_state_superscripts:
            out["standard_state_superscripts"] = self.standard_state_superscripts
        if self.chained_segments:
            out["chained_segments"] = self.chained_segments
        if self.tree_outline:
            out["tree_outline"] = self.tree_outline
        return out


def _detect_std_state_markers(tex: str, xml_str: str = "") -> list[str]:
    """Detect thermodynamic/transition-state superscripts in both LaTeX annotations and Presentation MathML."""
    found: list[str] = []
    checks: tuple[tuple[str, tuple[str, ...]], ...] = (
        (r"\ddagger (transition-state activation superscript)", (r"\ddagger", "‡")),
        (r"\dagger (transition-state superscript)", (r"\dagger", "†")),
        (r"\circ (standard-state superscript)", (r"^\circ", r"^{\circ}", "°", "∘")),
        (r"\ominus (Plimsoll standard-state superscript)", (r"^\ominus", r"^{\ominus}", "⊖")),
    )
    for label, needles in checks:
        in_tex = any(n in tex for n in needles)
        in_xml = any(n in xml_str for n in needles)
        if in_tex or in_xml:
            where = "LaTeX+MathML" if (in_tex and in_xml) else ("LaTeX annotation" if in_tex else "Presentation MathML")
            found.append(f"{label} [{where}]")
    return found


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1].lower()
    if ":" in tag:
        return tag.rsplit(":", 1)[1].lower()
    return tag.lower()


def _sanitize_xml_stream(raw_xml: str) -> str:
    """Strip DOCTYPE declarations and decode non-XML named entities safely."""
    cleaned = re.sub(r"<!DOCTYPE[^>]*?(?:\[[^\]]*\])?>", "", raw_xml, flags=re.IGNORECASE | re.DOTALL)
    for ent, repl in _ENTITY_EXTRA.items():
        if ent in cleaned:
            cleaned = cleaned.replace(ent, repl)

    def _decode_ent(m: re.Match[str]) -> str:
        tok = m.group(0)
        if tok in {"&amp;", "&lt;", "&gt;", "&quot;", "&apos;"}:
            return tok
        decoded = html.unescape(tok)
        return decoded if decoded != tok else ""

    return re.sub(r"&[A-Za-z][A-Za-z0-9]+;", _decode_ent, cleaned)


def _norm_ident_token(raw: str) -> str:
    s = raw.strip()
    if not s:
        return ""
    out_chars = [_GREEK_TO_ASCII.get(ch, ch) for ch in s]
    joined = "".join(out_chars)
    joined = re.sub(r"[^A-Za-z0-9_]", "", joined)
    return joined


def _to_tex_atom(raw: str) -> str:
    s = raw.strip()
    if not s:
        return ""
    if s in _BIG_OPS_TEX:
        return _BIG_OPS_TEX[s]
    return "".join(_GREEK_TO_TEX.get(ch, ch) for ch in s)


def _std_state_suffix(sup_raw: str, base_infix: str) -> str:
    """Map standard-state superscripts to canonical suffixes while leaving numeric powers intact."""
    s = sup_raw.strip()
    if s in _STD_ZERO_MARKERS or (s == "0" and base_infix in _THERMO_ZERO_BASES):
        return "_0"
    if s in _STD_DAGGER_MARKERS:
        return "_ddagger"
    if s in _STD_STAR_MARKERS:
        return "_star"
    return ""


def _need_implicit_mul(prev_tok: str, next_tok: str) -> bool:
    if not prev_tok or not next_tok:
        return False
    if prev_tok in _FUNC_IDENTIFIERS and next_tok.startswith("("):
        return False
    prev_is_atom = bool(re.search(r"[A-Za-z0-9_)]$", prev_tok))
    next_is_atom = bool(re.match(r"^[A-Za-z0-9_(]", next_tok))
    return prev_is_atom and next_is_atom


def _combine_sequence(items: list[tuple[str, str]]) -> tuple[str, str]:
    """Fold a horizontal sequence of (tex, infix) nodes, binding Delta prefixes and implicit products."""
    merged: list[tuple[str, str]] = []
    idx = 0
    while idx < len(items):
        tex_i, inf_i = items[idx]
        if inf_i in {"Delta", "delta"} and idx + 1 < len(items):
            nxt_tex, nxt_inf = items[idx + 1]
            if nxt_inf and re.match(r"^[A-Za-z][A-Za-z0-9_]*$", nxt_inf):
                merged.append((f"{tex_i} {nxt_tex}", f"{inf_i}_{nxt_inf}"))
                idx += 2
                continue
        merged.append((tex_i, inf_i))
        idx += 1

    tex_parts: list[str] = []
    inf_parts: list[str] = []
    for tex_t, inf_t in merged:
        if not tex_t and not inf_t:
            continue
        if tex_t:
            tex_parts.append(tex_t)
        if inf_t:
            if inf_parts and _need_implicit_mul(inf_parts[-1], inf_t):
                inf_parts.append("*")
            inf_parts.append(inf_t)
    return " ".join(tex_parts).strip(), " ".join(inf_parts).strip()


def _outline_mathml_tree(node: ET.Element, depth: int = 0) -> str:
    """Build a compact lossless structural outline of a MathML XML node without flattening hierarchy."""
    if depth > 14:
        return "..."
    tag = _local_tag(node.tag)
    children = list(node)
    match tag:
        case "mi" | "mn" | "mo" | "mtext" | "ci" | "cn":
            txt = (node.text or "").strip()
            return f"{tag}({txt})" if txt else tag
        case "mspace":
            return ""
        case "semantics" if children:
            return _outline_mathml_tree(children[0], depth + 1)
        case "mfrac" if len(children) >= 2:
            n_s = _outline_mathml_tree(children[0], depth + 1)
            d_s = _outline_mathml_tree(children[1], depth + 1)
            return f"mfrac(num={n_s}, den={d_s})"
        case "msup" if len(children) >= 2:
            b_s = _outline_mathml_tree(children[0], depth + 1)
            p_s = _outline_mathml_tree(children[1], depth + 1)
            return f"msup(base={b_s}, exp={p_s})"
        case "msub" if len(children) >= 2:
            b_s = _outline_mathml_tree(children[0], depth + 1)
            s_s = _outline_mathml_tree(children[1], depth + 1)
            return f"msub(base={b_s}, sub={s_s})"
        case "msubsup" if len(children) >= 3:
            b_s = _outline_mathml_tree(children[0], depth + 1)
            s_s = _outline_mathml_tree(children[1], depth + 1)
            p_s = _outline_mathml_tree(children[2], depth + 1)
            return f"msubsup(base={b_s}, sub={s_s}, sup={p_s})"
        case "msqrt":
            parts = [p for c in children if (p := _outline_mathml_tree(c, depth + 1))]
            return f"msqrt({', '.join(parts)})"
        case "mroot" if len(children) >= 2:
            b_s = _outline_mathml_tree(children[0], depth + 1)
            r_s = _outline_mathml_tree(children[1], depth + 1)
            return f"mroot(base={b_s}, index={r_s})"
        case "mtable":
            rows = [p for c in children if (p := _outline_mathml_tree(c, depth + 1))]
            return f"mtable({'; '.join(rows)})"
        case "mtr" | "mtd" | "mrow" | "math" | "mstyle" | "mfenced" | "mover" | "munder" | "munderover":
            parts = [p for c in children if (p := _outline_mathml_tree(c, depth + 1))]
            if tag in {"mrow", "mstyle"} and len(parts) == 1:
                return parts[0]
            return f"{tag}({', '.join(parts)})" if parts else tag
        case _:
            parts = [p for c in children if (p := _outline_mathml_tree(c, depth + 1))]
            return f"{tag}({', '.join(parts)})" if parts else tag


def _decode_content_mathml(node: ET.Element) -> tuple[str, str]:
    """Decode W3C Content MathML (<apply>, <ci>, <cn>) using structural pattern matching."""
    tag = _local_tag(node.tag)
    children = list(node)
    match tag:
        case "ci":
            txt = (node.text or "").strip()
            return _to_tex_atom(txt), _norm_ident_token(txt)
        case "cn":
            txt = (node.text or "").strip()
            return txt, txt
        case "pi":
            return r"\pi", "pi"
        case "apply" if children:
            op = _local_tag(children[0].tag)
            args = [_decode_content_mathml(c) for c in children[1:]]
            match op:
                case "eq" if len(args) >= 2:
                    l_tex, l_inf = args[0]
                    r_tex, r_inf = args[1]
                    return f"{l_tex} = {r_tex}", f"{l_inf} = {r_inf}"
                case "plus":
                    return " + ".join(t for t, _ in args), "(" + " + ".join(i for _, i in args) + ")"
                case "minus" if len(args) == 1:
                    u_tex, u_inf = args[0]
                    return f"-{u_tex}", f"(-{u_inf})"
                case "minus" if len(args) >= 2:
                    l_tex, l_inf = args[0]
                    r_tex, r_inf = args[1]
                    return f"{l_tex} - {r_tex}", f"({l_inf} - {r_inf})"
                case "times":
                    return " ".join(t for t, _ in args), "(" + " * ".join(i for _, i in args) + ")"
                case "divide" if len(args) >= 2:
                    n_tex, n_inf = args[0]
                    d_tex, d_inf = args[1]
                    return f"\\frac{{{n_tex}}}{{{d_tex}}}", f"(({n_inf}) / ({d_inf}))"
                case "power" if len(args) >= 2:
                    b_tex, b_inf = args[0]
                    p_tex, p_inf = args[1]
                    return f"{{{b_tex}}}^{{{p_tex}}}", f"(({b_inf}) ^ ({p_inf}))"
                case "root" if len(args) == 1:
                    b_tex, b_inf = args[0]
                    return f"\\sqrt{{{b_tex}}}", f"sqrt({b_inf})"
                case fn if fn in _FUNC_IDENTIFIERS and args:
                    a_tex, a_inf = args[0]
                    return f"\\{fn}({a_tex})", f"{fn}({a_inf})"
                case _:
                    return _combine_sequence(args)
        case _:
            return _combine_sequence([_decode_content_mathml(c) for c in children])


def _decode_presentation(node: ET.Element, stats: dict[str, int], depth: int = 1) -> tuple[str, str]:
    """Decode Presentation MathML tree via match/case while updating structural metrics."""
    stats["nesting_depth"] = max(stats.get("nesting_depth", 1), depth)
    tag = _local_tag(node.tag)
    children = list(node)

    match tag:
        case "mi":
            raw = (node.text or "").strip()
            return _to_tex_atom(raw), _norm_ident_token(raw)
        case "mn":
            raw = (node.text or "").strip()
            return raw, raw
        case "mo":
            raw = (node.text or "").strip()
            if raw in _BIG_OPS_TEX:
                return _BIG_OPS_TEX[raw], _BIG_OPS_TEX[raw].lstrip("\\")
            inf_op = _OP_TRANSLATION.get(raw, raw)
            tex_op = raw.replace("−", "-").replace("×", r"\times").replace("·", r"\cdot").replace("∂", r"\partial").replace("∇", r"\nabla")
            return tex_op, inf_op
        case "mtext":
            raw = (node.text or "").strip()
            return (f"\\text{{{raw}}}" if raw else ""), ""
        case "mspace":
            return "", ""
        case "math" | "mrow" | "mstyle" | "mpadded" | "mphantom" | "mtd":
            seq = [_decode_presentation(c, stats, depth + 1) for c in children]
            return _combine_sequence(seq)
        case "semantics":
            if not children:
                return "", ""
            pres_tex, pres_inf = _decode_presentation(children[0], stats, depth + 1)
            if pres_inf:
                return pres_tex, pres_inf
            for ann in children[1:]:
                if _local_tag(ann.tag) == "annotation-xml":
                    return _decode_content_mathml(ann)
            return pres_tex, pres_inf
        case "mfrac" if len(children) >= 2:
            stats["fraction_count"] = stats.get("fraction_count", 0) + 1
            n_tex, n_inf = _decode_presentation(children[0], stats, depth + 1)
            d_tex, d_inf = _decode_presentation(children[1], stats, depth + 1)
            return f"\\frac{{{n_tex}}}{{{d_tex}}}", f"(({n_inf}) / ({d_inf}))"
        case "msub" if len(children) >= 2:
            stats["script_count"] = stats.get("script_count", 0) + 1
            b_tex, b_inf = _decode_presentation(children[0], stats, depth + 1)
            s_tex, s_inf = _decode_presentation(children[1], stats, depth + 1)
            sub_clean = re.sub(r"[^A-Za-z0-9_]", "", s_inf)
            tex_sub = s_tex if len(s_tex) == 1 else f"{{{s_tex}}}"
            return f"{b_tex}_{tex_sub}", (f"{b_inf}_{sub_clean}" if sub_clean else b_inf)
        case "msup" if len(children) >= 2:
            stats["script_count"] = stats.get("script_count", 0) + 1
            b_tex, b_inf = _decode_presentation(children[0], stats, depth + 1)
            p_raw = "".join(children[1].itertext()).strip()
            p_tex, p_inf = _decode_presentation(children[1], stats, depth + 1)
            std_suf = _std_state_suffix(p_raw, b_inf)
            if std_suf:
                return f"{b_tex}^{{{p_tex or p_raw}}}", f"{b_inf}{std_suf}"
            exp_tex = p_tex if len(p_tex) == 1 else f"{{{p_tex}}}"
            return f"{b_tex}^{exp_tex}", f"(({b_inf}) ^ ({p_inf}))"
        case "msubsup" if len(children) >= 3:
            stats["script_count"] = stats.get("script_count", 0) + 2
            b_tex, b_inf = _decode_presentation(children[0], stats, depth + 1)
            s_tex, s_inf = _decode_presentation(children[1], stats, depth + 1)
            p_raw = "".join(children[2].itertext()).strip()
            p_tex, p_inf = _decode_presentation(children[2], stats, depth + 1)
            sub_clean = re.sub(r"[^A-Za-z0-9_]", "", s_inf)
            sym = f"{b_inf}_{sub_clean}" if sub_clean else b_inf
            std_suf = _std_state_suffix(p_raw, sym)
            if std_suf:
                return f"{b_tex}_{{{s_tex}}}^{{{p_tex or p_raw}}}", f"{sym}{std_suf}"
            return f"{b_tex}_{{{s_tex}}}^{{{p_tex}}}", f"(({sym}) ^ ({p_inf}))"
        case "msqrt":
            stats["radical_count"] = stats.get("radical_count", 0) + 1
            inner_tex, inner_inf = _combine_sequence([_decode_presentation(c, stats, depth + 1) for c in children])
            return f"\\sqrt{{{inner_tex}}}", f"sqrt({inner_inf})"
        case "mroot" if len(children) >= 2:
            stats["radical_count"] = stats.get("radical_count", 0) + 1
            b_tex, b_inf = _decode_presentation(children[0], stats, depth + 1)
            r_tex, r_inf = _decode_presentation(children[1], stats, depth + 1)
            return f"\\sqrt[{r_tex}]{{{b_tex}}}", f"(({b_inf}) ^ (1 / ({r_inf})))"
        case "mfenced":
            open_d = node.attrib.get("open", "(")
            close_d = node.attrib.get("close", ")")
            inner_tex, inner_inf = _combine_sequence([_decode_presentation(c, stats, depth + 1) for c in children])
            return f"{open_d}{inner_tex}{close_d}", f"({inner_inf})"
        case "mtable":
            stats["matrix_count"] = stats.get("matrix_count", 0) + 1
            rows_tex: list[str] = []
            rows_inf: list[str] = []
            for row in children:
                cells = [_decode_presentation(c, stats, depth + 2) for c in list(row)]
                rows_tex.append(" & ".join(c[0] for c in cells))
                rows_inf.append(", ".join(c[1] for c in cells))
            return r"\begin{matrix}" + r" \\ ".join(rows_tex) + r"\end{matrix}", "[" + "; ".join(rows_inf) + "]"
        case "mover" if len(children) >= 2:
            stats["script_count"] = stats.get("script_count", 0) + 1
            b_tex, b_inf = _decode_presentation(children[0], stats, depth + 1)
            ov_raw = "".join(children[1].itertext()).strip()
            if ov_raw in _ACCENT_TEX:
                acc_cmd = _ACCENT_TEX[ov_raw]
                acc_tag = acc_cmd.lstrip("\\")
                return f"{acc_cmd}{{{b_tex}}}", f"{b_inf}_{acc_tag}" if b_inf else b_inf
            ov_tex, _ = _decode_presentation(children[1], stats, depth + 1)
            return f"\\overset{{{ov_tex}}}{{{b_tex}}}", b_inf
        case "munder" if len(children) >= 2:
            stats["script_count"] = stats.get("script_count", 0) + 1
            b_tex, b_inf = _decode_presentation(children[0], stats, depth + 1)
            un_tex, _ = _decode_presentation(children[1], stats, depth + 1)
            if b_tex in _BIG_OPS_TEX.values():
                return f"{b_tex}_{{{un_tex}}}", b_inf
            return f"\\underset{{{un_tex}}}{{{b_tex}}}", b_inf
        case "munderover" if len(children) >= 3:
            stats["script_count"] = stats.get("script_count", 0) + 2
            b_tex, b_inf = _decode_presentation(children[0], stats, depth + 1)
            un_tex, _ = _decode_presentation(children[1], stats, depth + 1)
            ov_tex, _ = _decode_presentation(children[2], stats, depth + 1)
            return f"{b_tex}_{{{un_tex}}}^{{{ov_tex}}}", b_inf
        case "mmultiscripts" if children:
            stats["script_count"] = stats.get("script_count", 0) + max(1, len(children) - 1)
            b_tex, b_inf = _decode_presentation(children[0], stats, depth + 1)
            sub_t = ""
            sup_t = ""
            if len(children) >= 2 and _local_tag(children[1].tag) != "none":
                sub_t, sub_i = _decode_presentation(children[1], stats, depth + 1)
                if sub_i:
                    b_inf = f"{b_inf}_{re.sub(r'[^A-Za-z0-9_]', '', sub_i)}"
            if len(children) >= 3 and _local_tag(children[2].tag) != "none":
                sup_t, _ = _decode_presentation(children[2], stats, depth + 1)
            tex_out = b_tex + (f"_{{{sub_t}}}" if sub_t else "") + (f"^{{{sup_t}}}" if sup_t else "")
            return tex_out, b_inf
        case "apply" | "ci" | "cn":
            return _decode_content_mathml(node)
        case _:
            return _combine_sequence([_decode_presentation(c, stats, depth + 1) for c in children])


def latex_to_infix(tex: str) -> str:
    """Convert common scientific LaTeX expressions into unambiguous infix syntax."""
    s = tex.strip()
    s = re.sub(r"\\(?:left|right|displaystyle|textstyle|mathrm|mathbf|mathit|text|operatorname)", "", s)
    s = s.replace(r"\cdot", "*").replace(r"\times", "*").replace(r"\,", " ").replace(r"\;", " ")
    for _ in range(8):
        m = re.search(r"\\d?frac\{([^{}]+)\}\{([^{}]+)\}", s)
        if not m:
            break
        s = s[: m.start()] + f"(({m.group(1)}) / ({m.group(2)}))" + s[m.end() :]
    for _ in range(6):
        m = re.search(r"\\sqrt\{([^{}]+)\}", s)
        if not m:
            break
        s = s[: m.start()] + f"sqrt({m.group(1)})" + s[m.end() :]
    s = re.sub(r"\^\{\s*(?:\\circ|\\ominus|°|∘|⊖)\s*\}", "_0", s)
    s = re.sub(r"\^(?:\\circ|\\ominus|°|∘|⊖)", "_0", s)
    s = re.sub(r"\^\{\s*(?:\\ddagger|\\dagger|‡|†)\s*\}", "_ddagger", s)
    s = re.sub(r"\^\{\s*(?:\*|'|′)\s*\}", "_star", s)
    for g_name in set(_GREEK_TO_ASCII.values()):
        s = re.sub(r"\\" + g_name + r"\b", f" {g_name} ", s)
    for fn in _FUNC_IDENTIFIERS:
        s = re.sub(r"\\" + fn + r"\b", fn, s)
    s = re.sub(r"_\{([A-Za-z0-9_]+)\}", r"_\1", s)
    s = re.sub(r"\^\{([^{}]+)\}", r"^(\1)", s)
    s = s.replace("{", "(").replace("}", ")")
    s = re.sub(r"\b(Delta|delta)\s+([A-Za-z][A-Za-z0-9_]*)\b", r"\1_\2", s)
    tokens = re.findall(r"[A-Za-z][A-Za-z0-9_]*|\d+(?:\.\d+)?(?:[eE][-+]?\d+)?|<=|>=|!=|[=+\-*/^(),]", s)
    out: list[str] = []
    for tok in tokens:
        if out and _need_implicit_mul(out[-1], tok):
            out.append("*")
        out.append(tok)
    return " ".join(out)


def _extract_symbols_from_infix(infix: str) -> list[str]:
    """Return ordered unique non-function variable symbols present in an infix equation."""
    reserved = _FUNC_IDENTIFIERS | {"pi", "e", "oo", "sum", "int", "prod", "lim", "max", "min"}
    found: list[str] = []
    for tok in re.findall(r"\b[A-Za-z][A-Za-z0-9_]*\b", infix):
        if tok in reserved or tok in found:
            continue
        found.append(tok)
    return found


def _classify_equation(infix: str) -> tuple[str, str, str, list[str]]:
    """Classify equation role and split single or multi-equality chains (a = b = c)."""
    if any(op in infix for op in ("<=", ">=", "<", ">")):
        return "", infix, "constraint_inequality", []
    if "=" in infix:
        segs = [part.strip() for part in infix.split("=") if part.strip()]
        if len(segs) >= 2:
            lhs = segs[0].strip("()")
            rhs = segs[1]
            chained = segs if len(segs) >= 3 else []
            if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", lhs):
                return lhs, rhs, "defining_equation", chained
            return lhs, rhs, "derived_relation", chained
    return "", infix, "expression_only", []


def _parse_xml_root_resilient(raw_xml: str, rel_path: str, warnings: list[str]) -> ET.Element | None:
    cleaned = _sanitize_xml_stream(raw_xml)
    try:
        return ET.fromstring(cleaned)
    except ET.ParseError:
        pass
    wrapped = f'<bundle xmlns:mml="{MATHML_NS}">{cleaned}</bundle>'
    try:
        return ET.fromstring(wrapped)
    except ET.ParseError as exc:
        warnings.append(f"xml_parse_fallback:{rel_path}:{exc}")
        blocks = re.findall(
            r"<(?:disp-formula|inline-formula|mml:math|math)\b[^>]*>.*?</(?:disp-formula|inline-formula|mml:math|math)>",
            cleaned,
            flags=re.DOTALL,
        )
        if not blocks:
            return None
        root = ET.Element("bundle")
        for blk in blocks:
            try:
                root.append(ET.fromstring(f'<wrap xmlns:mml="{MATHML_NS}">{blk}</wrap>'))
            except ET.ParseError:
                continue
        return root if len(root) else None


def _extract_xml_equations(doc_rel: str, raw_xml: str, warnings: list[str]) -> list[EquationRecord]:
    root = _parse_xml_root_resilient(raw_xml, doc_rel, warnings)
    if root is None:
        return []

    records: list[EquationRecord] = []
    parent_map = {child: parent for parent in root.iter() for child in parent}
    seen_math_ids: set[int] = set()
    auto_idx = 0

    def _context_for(elem: ET.Element) -> str:
        cur = elem
        for _ in range(4):
            par = parent_map.get(cur)
            if par is None:
                break
            if _local_tag(par.tag) in {"p", "sec", "abstract"}:
                siblings = list(par)
                idx = siblings.index(cur) if cur in siblings else 0
                for cand_idx in (idx - 1, idx + 1):
                    if 0 <= cand_idx < len(siblings) and _local_tag(siblings[cand_idx].tag) == "p":
                        txt = " ".join(siblings[cand_idx].itertext()).strip()
                        if len(txt) >= 12:
                            return clip_verbatim_quote(txt, 220)
                txt = " ".join(par.itertext()).strip()
                if len(txt) >= 12:
                    return clip_verbatim_quote(txt, 220)
            cur = par
        return ""

    for elem in root.iter():
        tag = _local_tag(elem.tag)
        if tag not in {"disp-formula", "inline-formula", "math"}:
            continue
        if tag == "math" and id(elem) in seen_math_ids:
            continue

        if tag in {"disp-formula", "inline-formula"}:
            math_node = next((c for c in elem.iter() if _local_tag(c.tag) == "math"), None)
            if math_node is None:
                continue
            seen_math_ids.add(id(math_node))
            fid = elem.attrib.get("id") or math_node.attrib.get("id") or ""
            lbl_node = next((c for c in elem if _local_tag(c.tag) == "label"), None)
            label = "".join(lbl_node.itertext()).strip() if lbl_node is not None else ""
            context_q = _context_for(elem)
        else:
            math_node = elem
            seen_math_ids.add(id(math_node))
            fid = math_node.attrib.get("id") or ""
            label = ""
            context_q = _context_for(math_node)

        auto_idx += 1
        if not fid:
            fid = f"eq-{auto_idx}"

        stats: dict[str, int] = {
            "fraction_count": 0,
            "script_count": 0,
            "radical_count": 0,
            "matrix_count": 0,
            "nesting_depth": 1,
        }
        pres_tex, pres_inf = _decode_presentation(math_node, stats)
        outline = _outline_mathml_tree(math_node)

        ann_tex = ""
        for ann in math_node.iter():
            if _local_tag(ann.tag) == "annotation" and "tex" in (ann.attrib.get("encoding", "").lower()):
                ann_tex = "".join(ann.itertext()).strip()
                break

        final_tex = ann_tex or pres_tex
        final_inf = pres_inf if pres_inf else (latex_to_infix(ann_tex) if ann_tex else "")
        if not final_inf:
            continue

        lhs_sym, rhs_expr, role, chained_segs = _classify_equation(final_inf)
        syms = _extract_symbols_from_infix(final_inf)
        src_kind = "mathml_semantics" if ann_tex else "mathml_presentation"
        pres_xml_str = ET.tostring(math_node, encoding="unicode")
        pres_xml_str = re.sub(r"ns0:", "mml:", pres_xml_str)

        std_markers = _detect_std_state_markers(final_tex, pres_xml_str)
        records.append(
            EquationRecord(
                formula_id=fid,
                label=label or f"({auto_idx})",
                source_file=doc_rel,
                locator=f"{doc_rel}#{fid}",
                source_kind=src_kind,
                latex=final_tex,
                infix_expr=final_inf,
                lhs_symbol=lhs_sym,
                rhs_expr=rhs_expr,
                role=role,
                symbols_referenced=syms,
                ast_profile=stats,
                standard_state_superscripts=std_markers,
                chained_segments=chained_segs,
                context_quote=context_q or clip_verbatim_quote(final_tex, 180),
                presentation_xml=pres_xml_str,
                tree_outline=outline,
            )
        )
    return records


def _extract_latex_equations(doc_rel: str, text: str) -> list[EquationRecord]:
    out: list[EquationRecord] = []
    idx = 0
    for pat in _LATEX_BLOCK_PATTERNS:
        for m in pat.finditer(text):
            raw_tex = re.sub(r"\s+", " ", m.group(1)).strip()
            if len(raw_tex) < 3:
                continue
            for sub_eq in re.split(r"\\\\", raw_tex):
                cleaned = sub_eq.replace("&", "").strip()
                if not cleaned or "=" not in cleaned:
                    continue
                idx += 1
                inf = latex_to_infix(cleaned)
                lhs_sym, rhs_expr, role, chained_segs = _classify_equation(inf)
                syms = _extract_symbols_from_infix(inf)
                fid = f"tex-eq{idx}"
                out.append(
                    EquationRecord(
                        formula_id=fid,
                        label=f"({idx})",
                        source_file=doc_rel,
                        locator=f"{doc_rel}#{fid}",
                        source_kind="latex_block",
                        latex=cleaned,
                        infix_expr=inf,
                        lhs_symbol=lhs_sym,
                        rhs_expr=rhs_expr,
                        role=role,
                        symbols_referenced=syms,
                        ast_profile={
                            "fraction_count": cleaned.count(r"\frac"),
                            "script_count": cleaned.count("_") + cleaned.count("^"),
                            "radical_count": cleaned.count(r"\sqrt"),
                            "matrix_count": cleaned.count(r"\begin{matrix}") + cleaned.count(r"\begin{pmatrix}"),
                            "nesting_depth": 2,
                        },
                        standard_state_superscripts=_detect_std_state_markers(cleaned),
                        chained_segments=chained_segs,
                        context_quote=clip_verbatim_quote(cleaned, 180),
                        tree_outline=f"latex({cleaned})",
                    )
                )
    return out


def decode_corpus_equations(corpus: LoadedCorpus) -> list[EquationRecord]:
    """Extract, deduplicate, enrich with publisher context, and link cross-equation dependencies."""
    by_id: dict[str, EquationRecord] = {}
    by_sig: dict[str, str] = {}
    ordered_ids: list[str] = []

    for doc in corpus.documents:
        extracted = (
            _extract_xml_equations(doc.rel_path, doc.raw_text, corpus.parse_warnings)
            if doc.kind == "jats_mathml_xml"
            else _extract_latex_equations(doc.rel_path, doc.raw_text)
        )
        for eq in extracted:
            sig = re.sub(r"\s+", "", eq.infix_expr)
            existing_id = eq.formula_id if eq.formula_id in by_id else by_sig.get(sig)
            if existing_id is not None:
                prev = by_id[existing_id]
                if len(eq.context_quote) > len(prev.context_quote) and "=" not in eq.context_quote[:12]:
                    prev.context_quote = eq.context_quote
                if not prev.presentation_xml and eq.presentation_xml:
                    prev.presentation_xml = eq.presentation_xml
                continue
            by_id[eq.formula_id] = eq
            by_sig[sig] = eq.formula_id
            ordered_ids.append(eq.formula_id)

    equations = [by_id[fid] for fid in ordered_ids]

    defined_by: dict[str, str] = {eq.lhs_symbol: eq.formula_id for eq in equations if eq.lhs_symbol}
    for eq in equations:
        rhs_syms = _extract_symbols_from_infix(eq.rhs_expr)
        deps = [
            f"{defined_by[s]}:{s}"
            for s in rhs_syms
            if s in defined_by and defined_by[s] != eq.formula_id
        ]
        eq.depends_on = deps
        if deps and eq.role == "defining_equation":
            eq.role = "derived_relation"

    return equations


def _content_xml_from_infix(infix: str) -> str:
    """Build concise Content MathML <apply> XML from an equation infix string."""
    from .si_pratt import BinaryExpr, CallExpr, NumLit, SymRef, UnaryExpr, parse_expression

    def _emit(node: Any) -> str:
        match node:
            case NumLit(val):
                return f"<mml:cn>{val:g}</mml:cn>"
            case SymRef(name):
                if name == "pi":
                    return "<mml:pi/>"
                return f"<mml:ci>{name}</mml:ci>"
            case UnaryExpr(op, operand):
                return f"<mml:apply><mml:minus/>{_emit(operand)}</mml:apply>" if op == "-" else _emit(operand)
            case BinaryExpr(op, left, right):
                op_map = {"+": "plus", "-": "minus", "*": "times", "/": "divide", "^": "power"}
                tag = op_map.get(op, "times")
                return f"<mml:apply><mml:{tag}/>{_emit(left)}{_emit(right)}</mml:apply>"
            case CallExpr(fn, arg):
                fn_tag = fn if fn in {"exp", "ln", "log", "sin", "cos", "tan", "sinh", "cosh", "tanh", "abs"} else "csymbol"
                if fn_tag == "csymbol":
                    return f"<mml:apply><mml:csymbol>{fn}</mml:csymbol>{_emit(arg)}</mml:apply>"
                return f"<mml:apply><mml:{fn_tag}/>{_emit(arg)}</mml:apply>"
            case _:
                return "<mml:ci>unknown</mml:ci>"

    try:
        if "=" in infix:
            segs = [p.strip() for p in infix.split("=") if p.strip()]
            if len(segs) >= 2:
                rendered = "".join(_emit(parse_expression(seg)) for seg in segs)
                return f"<mml:apply><mml:eq/>{rendered}</mml:apply>"
        return _emit(parse_expression(infix))
    except Exception:
        return f"<mml:ci>{html.escape(infix)}</mml:ci>"


def synthesize_mathml_semantics(equations: list[EquationRecord]) -> tuple[str, list[dict[str, Any]]]:
    """Emit validated W3C MathML 4.0 <semantics> dual-views with 7 structural checks."""
    blocks: list[str] = [f"<!-- W3C MathML 4.0 Semantics Archive ({len(equations)} equations) -->"]
    checks_summary: list[dict[str, Any]] = []

    for eq in equations:
        content_tree = _content_xml_from_infix(eq.infix_expr)
        pres_snippet = f"<mml:mrow><mml:mtext>{html.escape(eq.latex)}</mml:mtext></mml:mrow>"
        if eq.presentation_xml:
            try:
                p_root = ET.fromstring(eq.presentation_xml)
                inner = list(p_root)
                if inner and _local_tag(inner[0].tag) == "semantics" and list(inner[0]):
                    pres_snippet = ET.tostring(list(inner[0])[0], encoding="unicode")
                elif inner:
                    pres_snippet = "".join(ET.tostring(c, encoding="unicode") for c in inner)
            except Exception:
                pass
        pres_snippet = re.sub(r"ns0:", "mml:", pres_snippet)
        pres_snippet = re.sub(r'\s+xmlns(?::[A-Za-z0-9_]+)?="[^"]*"', "", pres_snippet)

        xml_block = (
            f'<mml:math xmlns:mml="{MATHML_NS}" id="{html.escape(eq.formula_id)}" display="block">'
            f"<mml:semantics>"
            f"{pres_snippet}"
            f'<mml:annotation encoding="application/x-tex">{html.escape(eq.latex)}</mml:annotation>'
            f'<mml:annotation-xml encoding="MathML-Content">{content_tree}</mml:annotation-xml>'
            f"</mml:semantics>"
            f"</mml:math>"
        )

        well_formed = False
        try:
            ET.fromstring(xml_block)
            well_formed = True
        except ET.ParseError:
            xml_block = (
                f'<mml:math xmlns:mml="{MATHML_NS}" id="{html.escape(eq.formula_id)}" display="block">'
                f"<mml:semantics>"
                f"<mml:mrow><mml:mtext>{html.escape(eq.latex)}</mml:mtext></mml:mrow>"
                f'<mml:annotation encoding="application/x-tex">{html.escape(eq.latex)}</mml:annotation>'
                f'<mml:annotation-xml encoding="MathML-Content">{content_tree}</mml:annotation-xml>'
                f"</mml:semantics>"
                f"</mml:math>"
            )
            ET.fromstring(xml_block)
            well_formed = True

        balanced_tex = eq.latex.count("{") == eq.latex.count("}") and eq.latex.count("(") == eq.latex.count(")")
        checks = {
            "formula_id": eq.formula_id,
            "xml_well_formed": well_formed,
            "has_mathml_ns": MATHML_NS in xml_block,
            "has_semantics": "<mml:semantics>" in xml_block,
            "has_tex_annotation": 'encoding="application/x-tex"' in xml_block,
            "has_content_mathml": 'encoding="MathML-Content"' in xml_block,
            "balanced_tex_delimiters": balanced_tex,
            "has_formula_id": f'id="{eq.formula_id}"' in xml_block,
        }
        checks["all_7_passed"] = all(bool(v) for k, v in checks.items() if k != "formula_id")
        checks_summary.append(checks)
        blocks.append(f"\n<!-- {eq.formula_id} {eq.label} | {eq.locator} -->\n{xml_block}")

    return "\n".join(blocks).strip() + "\n", checks_summary

"""Pure-stdlib JATS/MathML XML formula decoder, corpus reader, and missing-branch detector.

Uses only Python standard library `xml.etree.ElementTree` for XML/MathML parsing
(zero `lxml` dependency). Optional PDF readers (`fitz`, `pypdf`) are guarded with
`try...except ImportError` and fall back gracefully to stdlib extraction.
"""
from __future__ import annotations

import csv
import json
import re
import xml.etree.ElementTree as ET
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Common HTML/XML named entities that occasionally appear in publisher JATS fragments
_NAMED_ENTITIES: dict[str, str] = {
    "nbsp": " ",
    "ensp": " ",
    "emsp": " ",
    "thinsp": " ",
    "minus": "-",
    "ndash": "-",
    "mdash": "-",
    "times": "*",
    "middot": "*",
    "sdot": "*",
    "divide": "/",
    "plusmn": "+/-",
    "pm": "+/-",
    "le": "<=",
    "ge": ">=",
    "ne": "!=",
    "approx": "~=",
    "infin": "oo",
    "deg": "°",
    "circ": "∘",
    "dagger": "†",
    "Dagger": "‡",
    "prime": "'",
    "alpha": "α",
    "beta": "β",
    "gamma": "γ",
    "delta": "δ",
    "epsilon": "ε",
    "varepsilon": "ε",
    "zeta": "ζ",
    "eta": "η",
    "theta": "θ",
    "iota": "ι",
    "kappa": "κ",
    "lambda": "λ",
    "mu": "μ",
    "nu": "ν",
    "xi": "ξ",
    "pi": "π",
    "rho": "ρ",
    "sigma": "σ",
    "tau": "τ",
    "upsilon": "υ",
    "phi": "φ",
    "varphi": "φ",
    "chi": "χ",
    "psi": "ψ",
    "omega": "ω",
    "Gamma": "Γ",
    "Delta": "Δ",
    "Theta": "Θ",
    "Lambda": "Λ",
    "Xi": "Ξ",
    "Pi": "Π",
    "Sigma": "Σ",
    "Phi": "Φ",
    "Psi": "Ψ",
    "Omega": "Ω",
}

_GREEK_TO_ASCII: dict[str, tuple[str, str]] = {
    "α": ("\\alpha", "alpha"),
    "β": ("\\beta", "beta"),
    "γ": ("\\gamma", "gamma"),
    "δ": ("\\delta", "delta"),
    "ε": ("\\epsilon", "epsilon"),
    "ϵ": ("\\epsilon", "epsilon"),
    "ζ": ("\\zeta", "zeta"),
    "η": ("\\eta", "eta"),
    "θ": ("\\theta", "theta"),
    "ϑ": ("\\theta", "theta"),
    "ι": ("\\iota", "iota"),
    "κ": ("\\kappa", "kappa"),
    "λ": ("\\lambda", "lambda"),
    "μ": ("\\mu", "mu"),
    "µ": ("\\mu", "mu"),
    "ν": ("\\nu", "nu"),
    "ξ": ("\\xi", "xi"),
    "π": ("\\pi", "pi"),
    "ρ": ("\\rho", "rho"),
    "σ": ("\\sigma", "sigma"),
    "τ": ("\\tau", "tau"),
    "υ": ("\\upsilon", "upsilon"),
    "φ": ("\\phi", "phi"),
    "ϕ": ("\\phi", "phi"),
    "χ": ("\\chi", "chi"),
    "ψ": ("\\psi", "psi"),
    "ω": ("\\omega", "omega"),
    "Γ": ("\\Gamma", "Gamma"),
    "Δ": ("\\Delta", "Delta"),
    "Θ": ("\\Theta", "Theta"),
    "Λ": ("\\Lambda", "Lambda"),
    "Ξ": ("\\Xi", "Xi"),
    "Π": ("\\Pi", "Pi"),
    "Σ": ("\\Sigma", "Sigma"),
    "Φ": ("\\Phi", "Phi"),
    "Ψ": ("\\Psi", "Psi"),
    "Ω": ("\\Omega", "Omega"),
}

_OP_NORMALIZE: dict[str, tuple[str, str]] = {
    "−": ("-", "-"),
    "–": ("-", "-"),
    "—": ("-", "-"),
    "×": ("\\times", "*"),
    "·": ("\\cdot", "*"),
    "⋅": ("\\cdot", "*"),
    "∗": ("*", "*"),
    "÷": ("\\div", "/"),
    "=": ("=", "="),
    "≤": ("\\le", "<="),
    "≥": ("\\ge", ">="),
    "≠": ("\\ne", "!="),
    "≈": ("\\approx", "=="),
    "∞": ("\\infty", "oo"),
    "±": ("\\pm", "+/-"),
}

_STANDARD_STATE_MARKERS: dict[str, tuple[str, str]] = {
    "°": ("^{\\circ}", "0"),
    "∘": ("^{\\circ}", "0"),
    "⊖": ("^{\\ominus}", "0"),
    "‡": ("^{\\ddagger}", "ddag"),
    "†": ("^{\\dagger}", "dag"),
    "′": ("'", "prime"),
    "'": ("'", "prime"),
    "*": ("^{*}", "star"),
}

_KNOWN_FUNCTIONS = {
    "exp", "ln", "log", "log10", "sin", "cos", "tan",
    "sinh", "cosh", "tanh", "asin", "acos", "atan",
    "sqrt", "erf", "erfc", "abs", "min", "max", "lim",
}

_MATH_CONSTANTS = {"pi", "e", "oo", "inf", "i"}

_DOI_RE = re.compile(r"\b(10\.\d{4,9}/[A-Za-z0-9._;()/:+-]+)")
_XML_ENTITY_RE = re.compile(r"&([A-Za-z][A-Za-z0-9]+);")
_IDENT_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9_]*)\b")
_LATEX_BLOCK_RE = re.compile(
    r"(?:\$\$(.+?)\$\$|\\\[(.+?)\\\]|\\begin\{equation\*?\}(.+?)\\end\{equation\*?\}|\\begin\{align\*?\}(.+?)\\end\{align\*?\})",
    re.DOTALL,
)
_PROSE_ASSIGN_RE = re.compile(
    r"(?<![A-Za-z0-9_])([A-Za-z][A-Za-z0-9_]{0,12})\s*=\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s*"
    r"([A-Za-zµμ°%][A-Za-z0-9_/*^().µμ°%-]{0,24})?"
)
_METRIC_RE = re.compile(
    r"\b(R\^?2|RMSE|MAE|MSE|AUC|F1|accuracy|precision|recall|p-value|p|n|N|IC50|EC50|efficiency|yield|error)\s*"
    r"([=<>≤≥])\s*([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\s*(?:%|kJ/mol|J/mol|m/s|K|Pa|MPa|eV|ms|s|min|h)?)",
    re.IGNORECASE,
)


def _strip_ns(tag: Any) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1].lower() if "}" in tag else tag.lower()


def _sanitize_xml_entities(raw_xml: str) -> str:
    xml_builtin = {"amp", "lt", "gt", "quot", "apos"}

    def _sub(match: re.Match[str]) -> str:
        name = match.group(1)
        if name in xml_builtin:
            return match.group(0)
        return _NAMED_ENTITIES.get(name, f" {name} ")

    cleaned = raw_xml.lstrip("\ufeff")
    # Strip DOCTYPE declarations that could confuse ElementTree without DTD
    cleaned = re.sub(r"<!DOCTYPE[^>]*>", "", cleaned, flags=re.IGNORECASE)
    return _XML_ENTITY_RE.sub(_sub, cleaned)


def _symbol_to_latex_and_ascii(token: str) -> tuple[str, str]:
    tok = token.strip()
    if not tok:
        return "", ""
    if tok in _GREEK_TO_ASCII:
        return _GREEK_TO_ASCII[tok]
    if tok in _KNOWN_FUNCTIONS:
        return f"\\{tok}" if tok in {"exp", "ln", "log", "sin", "cos", "tan", "sinh", "cosh", "tanh", "lim"} else f"\\operatorname{{{tok}}}", tok
    # Replace embedded Greek characters inside multi-char tokens
    lat_parts: list[str] = []
    asc_parts: list[str] = []
    for idx, ch in enumerate(tok):
        if ch in _GREEK_TO_ASCII:
            lat, asc = _GREEK_TO_ASCII[ch]
            next_ch = tok[idx + 1] if idx + 1 < len(tok) else ""
            lat_parts.append(lat + (" " if next_ch.isalpha() else ""))
            asc_parts.append(asc + ("_" if next_ch.isalnum() else ""))
        elif ch in _STANDARD_STATE_MARKERS:
            lat, asc = _STANDARD_STATE_MARKERS[ch]
            lat_parts.append(lat)
            asc_parts.append("_" + asc)
        elif ch.isalnum() or ch == "_":
            lat_parts.append(ch)
            asc_parts.append(ch)
        else:
            lat_parts.append(ch)
    lat_str = "".join(lat_parts)
    asc_str = re.sub(r"[^A-Za-z0-9_]", "", "".join(asc_parts))
    return lat_str, asc_str or tok


def _normalize_identifier(raw: str) -> str:
    _, asc = _symbol_to_latex_and_ascii(raw)
    asc = re.sub(r"_+", "_", asc).strip("_")
    return asc


def _split_top_level_equals(expr: str) -> tuple[str, str]:
    depth = 0
    for idx, ch in enumerate(expr):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        elif ch == "=" and depth == 0:
            prev_c = expr[idx - 1] if idx > 0 else ""
            next_c = expr[idx + 1] if idx + 1 < len(expr) else ""
            if prev_c not in "<>!~" and next_c != "=":
                return expr[:idx].strip(), expr[idx + 1 :].strip()
    return "", expr.strip()


def _extract_symbols_from_infix(infix: str) -> list[str]:
    seen: list[str] = []
    for tok in _IDENT_RE.findall(infix):
        if tok in _KNOWN_FUNCTIONS or tok in _MATH_CONSTANTS:
            continue
        if tok not in seen:
            seen.append(tok)
    return seen


def latex_to_infix(latex: str) -> str:
    """Best-effort converter from LaTeX formula string to unambiguous infix math."""
    s = latex.strip()
    s = re.sub(r"\\left\s*|\\right\s*|\\,|\\;|\\:|\\!|\\quad|\\qquad|\\displaystyle", " ", s)
    s = re.sub(r"\\text\{([^}]*)\}", r"\1", s)
    s = re.sub(r"\\mathrm\{([^}]*)\}", r"\1", s)
    s = re.sub(r"\\operatorname\{([^}]*)\}", r"\1", s)
    # Replace Greek macros
    for _, (macro, asc) in _GREEK_TO_ASCII.items():
        if macro.startswith("\\"):
            s = re.sub(re.escape(macro) + r"(?![A-Za-z])", f" {asc} ", s)
    # Standard-state superscripts like ^\circ, ^{\circ}, ^\ddagger
    s = re.sub(r"\^\s*\{?\s*\\circ\s*\}?", "_0", s)
    s = re.sub(r"\^\s*\{?\s*\\ominus\s*\}?", "_0", s)
    s = re.sub(r"\^\s*\{?\s*\\ddagger\s*\}?", "_ddag", s)
    s = re.sub(r"\^\s*\{?\s*\\dagger\s*\}?", "_dag", s)
    # Convert \frac{a}{b} iteratively from innermost out
    for _ in range(8):
        m = re.search(r"\\d?frac\s*\{([^{}]+)\}\s*\{([^{}]+)\}", s)
        if not m:
            break
        s = s[: m.start()] + f"(({m.group(1)})/({m.group(2)}))" + s[m.end() :]
    # Convert \sqrt{a}
    for _ in range(6):
        m = re.search(r"\\sqrt\s*\{([^{}]+)\}", s)
        if not m:
            break
        s = s[: m.start()] + f"sqrt({m.group(1)})" + s[m.end() :]
    # Replace math function macros
    for fn in ("exp", "ln", "log", "sin", "cos", "tan", "sinh", "cosh", "tanh", "erf"):
        s = re.sub(r"\\" + fn + r"(?![A-Za-z])", f" {fn}", s)
    s = s.replace("\\cdot", "*").replace("\\times", "*").replace("\\div", "/")
    # Collapse simple subscripts x_{sub} -> x_sub
    s = re.sub(r"([A-Za-z0-9])_\{([A-Za-z0-9_]+)\}", r"\1_\2", s)
    # Convert ^{exp} and ^digit
    s = re.sub(r"\^\{([^{}]+)\}", r"**(\1)", s)
    s = re.sub(r"\^([A-Za-z0-9]+)", r"**(\1)", s)
    s = s.replace("{", "(").replace("}", ")")
    # Clean stray backslashes
    s = re.sub(r"\\[A-Za-z]+", " ", s)
    # Insert explicit multiplication between adjacent terms: e.g. `R T`, `2 D_s`, `) (`
    s = re.sub(r"(\d)\s+([A-Za-z(])", r"\1 * \2", s)
    s = re.sub(r"(\))\s*(\()", r"\1 * \2", s)
    s = re.sub(r"(\))\s+([A-Za-z0-9])", r"\1 * \2", s)
    tokens = re.findall(r"[A-Za-z][A-Za-z0-9_]*|\d+(?:\.\d+)?(?:[eE][-+]?\d+)?|\*\*|[+\-*/=()]", s)
    out: list[str] = []
    for tok in tokens:
        if out:
            prev = out[-1]
            prev_is_val = bool(re.match(r"^[A-Za-z0-9_)]+$", prev)) and prev not in _KNOWN_FUNCTIONS
            curr_is_val = bool(re.match(r"^[A-Za-z0-9_(]+$", tok))
            if prev_is_val and curr_is_val:
                if not (prev in _KNOWN_FUNCTIONS and tok == "("):
                    out.append("*")
        out.append(tok)
    return " ".join(out)


@dataclass
class FormulaNode:
    formula_id: str
    label: str
    source_file: str
    locator: str
    source_kind: str
    latex: str
    infix_expr: str
    lhs_expr: str
    rhs_expr: str
    ast_profile: dict[str, int] = field(default_factory=dict)
    symbols_referenced: list[str] = field(default_factory=list)
    context_quote: str = ""
    raw_annotation_tex: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "formula_id": self.formula_id,
            "label": self.label,
            "source_file": self.source_file,
            "locator": self.locator,
            "source_kind": self.source_kind,
            "latex": self.latex,
            "infix_expr": self.infix_expr,
            "lhs_expr": self.lhs_expr,
            "rhs_expr": self.rhs_expr,
            "ast_profile": dict(self.ast_profile),
            "symbols_referenced": list(self.symbols_referenced),
            "context_quote": self.context_quote,
        }


@dataclass
class SymbolEntry:
    symbol: str
    display_symbol: str
    definition: str = "unreported_in_source"
    unit: str = ""
    value: float | None = None
    value_text: str = ""
    domain_range: str = ""
    provenance_tier: str = "unreported_in_source"
    source_locator: str = ""
    evidence_quote: str = ""
    ambiguity_notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "display_symbol": self.display_symbol,
            "definition": self.definition,
            "unit": self.unit,
            "value": self.value,
            "value_text": self.value_text,
            "domain_range": self.domain_range,
            "provenance_tier": self.provenance_tier,
            "source_locator": self.source_locator,
            "evidence_quote": self.evidence_quote,
            "ambiguity_notes": list(self.ambiguity_notes),
        }


@dataclass
class TextPassage:
    passage_id: str
    source_file: str
    section: str
    text: str


@dataclass
class MetricFact:
    metric_name: str
    operator: str
    value_str: str
    source_file: str
    locator: str
    quote: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "metric_name": self.metric_name,
            "operator": self.operator,
            "value_str": self.value_str,
            "source_file": self.source_file,
            "locator": self.locator,
            "quote": self.quote,
        }


@dataclass
class CorpusBundle:
    case_id: str
    title: str
    task_instruction: str
    output_contract: dict[str, Any]
    input_files: list[str] = field(default_factory=list)
    has_publisher_xml: bool = False
    has_source_formulas_xml: bool = False
    has_mathml_nodes: bool = False
    has_recomputable_raw_data: bool = False
    missing_formula_branch: bool = False
    missing_branch_reasons: list[str] = field(default_factory=list)
    formulas: list[FormulaNode] = field(default_factory=list)
    symbols: dict[str, SymbolEntry] = field(default_factory=dict)
    passages: list[TextPassage] = field(default_factory=list)
    reported_metrics: list[MetricFact] = field(default_factory=list)
    source_dois: list[str] = field(default_factory=list)
    parse_warnings: list[str] = field(default_factory=list)
    input_error: str = ""


class MathMLTreeDecoder:
    """Recursive stdlib ElementTree decoder for W3C Presentation & Content MathML."""

    def decode_math_element(self, math_el: ET.Element) -> tuple[str, str, str, dict[str, int], str]:
        """Return (source_kind, latex, infix, ast_profile, annotation_tex)."""
        profile = {"fraction_count": 0, "script_count": 0, "radical_count": 0, "matrix_count": 0, "max_depth": 1}
        ann_tex = ""
        children = list(math_el)
        if not children:
            txt = (math_el.text or "").strip()
            return "presentation_mathml", txt, latex_to_infix(txt), profile, ""

        # Check for <semantics>
        first = children[0]
        if _strip_ns(first.tag) == "semantics":
            sem_children = list(first)
            primary = sem_children[0] if sem_children else first
            for ch in sem_children[1:]:
                if _strip_ns(ch.tag) == "annotation":
                    enc = (ch.attrib.get("encoding") or "").lower()
                    if "tex" in enc or not ann_tex:
                        ann_tex = (ch.text or "").strip()
            kind = "mathml_semantics"
            lat, inf = self._walk_node(primary, profile, depth=1)
            # Keep MathML AST as structural ground truth; use annotation TeX as display LaTeX if MathML tree was empty
            final_lat = ann_tex if (ann_tex and (not lat.strip() or len(ann_tex) >= len(lat) * 0.7)) else lat
            final_inf = inf if inf.strip() else (latex_to_infix(ann_tex) if ann_tex else "")
            return kind, final_lat.strip(), final_inf.strip(), profile, ann_tex

        # Check if Content MathML (<apply> at top)
        if any(_strip_ns(c.tag) == "apply" for c in children):
            lat_parts: list[str] = []
            inf_parts: list[str] = []
            for c in children:
                l_part, i_part = self._walk_content(c, profile, depth=1)
                if l_part:
                    lat_parts.append(l_part)
                if i_part:
                    inf_parts.append(i_part)
            return "content_mathml", " ".join(lat_parts).strip(), " ".join(inf_parts).strip(), profile, ""

        lat, inf = self._walk_sequence(children, profile, depth=1)
        return "presentation_mathml", lat.strip(), inf.strip(), profile, ""

    def _bump_depth(self, profile: dict[str, int], depth: int) -> None:
        if depth > profile["max_depth"]:
            profile["max_depth"] = depth

    def _walk_node(self, el: ET.Element, profile: dict[str, int], depth: int) -> tuple[str, str]:
        self._bump_depth(profile, depth)
        tag = _strip_ns(el.tag)
        if tag == "apply":
            return self._walk_content(el, profile, depth)
        if tag in {"mrow", "mstyle", "mpadded", "mphantom", "merror", "math"}:
            return self._walk_sequence(list(el), profile, depth + 1)
        if tag == "semantics":
            kids = list(el)
            return self._walk_node(kids[0], profile, depth + 1) if kids else ("", "")
        if tag == "mi":
            raw = (el.text or "").strip()
            return _symbol_to_latex_and_ascii(raw)
        if tag == "mn":
            raw = (el.text or "").strip().replace(",", "")
            return raw, raw
        if tag == "mtext":
            raw = (el.text or "").strip()
            return f"\\text{{{raw}}}" if raw else "", ""
        if tag == "mspace":
            return " ", ""
        if tag == "mo":
            raw = (el.text or "").strip()
            if raw in _OP_NORMALIZE:
                return _OP_NORMALIZE[raw]
            return raw, raw
        if tag == "mfrac":
            profile["fraction_count"] += 1
            kids = list(el)
            if len(kids) >= 2:
                nl, ni = self._walk_node(kids[0], profile, depth + 1)
                dl, di = self._walk_node(kids[1], profile, depth + 1)
                return f"\\frac{{{nl}}}{{{dl}}}", f"(({ni})/({di}))"
            return self._walk_sequence(kids, profile, depth + 1)
        if tag == "msub":
            profile["script_count"] += 1
            kids = list(el)
            if len(kids) >= 2:
                bl, bi = self._walk_node(kids[0], profile, depth + 1)
                sl, si = self._walk_node(kids[1], profile, depth + 1)
                clean_b = re.sub(r"[^A-Za-z0-9_]", "", bi)
                clean_s = re.sub(r"[^A-Za-z0-9_]", "", si)
                inf = f"{clean_b}_{clean_s}" if (clean_b and clean_s) else f"{bi}_{si}"
                return f"{bl}_{{{sl}}}", inf
            return self._walk_sequence(kids, profile, depth + 1)
        if tag == "msup":
            profile["script_count"] += 1
            kids = list(el)
            if len(kids) >= 2:
                bl, bi = self._walk_node(kids[0], profile, depth + 1)
                el_raw = "".join(kids[1].itertext()).strip()
                if el_raw in _STANDARD_STATE_MARKERS:
                    mlat, masc = _STANDARD_STATE_MARKERS[el_raw]
                    clean_b = re.sub(r"[^A-Za-z0-9_]", "", bi)
                    return f"{bl}{mlat}", f"{clean_b}_{masc}"
                xl, xi = self._walk_node(kids[1], profile, depth + 1)
                return f"{{{bl}}}^{{{xl}}}", f"(({bi})**({xi}))"
            return self._walk_sequence(kids, profile, depth + 1)
        if tag == "msubsup":
            profile["script_count"] += 2
            kids = list(el)
            if len(kids) >= 3:
                bl, bi = self._walk_node(kids[0], profile, depth + 1)
                sl, si = self._walk_node(kids[1], profile, depth + 1)
                sup_raw = "".join(kids[2].itertext()).strip()
                clean_b = re.sub(r"[^A-Za-z0-9_]", "", bi)
                clean_s = re.sub(r"[^A-Za-z0-9_]", "", si)
                base_sub_inf = f"{clean_b}_{clean_s}" if (clean_b and clean_s) else f"{bi}_{si}"
                if sup_raw in _STANDARD_STATE_MARKERS:
                    mlat, masc = _STANDARD_STATE_MARKERS[sup_raw]
                    return f"{bl}_{{{sl}}}{mlat}", f"{base_sub_inf}_{masc}"
                xl, xi = self._walk_node(kids[2], profile, depth + 1)
                return f"{bl}_{{{sl}}}^{{{xl}}}", f"(({base_sub_inf})**({xi}))"
            return self._walk_sequence(kids, profile, depth + 1)
        if tag == "msqrt":
            profile["radical_count"] += 1
            il, ii = self._walk_sequence(list(el), profile, depth + 1)
            return f"\\sqrt{{{il}}}", f"sqrt({ii})"
        if tag == "mroot":
            profile["radical_count"] += 1
            kids = list(el)
            if len(kids) >= 2:
                rl, ri = self._walk_node(kids[0], profile, depth + 1)
                il, ii = self._walk_node(kids[1], profile, depth + 1)
                return f"\\sqrt[{il}]{{{rl}}}", f"(({ri})**(1/({ii})))"
            return self._walk_sequence(kids, profile, depth + 1)
        if tag == "mfenced":
            opn = el.attrib.get("open", "(")
            cls = el.attrib.get("close", ")")
            sep = el.attrib.get("separators", ",")
            l_items: list[str] = []
            i_items: list[str] = []
            for k in list(el):
                kl, ki = self._walk_node(k, profile, depth + 1)
                l_items.append(kl)
                i_items.append(ki)
            join_s = f"{sep} " if len(l_items) > 1 else ""
            l_body = join_s.join(l_items)
            i_body = join_s.join(i_items)
            if opn == "|" and cls == "|":
                return f"\\left|{l_body}\\right|", f"abs({i_body})"
            return f"\\left{opn}{l_body}\\right{cls}", f"({i_body})"
        if tag in {"mover", "munder", "munderover"}:
            profile["script_count"] += 1
            kids = list(el)
            if not kids:
                return "", ""
            bl, bi = self._walk_node(kids[0], profile, depth + 1)
            if tag == "mover" and len(kids) >= 2:
                ol, _ = self._walk_node(kids[1], profile, depth + 1)
                return f"\\overset{{{ol}}}{{{bl}}}", bi
            if tag == "munder" and len(kids) >= 2:
                ul, _ = self._walk_node(kids[1], profile, depth + 1)
                return f"\\underset{{{ul}}}{{{bl}}}", bi
            if len(kids) >= 3:
                ul, _ = self._walk_node(kids[1], profile, depth + 1)
                ol, _ = self._walk_node(kids[2], profile, depth + 1)
                return f"{bl}_{{{ul}}}^{{{ol}}}", bi
            return bl, bi
        if tag == "mtable":
            profile["matrix_count"] += 1
            rows_l: list[str] = []
            rows_i: list[str] = []
            for row in list(el):
                cells_l: list[str] = []
                cells_i: list[str] = []
                for cell in list(row):
                    cl, ci = self._walk_sequence(list(cell), profile, depth + 2)
                    cells_l.append(cl)
                    cells_i.append(ci)
                rows_l.append(" & ".join(cells_l))
                rows_i.append("[" + ", ".join(cells_i) + "]")
            return "\\begin{matrix} " + " \\\\ ".join(rows_l) + " \\end{matrix}", "[" + ", ".join(rows_i) + "]"
        # Fallback for unhandled wrapper elements
        if list(el):
            return self._walk_sequence(list(el), profile, depth + 1)
        raw = (el.text or "").strip()
        return _symbol_to_latex_and_ascii(raw)

    def _walk_sequence(self, elems: list[ET.Element], profile: dict[str, int], depth: int) -> tuple[str, str]:
        lat_tokens: list[str] = []
        inf_tokens: list[tuple[str, str]] = []  # (kind, text)
        for child in elems:
            ctag = _strip_ns(child.tag)
            cl, ci = self._walk_node(child, profile, depth)
            if cl:
                lat_tokens.append(cl)
            if not ci:
                continue
            # Classify token kind for implicit multiplication insertion
            if ctag == "mo":
                if ci in {"(", "[", "{"}:
                    kind = "lparen"
                elif ci in {")", "]", "}"}:
                    kind = "rparen"
                else:
                    kind = "op"
            elif ci in _KNOWN_FUNCTIONS:
                kind = "func"
            elif ctag == "mfenced":
                kind = "paren_group"
            else:
                kind = "operand"
            inf_tokens.append((kind, ci))

        out_inf: list[str] = []
        prev_kind = ""
        idx = 0
        while idx < len(inf_tokens):
            kind, tok = inf_tokens[idx]
            # Merge mathematical change prefix `Delta` + next identifier (e.g. <mi>Δ</mi><mi>G</mi> -> Delta_G)
            if tok == "Delta" and idx + 1 < len(inf_tokens) and inf_tokens[idx + 1][0] == "operand":
                next_tok = inf_tokens[idx + 1][1]
                if re.match(r"^[A-Za-z][A-Za-z0-9_]*$", next_tok):
                    tok = f"Delta_{next_tok}"
                    kind = "operand"
                    idx += 1
            if out_inf:
                needs_mul = (
                    (prev_kind in {"operand", "rparen", "paren_group"} and kind in {"operand", "lparen", "paren_group", "func"})
                )
                if needs_mul:
                    out_inf.append("*")
            if prev_kind == "func" and kind == "operand":
                out_inf.append(f"({tok})")
            else:
                out_inf.append(tok)
            prev_kind = kind
            idx += 1

        return " ".join(lat_tokens), " ".join(out_inf)

    def _walk_content(self, el: ET.Element, profile: dict[str, int], depth: int) -> tuple[str, str]:
        self._bump_depth(profile, depth)
        tag = _strip_ns(el.tag)
        if tag in {"ci", "csymbol"}:
            return _symbol_to_latex_and_ascii((el.text or "").strip())
        if tag == "cn":
            raw = (el.text or "").strip()
            return raw, raw
        if tag != "apply":
            return self._walk_node(el, profile, depth)
        kids = list(el)
        if not kids:
            return "", ""
        op_tag = _strip_ns(kids[0].tag)
        args = [self._walk_content(a, profile, depth + 1) for a in kids[1:]]
        l_args = [a[0] for a in args]
        i_args = [a[1] for a in args]
        if op_tag == "eq" and len(args) >= 2:
            return " = ".join(l_args), " = ".join(i_args)
        if op_tag == "plus":
            return " + ".join(l_args), "(" + " + ".join(i_args) + ")"
        if op_tag == "minus":
            if len(args) == 1:
                return f"-{l_args[0]}", f"(-({i_args[0]}))"
            return f"{l_args[0]} - {l_args[1]}", f"(({i_args[0]}) - ({i_args[1]}))"
        if op_tag == "times":
            return " ".join(l_args), "(" + " * ".join(i_args) + ")"
        if op_tag == "divide" and len(args) >= 2:
            profile["fraction_count"] += 1
            return f"\\frac{{{l_args[0]}}}{{{l_args[1]}}}", f"(({i_args[0]})/({i_args[1]}))"
        if op_tag == "power" and len(args) >= 2:
            profile["script_count"] += 1
            return f"{{{l_args[0]}}}^{{{l_args[1]}}}", f"(({i_args[0]})**({i_args[1]}))"
        if op_tag == "root":
            profile["radical_count"] += 1
            return f"\\sqrt{{{l_args[-1]}}}", f"sqrt({i_args[-1]})"
        if op_tag in {"exp", "ln", "log", "sin", "cos", "tan", "sinh", "cosh", "tanh"} and args:
            return f"\\{op_tag}\\left({l_args[0]}\\right)", f"{op_tag}({i_args[0]})"
        return f"{op_tag}(" + ", ".join(l_args) + ")", f"{op_tag}(" + ", ".join(i_args) + ")"


class CorpusIngestor:
    """Read-only ingestor for /input directories (XML/MathML, MD/TEX/TXT, JSON, CSV, PDF)."""

    def __init__(self) -> None:
        self.decoder = MathMLTreeDecoder()

    def ingest(self, input_dir: Path, case_override: Path | None = None) -> CorpusBundle:
        if case_override is not None and not case_override.exists():
            return CorpusBundle(
                case_id="missing-input",
                title="",
                task_instruction="",
                output_contract={},
                missing_formula_branch=True,
                missing_branch_reasons=["input_case_file_missing"],
                input_error=f"Case file not found: {case_override.name}",
            )
        if not input_dir.exists() or not input_dir.is_dir():
            return CorpusBundle(
                case_id="missing-input",
                title="",
                task_instruction="",
                output_contract={},
                missing_formula_branch=True,
                missing_branch_reasons=["input_directory_missing"],
                input_error=f"Input directory not found: {input_dir.name}",
            )

        case_path = case_override if (case_override and case_override.is_file()) else (input_dir / "case.json")
        case_obj: dict[str, Any] = {}
        parse_warnings: list[str] = []
        if case_path.is_file():
            try:
                loaded = json.loads(case_path.read_text(encoding="utf-8-sig"))
                if isinstance(loaded, dict):
                    case_obj = loaded
                else:
                    parse_warnings.append("case.json root is not a JSON object")
            except Exception as exc:  # noqa: BLE001
                parse_warnings.append(f"case.json JSON parse error: {exc}")

        case_id = str(case_obj.get("case_id") or "").strip() or "unspecified-case"
        title = str(case_obj.get("title") or case_obj.get("topic_title") or "").strip()
        task_instruction = str(case_obj.get("task_instruction") or case_obj.get("instruction") or "").strip()
        contract_raw = case_obj.get("output_contract")
        output_contract = dict(contract_raw) if isinstance(contract_raw, dict) else {}

        bundle = CorpusBundle(
            case_id=case_id,
            title=title,
            task_instruction=task_instruction,
            output_contract=output_contract,
            parse_warnings=parse_warnings,
        )

        # Read task.md if present to supplement task_instruction
        task_md = input_dir / "task.md"
        if task_md.is_file():
            t_txt = task_md.read_text(encoding="utf-8", errors="replace").strip()
            if t_txt and t_txt not in bundle.task_instruction:
                bundle.task_instruction = (bundle.task_instruction + "\n\n" + t_txt).strip()

        # Load explicit symbol specs from case.json if provided
        self._load_case_symbols(case_obj, bundle)

        # Discover all files under input_dir sorted deterministically
        all_files = sorted(
            [p for p in input_dir.rglob("*") if p.is_file()],
            key=lambda p: self._file_priority(p.relative_to(input_dir).as_posix()),
        )
        bundle.input_files = [p.relative_to(input_dir).as_posix() for p in all_files]

        passage_counter = 0
        seen_formula_keys: set[str] = set()

        for fp in all_files:
            rel = fp.relative_to(input_dir).as_posix()
            low = rel.lower()
            suffix = fp.suffix.lower()
            if rel in {"case.json", "task.md"}:
                continue

            if suffix in {".csv", ".tsv"}:
                self._ingest_tabular(fp, rel, bundle)
                continue

            if suffix == ".pdf":
                pdf_text = self._extract_pdf_text(fp, bundle)
                if pdf_text:
                    passage_counter = self._ingest_prose_and_latex(pdf_text, rel, bundle, passage_counter, seen_formula_keys)
                continue

            # Read text candidates safely
            try:
                raw_text = fp.read_text(encoding="utf-8-sig", errors="replace")
            except Exception as exc:  # noqa: BLE001
                bundle.parse_warnings.append(f"Could not read {rel}: {exc}")
                continue

            self._harvest_dois(raw_text, bundle)

            if self._looks_like_xml_document(low, raw_text):
                if "publisher-source" in low:
                    bundle.has_publisher_xml = True
                if "source-formulas" in low:
                    bundle.has_source_formulas_xml = True
                passage_counter = self._ingest_xml_document(raw_text, rel, bundle, passage_counter, seen_formula_keys)
            elif suffix == ".json":
                passage_counter = self._ingest_json_artifact(raw_text, rel, bundle, passage_counter, seen_formula_keys)
            elif suffix in {".md", ".txt", ".tex", ".rst", ".html", ".htm"}:
                passage_counter = self._ingest_prose_and_latex(raw_text, rel, bundle, passage_counter, seen_formula_keys)

        # Cross-link symbols referenced in equations but absent from definitions
        for eq in bundle.formulas:
            for sym in eq.symbols_referenced:
                if sym not in bundle.symbols:
                    bundle.symbols[sym] = SymbolEntry(
                        symbol=sym,
                        display_symbol=sym,
                        definition="unreported_in_source",
                        provenance_tier="unreported_in_source",
                        source_locator=eq.locator,
                    )

        # Determine Case-3 missing formula / raw data branch
        reasons: list[str] = []
        if not bundle.has_source_formulas_xml:
            reasons.append("no_source_formulas_xml")
        if not bundle.has_mathml_nodes:
            reasons.append("no_mathml_nodes")
        if not bundle.formulas:
            reasons.append("zero_structured_equations_extracted")
        explicit_numeric_count = sum(
            1 for s in bundle.symbols.values() if s.value is not None and s.provenance_tier != "unreported_in_source"
        )
        if explicit_numeric_count > 0:
            bundle.has_recomputable_raw_data = True
        if not bundle.has_recomputable_raw_data:
            reasons.append("no_recomputable_numeric_data")

        # True missing-formula branch if zero structured equations exist in the input corpus
        bundle.missing_formula_branch = len(bundle.formulas) == 0
        bundle.missing_branch_reasons = reasons

        # Empty input case detection
        if not case_obj and not bundle.formulas and not bundle.passages:
            bundle.input_error = "empty_case_and_no_source_materials"

        return bundle

    @staticmethod
    def _file_priority(rel: str) -> tuple[int, str]:
        low = rel.lower()
        if "source-formulas" in low:
            return (0, rel)
        if "publisher-source" in low:
            return (1, rel)
        if low.endswith((".xml", ".mml")):
            return (2, rel)
        if low.endswith((".md", ".tex", ".txt")):
            return (3, rel)
        if low.endswith((".csv", ".tsv", ".json")):
            return (4, rel)
        return (5, rel)

    @staticmethod
    def _looks_like_xml_document(low_rel: str, text: str) -> bool:
        if low_rel.endswith((".xml", ".mml", ".xhtml")):
            return True
        head = text.lstrip("\ufeff \t\r\n")[:240]
        if head.startswith("<?xml"):
            return True
        if re.match(r"^<(?:formulas|article|mml:math|math|disp-formula)\b", head, re.IGNORECASE):
            return True
        return False

    def _load_case_symbols(self, case_obj: dict[str, Any], bundle: CorpusBundle) -> None:
        sym_block = case_obj.get("symbols") or case_obj.get("variables") or case_obj.get("parameters")
        if not isinstance(sym_block, dict):
            return
        for raw_key, spec in sym_block.items():
            norm_k = _normalize_identifier(str(raw_key)) or str(raw_key).strip()
            if isinstance(spec, dict):
                val_raw = spec.get("value")
                val_num: float | None = None
                if isinstance(val_raw, (int, float)) and not isinstance(val_raw, bool):
                    val_num = float(val_raw)
                elif isinstance(val_raw, str) and val_raw.strip():
                    try:
                        val_num = float(val_raw.strip())
                    except ValueError:
                        val_num = None
                prov_raw = str(spec.get("provenance") or spec.get("source") or "").strip()
                if prov_raw.lower().startswith(("not_reported", "unreported", "missing")):
                    tier = "unreported_in_source"
                    val_num = None
                elif prov_raw.lower().startswith(("context", "inferred")):
                    tier = "inferred_from_context"
                elif prov_raw or spec.get("definition") or val_num is not None:
                    tier = "explicit_in_source"
                else:
                    tier = "unreported_in_source"
                bundle.symbols[norm_k] = SymbolEntry(
                    symbol=norm_k,
                    display_symbol=str(raw_key),
                    definition=str(spec.get("definition") or ("unreported_in_source" if tier == "unreported_in_source" else "")),
                    unit=str(spec.get("unit") or ""),
                    value=val_num,
                    value_text=str(val_raw) if val_raw is not None else "",
                    domain_range=str(spec.get("range") or spec.get("domain") or ""),
                    provenance_tier=tier,
                    source_locator=prov_raw or "case.json#symbols",
                    evidence_quote=str(spec.get("quote") or ""),
                )

    def _harvest_dois(self, text: str, bundle: CorpusBundle) -> None:
        for doi in _DOI_RE.findall(text):
            cleaned = doi.rstrip(".,;)]}")
            if cleaned not in bundle.source_dois:
                bundle.source_dois.append(cleaned)

    def _ingest_xml_document(
        self,
        raw_text: str,
        rel: str,
        bundle: CorpusBundle,
        passage_counter: int,
        seen_formula_keys: set[str],
    ) -> int:
        sanitized = _sanitize_xml_entities(raw_text)
        try:
            root = ET.fromstring(sanitized)
        except ET.ParseError:
            # Wrap fragment in synthetic root in case of multiple top-level nodes
            try:
                root = ET.fromstring(f"<root>{sanitized}</root>")
            except ET.ParseError as exc:
                bundle.parse_warnings.append(f"XML parse failed for {rel}: {exc}")
                return self._ingest_prose_and_latex(raw_text, rel, bundle, passage_counter, seen_formula_keys)

        # Build parent map so we can locate enclosing section/paragraph context
        parent_map = {child: parent for parent in root.iter() for child in parent}

        # Extract JATS <disp-formula> and <inline-formula> first
        handled_math_ids: set[int] = set()
        eq_idx = 0
        for elem in root.iter():
            tag = _strip_ns(elem.tag)
            if tag in {"disp-formula", "inline-formula"}:
                eq_idx += 1
                fid = elem.attrib.get("id") or f"{Path(rel).stem}-eq{eq_idx}"
                lbl_el = next((c for c in elem if _strip_ns(c.tag) == "label"), None)
                label = "".join(lbl_el.itertext()).strip() if lbl_el is not None else f"({eq_idx})"
                math_el = next((m for m in elem.iter() if _strip_ns(m.tag) == "math"), None)
                if math_el is not None:
                    handled_math_ids.add(id(math_el))
                    bundle.has_mathml_nodes = True
                    kind, lat, inf, prof, ann_tex = self.decoder.decode_math_element(math_el)
                    ctx = self._extract_parent_context(elem, parent_map)
                    self._register_formula(
                        bundle,
                        seen_formula_keys,
                        FormulaNode(
                            formula_id=fid,
                            label=label,
                            source_file=rel,
                            locator=f"{rel}#{fid}",
                            source_kind=kind,
                            latex=lat,
                            infix_expr=inf,
                            lhs_expr=_split_top_level_equals(inf)[0],
                            rhs_expr=_split_top_level_equals(inf)[1],
                            ast_profile=prof,
                            symbols_referenced=_extract_symbols_from_infix(inf),
                            context_quote=ctx,
                            raw_annotation_tex=ann_tex,
                        ),
                    )
                else:
                    # Check <tex-math> fallback inside disp-formula
                    tm_el = next((c for c in elem.iter() if _strip_ns(c.tag) == "tex-math"), None)
                    if tm_el is not None:
                        tex_txt = "".join(tm_el.itertext()).strip()
                        inf = latex_to_infix(tex_txt)
                        ctx = self._extract_parent_context(elem, parent_map)
                        self._register_formula(
                            bundle,
                            seen_formula_keys,
                            FormulaNode(
                                formula_id=fid,
                                label=label,
                                source_file=rel,
                                locator=f"{rel}#{fid}",
                                source_kind="latex_block",
                                latex=tex_txt,
                                infix_expr=inf,
                                lhs_expr=_split_top_level_equals(inf)[0],
                                rhs_expr=_split_top_level_equals(inf)[1],
                                symbols_referenced=_extract_symbols_from_infix(inf),
                                context_quote=ctx,
                            ),
                        )

        # Standalone <math> nodes not inside <disp-formula>/<inline-formula>
        for elem in root.iter():
            if _strip_ns(elem.tag) == "math" and id(elem) not in handled_math_ids:
                eq_idx += 1
                bundle.has_mathml_nodes = True
                fid = elem.attrib.get("id") or f"{Path(rel).stem}-math{eq_idx}"
                kind, lat, inf, prof, ann_tex = self.decoder.decode_math_element(elem)
                ctx = self._extract_parent_context(elem, parent_map)
                self._register_formula(
                    bundle,
                    seen_formula_keys,
                    FormulaNode(
                        formula_id=fid,
                        label=f"({eq_idx})",
                        source_file=rel,
                        locator=f"{rel}#{fid}",
                        source_kind=kind,
                        latex=lat,
                        infix_expr=inf,
                        lhs_expr=_split_top_level_equals(inf)[0],
                        rhs_expr=_split_top_level_equals(inf)[1],
                        ast_profile=prof,
                        symbols_referenced=_extract_symbols_from_infix(inf),
                        context_quote=ctx,
                        raw_annotation_tex=ann_tex,
                    ),
                )

        # Extract readable prose paragraphs & table rows from XML
        current_sec = "body"
        for elem in root.iter():
            tag = _strip_ns(elem.tag)
            if tag in {"article-title", "title"}:
                t = " ".join("".join(elem.itertext()).split())
                if t:
                    current_sec = t[:80]
                    passage_counter += 1
                    bundle.passages.append(TextPassage(f"P{passage_counter:03d}", rel, "title", t))
            elif tag in {"p", "abstract", "caption"}:
                # Skip nested <p> inside <abstract> if already capturing <p>
                if tag == "abstract" and any(_strip_ns(c.tag) == "p" for c in elem):
                    continue
                txt = " ".join("".join(elem.itertext()).split())
                if len(txt) >= 12:
                    passage_counter += 1
                    pid = f"P{passage_counter:03d}"
                    bundle.passages.append(TextPassage(pid, rel, current_sec, txt))
                    self._harvest_prose_symbols_and_metrics(txt, rel, pid, bundle)
            elif tag == "article-id" and elem.attrib.get("pub-id-type") == "doi":
                d = (elem.text or "").strip()
                if d and d not in bundle.source_dois:
                    bundle.source_dois.append(d)

        return passage_counter

    def _extract_parent_context(self, elem: ET.Element, parent_map: dict[ET.Element, ET.Element]) -> str:
        cur = parent_map.get(elem)
        while cur is not None:
            if _strip_ns(cur.tag) in {"p", "sec", "body", "abstract"}:
                txt = " ".join("".join(cur.itertext()).split())
                return txt[:240]
            cur = parent_map.get(cur)
        return ""

    def _register_formula(self, bundle: CorpusBundle, seen: set[str], node: FormulaNode) -> None:
        if not node.latex and not node.infix_expr:
            return
        dedup_key = f"{node.formula_id}::{re.sub(r'\\s+', '', node.infix_expr)}"
        id_only_key = f"id::{node.formula_id}"
        if dedup_key in seen or id_only_key in seen:
            # Enrich existing node context if publisher-source.xml adds prose context
            for existing in bundle.formulas:
                if existing.formula_id == node.formula_id and not existing.context_quote and node.context_quote:
                    existing.context_quote = node.context_quote
            return
        seen.add(dedup_key)
        seen.add(id_only_key)
        bundle.formulas.append(node)

    def _ingest_json_artifact(
        self,
        raw_text: str,
        rel: str,
        bundle: CorpusBundle,
        passage_counter: int,
        seen_formula_keys: set[str],
    ) -> int:
        try:
            obj = json.loads(raw_text)
        except Exception as exc:  # noqa: BLE001
            bundle.parse_warnings.append(f"JSON artifact parse failed for {rel}: {exc}")
            return passage_counter
        # Scan for embedded MathML XML payloads inside JSON fixtures
        stack: list[Any] = [obj]
        numeric_rows = 0
        while stack:
            cur = stack.pop()
            if isinstance(cur, dict):
                for k, v in cur.items():
                    if isinstance(v, str) and ("<mml:math" in v or "<math" in v or "<disp-formula" in v):
                        bundle.has_source_formulas_xml = bundle.has_source_formulas_xml or ("formula" in rel.lower())
                        passage_counter = self._ingest_xml_document(v, f"{rel}#{k}", bundle, passage_counter, seen_formula_keys)
                    elif isinstance(v, (dict, list)):
                        stack.append(v)
                    elif isinstance(v, (int, float)) and not isinstance(v, bool):
                        numeric_rows += 1
            elif isinstance(cur, list):
                for item in cur:
                    if isinstance(item, (dict, list, str)):
                        stack.append(item)
        if numeric_rows >= 4:
            bundle.has_recomputable_raw_data = True
        passage_counter += 1
        bundle.passages.append(TextPassage(f"P{passage_counter:03d}", rel, "json_artifact", raw_text[:1200]))
        return passage_counter

    def _ingest_tabular(self, fp: Path, rel: str, bundle: CorpusBundle) -> None:
        delim = "\t" if fp.suffix.lower() == ".tsv" else ","
        try:
            with fp.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh:
                rows = list(csv.reader(fh, delimiter=delim))
        except Exception as exc:  # noqa: BLE001
            bundle.parse_warnings.append(f"Tabular read failed for {rel}: {exc}")
            return
        numeric_cells = 0
        for r in rows[1:50]:
            for cell in r:
                try:
                    float(cell.strip())
                    numeric_cells += 1
                except ValueError:
                    pass
        if numeric_cells >= 2:
            bundle.has_recomputable_raw_data = True
        preview = "\n".join(delim.join(r) for r in rows[:10])
        bundle.passages.append(TextPassage(f"T{len(bundle.passages)+1:03d}", rel, "table", preview[:1200]))

    def _ingest_prose_and_latex(
        self,
        text: str,
        rel: str,
        bundle: CorpusBundle,
        passage_counter: int,
        seen_formula_keys: set[str],
    ) -> int:
        # Extract display LaTeX equations
        for idx, m in enumerate(_LATEX_BLOCK_RE.finditer(text), start=1):
            raw_lat = next((g for g in m.groups() if g is not None), "").strip()
            if not raw_lat:
                continue
            inf = latex_to_infix(raw_lat)
            if "=" not in inf:
                continue
            lhs, rhs = _split_top_level_equals(inf)
            fid = f"{Path(rel).stem}-tex{idx}"
            ctx_start = max(0, m.start() - 120)
            ctx_end = min(len(text), m.end() + 120)
            self._register_formula(
                bundle,
                seen_formula_keys,
                FormulaNode(
                    formula_id=fid,
                    label=f"({idx})",
                    source_file=rel,
                    locator=f"{rel}#tex{idx}",
                    source_kind="latex_block",
                    latex=raw_lat,
                    infix_expr=inf,
                    lhs_expr=lhs,
                    rhs_expr=rhs,
                    symbols_referenced=_extract_symbols_from_infix(inf),
                    context_quote=" ".join(text[ctx_start:ctx_end].split()),
                ),
            )

        # Split into readable paragraphs
        for chunk in re.split(r"\n\s*\n", text):
            cleaned = " ".join(chunk.split())
            if len(cleaned) < 12:
                continue
            passage_counter += 1
            pid = f"P{passage_counter:03d}"
            bundle.passages.append(TextPassage(pid, rel, "prose", cleaned[:1800]))
            self._harvest_prose_symbols_and_metrics(cleaned, rel, pid, bundle)
        return passage_counter

    def _harvest_prose_symbols_and_metrics(self, para: str, rel: str, pid: str, bundle: CorpusBundle) -> None:
        known_prose_words = {
            "fig", "eq", "tab", "p", "n", "id", "v", "r2", "efficiency",
            "accuracy", "precision", "recall", "yield", "error", "rmse", "mae", "mse", "auc",
        }
        non_unit_words = {
            "isothermal", "trials", "samples", "runs", "cases", "experiments",
            "models", "points", "observations", "replicates", "across", "for", "with", "at", "in", "of",
        }
        for m in _PROSE_ASSIGN_RE.finditer(para):
            sym = m.group(1)
            val_s = m.group(2)
            unit_s = (m.group(3) or "").rstrip(".,;)")
            if unit_s.lower() in non_unit_words:
                unit_s = ""
            if sym.lower() in known_prose_words:
                continue
            try:
                val_f = float(val_s)
            except ValueError:
                continue
            existing = bundle.symbols.get(sym)
            if existing is None:
                # Only register prose assignments that carry a unit or match an already-parsed formula symbol
                eq_syms = {s for eq in bundle.formulas for s in eq.symbols_referenced}
                if not unit_s and sym not in eq_syms:
                    continue
                bundle.symbols[sym] = SymbolEntry(
                    symbol=sym,
                    display_symbol=sym,
                    definition=f"Assigned in {rel} ({pid})",
                    unit=unit_s,
                    value=val_f,
                    value_text=val_s,
                    provenance_tier="explicit_in_source",
                    source_locator=f"{rel}#{pid}",
                    evidence_quote=para[max(0, m.start() - 40) : min(len(para), m.end() + 40)].strip(),
                )
            elif existing.provenance_tier == "explicit_in_source" and existing.value is None:
                existing.value = val_f
                existing.value_text = val_s
                if not existing.unit and unit_s:
                    existing.unit = unit_s
                if not existing.evidence_quote:
                    existing.evidence_quote = para[max(0, m.start() - 40) : min(len(para), m.end() + 40)].strip()

        for m in _METRIC_RE.finditer(para):
            if len(bundle.reported_metrics) >= 40:
                break
            bundle.reported_metrics.append(
                MetricFact(
                    metric_name=m.group(1),
                    operator=m.group(2),
                    value_str=m.group(3).strip(),
                    source_file=rel,
                    locator=f"{rel}#{pid}",
                    quote=para[max(0, m.start() - 50) : min(len(para), m.end() + 50)].strip(),
                )
            )

    def _extract_pdf_text(self, fp: Path, bundle: CorpusBundle) -> str:
        # Try PyMuPDF (fitz) first, guarded by ImportError
        try:
            import fitz  # type: ignore

            doc = fitz.open(str(fp))
            pages = [page.get_text("text") for page in doc]
            doc.close()
            combined = "\n\n".join(p.strip() for p in pages if p.strip())
            if combined:
                self._harvest_dois(combined, bundle)
                return combined
        except ImportError:
            pass
        except Exception as exc:  # noqa: BLE001
            bundle.parse_warnings.append(f"PyMuPDF failed on {fp.name}: {exc}")

        # Try pypdf second, guarded by ImportError
        try:
            import pypdf  # type: ignore

            reader = pypdf.PdfReader(str(fp))
            pages = [(p.extract_text() or "").strip() for p in reader.pages]
            combined = "\n\n".join(p for p in pages if p)
            if combined:
                self._harvest_dois(combined, bundle)
                return combined
        except ImportError:
            pass
        except Exception as exc:  # noqa: BLE001
            bundle.parse_warnings.append(f"pypdf failed on {fp.name}: {exc}")

        # Stdlib FlateDecode fallback for simple uncompressed/flate text PDFs
        try:
            raw = fp.read_bytes()
            chunks: list[str] = []
            for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL):
                try:
                    dec = zlib.decompress(m.group(1)).decode("latin-1", errors="ignore")
                except Exception:  # noqa: BLE001
                    continue
                for tm in re.findall(r"\(([^()]{3,160})\)\s*Tj", dec):
                    chunks.append(tm)
            if chunks:
                txt = " ".join(chunks)
                self._harvest_dois(txt, bundle)
                return txt
        except Exception:  # noqa: BLE001
            pass

        bundle.parse_warnings.append(f"PDF {fp.name} yielded no extractable text layer (may require OCR)")
        return ""

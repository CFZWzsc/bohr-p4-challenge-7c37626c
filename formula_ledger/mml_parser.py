"""Lossless W3C MathML 4.0, publisher XML, LaTeX, Markdown, and PDF formula harvester.

Uses Python standard library `xml.etree.ElementTree` by default, with guarded optional
fallbacks (`lxml`, `fitz`, `pypdf`) wrapped safely in `try ... except ImportError:`.
"""
from __future__ import annotations

import csv
import json
import re
import subprocess
import xml.etree.ElementTree as ET
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    import lxml.etree as _lxml_et  # type: ignore
except ImportError:
    _lxml_et = None

try:
    import fitz as _fitz  # type: ignore
except ImportError:
    _fitz = None

try:
    import pypdf as _pypdf  # type: ignore
except ImportError:
    _pypdf = None


UNICODE_GREEK_TO_LATEX: dict[str, str] = {
    "\u03b1": r"\alpha",
    "\u03b2": r"\beta",
    "\u03b3": r"\gamma",
    "\u03b4": r"\delta",
    "\u03b5": r"\epsilon",
    "\u03f5": r"\varepsilon",
    "\u03b6": r"\zeta",
    "\u03b7": r"\eta",
    "\u03b8": r"\theta",
    "\u03b9": r"\iota",
    "\u03ba": r"\kappa",
    "\u03bb": r"\lambda",
    "\u03bc": r"\mu",
    "\u00b5": r"\mu",
    "\u03bd": r"\nu",
    "\u03be": r"\xi",
    "\u03c0": r"\pi",
    "\u03c1": r"\rho",
    "\u03c3": r"\sigma",
    "\u03c4": r"\tau",
    "\u03c5": r"\upsilon",
    "\u03c6": r"\phi",
    "\u03d5": r"\varphi",
    "\u03c7": r"\chi",
    "\u03c8": r"\psi",
    "\u03c9": r"\omega",
    "\u0393": r"\Gamma",
    "\u0394": r"\Delta",
    "\u0398": r"\Theta",
    "\u039b": r"\Lambda",
    "\u039e": r"\Xi",
    "\u03a0": r"\Pi",
    "\u03a3": r"\Sigma",
    "\u03a6": r"\Phi",
    "\u03a8": r"\Psi",
    "\u03a9": r"\Omega",
    "\u2202": r"\partial",
    "\u2207": r"\nabla",
    "\u221e": r"\infty",
    "\u00b1": r"\pm",
    "\u2213": r"\mp",
    "\u00d7": r"\times",
    "\u00b7": r"\cdot",
    "\u22c5": r"\cdot",
    "\u2212": "-",
    "\u2264": r"\le",
    "\u2265": r"\ge",
    "\u2260": r"\ne",
    "\u2248": r"\approx",
    "\u221d": r"\propto",
    "\u222b": r"\int",
    "\u2211": r"\sum",
    "\u220f": r"\prod",
}

UNICODE_TO_ASCII_ID: dict[str, str] = {
    "\u03b1": "alpha",
    "\u03b2": "beta",
    "\u03b3": "gamma",
    "\u03b4": "delta",
    "\u03b5": "epsilon",
    "\u03f5": "epsilon",
    "\u03b6": "zeta",
    "\u03b7": "eta",
    "\u03b8": "theta",
    "\u03b9": "iota",
    "\u03ba": "kappa",
    "\u03bb": "lambda",
    "\u03bc": "mu",
    "\u00b5": "mu",
    "\u03bd": "nu",
    "\u03be": "xi",
    "\u03c0": "pi",
    "\u03c1": "rho",
    "\u03c3": "sigma",
    "\u03c4": "tau",
    "\u03c5": "upsilon",
    "\u03c6": "phi",
    "\u03d5": "phi",
    "\u03c7": "chi",
    "\u03c8": "psi",
    "\u03c9": "omega",
    "\u0393": "Gamma",
    "\u0394": "Delta",
    "\u0398": "Theta",
    "\u039b": "Lambda",
    "\u039e": "Xi",
    "\u03a0": "Pi",
    "\u03a3": "Sigma",
    "\u03a6": "Phi",
    "\u03a8": "Psi",
    "\u03a9": "Omega",
    "\u2020": "dag",
    "\u2021": "ddag",
}

KNOWN_MATH_FUNCS: frozenset[str] = frozenset(
    {
        "exp",
        "ln",
        "log",
        "log10",
        "log2",
        "sin",
        "cos",
        "tan",
        "sinh",
        "cosh",
        "tanh",
        "asin",
        "acos",
        "atan",
        "sqrt",
        "abs",
        "erf",
        "erfc",
        "min",
        "max",
        "lim",
        "det",
        "tr",
    }
)


@dataclass(frozen=True)
class ParagraphRecord:
    paragraph_id: str
    source_rel: str
    section: str
    text: str


@dataclass
class FormulaNode:
    formula_id: str
    label: str
    source_rel: str
    locator: str
    representation: str
    latex_canonical: str
    expr_canonical: str
    annotation_tex: str = ""
    symbols: list[str] = field(default_factory=list)
    structure_flags: dict[str, Any] = field(default_factory=dict)
    context_excerpt: str = ""
    all_locators: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "formula_id": self.formula_id,
            "label": self.label,
            "source_file": self.source_rel,
            "locator": self.locator,
            "all_locators": self.all_locators or [self.locator],
            "representation": self.representation,
            "latex": self.latex_canonical,
            "annotation_tex": self.annotation_tex,
            "expr": self.expr_canonical,
            "symbols": self.symbols,
            "structure_flags": self.structure_flags,
            "context_excerpt": self.context_excerpt[:400],
            "warnings": self.warnings,
        }


@dataclass
class CorpusBundle:
    case_id: str
    case_payload: dict[str, Any]
    task_text: str
    files_inventoried: list[dict[str, Any]]
    files_unreadable: list[dict[str, str]]
    paragraphs: list[ParagraphRecord]
    formulas: list[FormulaNode]
    raw_numeric_tables: list[dict[str, Any]]
    has_publisher_xml: bool
    has_source_formulas_xml: bool
    source_texts_by_rel: dict[str, str]


def _local_tag(tag: Any) -> str:
    s = str(tag or "")
    return s.rsplit("}", 1)[-1].lower() if "}" in s else s.lower()


def _collapse_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _atom_to_latex(token: str) -> str:
    tok = _collapse_ws(token)
    if not tok:
        return ""
    out: list[str] = []
    for ch in tok:
        if ch in UNICODE_GREEK_TO_LATEX:
            out.append(UNICODE_GREEK_TO_LATEX[ch])
        else:
            out.append(ch)
    rendered = "".join(out)
    if rendered in KNOWN_MATH_FUNCS:
        return "\\" + rendered
    return rendered


def _atom_to_expr(token: str) -> str:
    tok = _collapse_ws(token)
    if not tok:
        return ""
    if tok in {"\u2212", "\u2013", "\u2014"}:
        return "-"
    if tok in {"\u00d7", "\u00b7", "\u22c5"}:
        return "*"
    if tok in {"\u00f7"}:
        return "/"
    if tok in {"\u2264"}:
        return "<="
    if tok in {"\u2265"}:
        return ">="
    if tok in {"\u2260"}:
        return "!="
    if tok in {"\u2248"}:
        return "="
    mapped = "".join(UNICODE_TO_ASCII_ID.get(ch, ch) for ch in tok)
    mapped = re.sub(r"[^A-Za-z0-9_.\+\-\*/\(\)=<>,!^]", "", mapped)
    return mapped


class MathMLTreeConverter:
    """Lossless Presentation & Content MathML 4.0 tree walker using structural match/case."""

    def __init__(self) -> None:
        self.flags: dict[str, Any] = {
            "has_fraction": False,
            "has_subscript": False,
            "has_superscript": False,
            "has_radical": False,
            "has_matrix_or_table": False,
            "has_piecewise": False,
            "has_operator_bound": False,
            "has_content_mathml": False,
            "has_semantics_wrapper": False,
            "max_depth": 0,
        }
        self.symbols: list[str] = []
        self.annotation_tex: str = ""

    def _record_sym(self, name: str) -> None:
        clean = re.sub(r"[^A-Za-z0-9_]", "", name)
        if not clean or clean[0].isdigit():
            return
        if clean.lower() in KNOWN_MATH_FUNCS or clean in {"pi", "e", "i", "d"}:
            return
        if clean not in self.symbols:
            self.symbols.append(clean)

    def convert(self, elem: ET.Element) -> tuple[str, str]:
        latex, expr = self._walk(elem, depth=0)
        return _collapse_ws(latex), _collapse_ws(self._insert_implicit_mul(expr))

    def _join_row(self, children: list[ET.Element], depth: int) -> tuple[str, str]:
        l_parts: list[str] = []
        e_parts: list[str] = []
        i = 0
        while i < len(children):
            ch = children[i]
            ctag = _local_tag(ch.tag)
            cl, ce = self._walk(ch, depth + 1)
            # Detect function call followed by parenthesized group or argument: e.g. <mi>exp</mi><mrow>(...)</mrow>
            if ctag == "mi" and ce in KNOWN_MATH_FUNCS and i + 1 < len(children):
                nl, ne = self._walk(children[i + 1], depth + 1)
                l_parts.append(f"{cl}({nl})" if not nl.startswith(("(", r"\left(")) else f"{cl}{nl}")
                inner_e = ne[1:-1] if (ne.startswith("(") and ne.endswith(")")) else ne
                e_parts.append(f"{ce}({inner_e})")
                i += 2
                continue
            if cl:
                l_parts.append(cl)
            if ce:
                e_parts.append(ce)
            i += 1
        return " ".join(l_parts), " ".join(e_parts)

    def _walk(self, node: ET.Element, depth: int) -> tuple[str, str]:
        if depth > self.flags["max_depth"]:
            self.flags["max_depth"] = depth
        tag = _local_tag(node.tag)
        kids = list(node)
        raw_txt = _collapse_ws("".join(node.itertext())) if not kids else _collapse_ws(node.text or "")

        match tag:
            case "math" | "mrow" | "mstyle" | "mpadded" | "mphantom" | "menclose":
                return self._join_row(kids, depth)

            case "semantics":
                self.flags["has_semantics_wrapper"] = True
                primary_l, primary_e = ("", "")
                content_l, content_e = ("", "")
                for k in kids:
                    kt = _local_tag(k.tag)
                    if kt == "annotation":
                        enc = (k.attrib.get("encoding") or "").lower()
                        txt = _collapse_ws("".join(k.itertext()))
                        if txt and ("tex" in enc or "latex" in enc or not self.annotation_tex):
                            self.annotation_tex = txt
                    elif kt == "annotation-xml":
                        self.flags["has_content_mathml"] = True
                        if list(k):
                            content_l, content_e = self._walk(list(k)[0], depth + 1)
                    elif not primary_l:
                        primary_l, primary_e = self._walk(k, depth + 1)
                return (primary_l or content_l), (primary_e or content_e)

            case "mi":
                l_tok = _atom_to_latex(raw_txt)
                e_tok = _atom_to_expr(raw_txt)
                if e_tok:
                    self._record_sym(e_tok)
                return l_tok, e_tok

            case "mn":
                num = raw_txt.replace("\u2212", "-")
                return num, num

            case "mo":
                op_l = _atom_to_latex(raw_txt)
                op_e = _atom_to_expr(raw_txt)
                if raw_txt in {"\u222b", "\u2211", "\u220f"}:
                    self.flags["has_operator_bound"] = True
                return op_l, op_e

            case "mtext":
                safe = raw_txt.replace("{", r"\{").replace("}", r"\}")
                return (f"\\text{{{safe}}}" if safe else ""), ""

            case "mspace":
                return "", ""

            case "mfrac":
                self.flags["has_fraction"] = True
                if len(kids) >= 2:
                    nl, ne = self._walk(kids[0], depth + 1)
                    dl, de = self._walk(kids[1], depth + 1)
                    return f"\\frac{{{nl}}}{{{dl}}}", f"(({ne})/({de}))"
                return self._join_row(kids, depth)

            case "msqrt":
                self.flags["has_radical"] = True
                il, ie = self._join_row(kids, depth)
                return f"\\sqrt{{{il}}}", f"sqrt({ie})"

            case "mroot":
                self.flags["has_radical"] = True
                if len(kids) >= 2:
                    bl, be = self._walk(kids[0], depth + 1)
                    rl, re_ = self._walk(kids[1], depth + 1)
                    return f"\\sqrt[{rl}]{{{bl}}}", f"(({be})**(1/({re_})))"
                return self._join_row(kids, depth)

            case "msub":
                self.flags["has_subscript"] = True
                if len(kids) >= 2:
                    snap = list(self.symbols)
                    bl, be = self._walk(kids[0], depth + 1)
                    sl, se = self._walk(kids[1], depth + 1)
                    # Compound identifier like D_s, k_B, E_a, r_h
                    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", be) and re.fullmatch(r"[A-Za-z0-9_]+", se):
                        self.symbols = snap
                        comb = f"{be}_{se}"
                        self._record_sym(comb)
                        return f"{bl}_{{{sl}}}", comb
                    return f"{bl}_{{{sl}}}", f"{be}_{se}" if se else be
                return self._join_row(kids, depth)

            case "msup":
                self.flags["has_superscript"] = True
                if len(kids) >= 2:
                    bl, be = self._walk(kids[0], depth + 1)
                    pl, pe = self._walk(kids[1], depth + 1)
                    if be == "e" or bl == "e":
                        return f"e^{{{pl}}}", f"exp({pe})"
                    if pl in {r"\dagger", r"\ddagger", "*"} or pe in {"dag", "ddag"}:
                        comb = f"{be}_{pe or 'star'}"
                        self._record_sym(comb)
                        return f"{bl}^{{{pl}}}", comb
                    return f"{bl}^{{{pl}}}", f"(({be})**({pe}))"
                return self._join_row(kids, depth)

            case "msubsup":
                self.flags["has_subscript"] = True
                self.flags["has_superscript"] = True
                if len(kids) >= 3:
                    snap = list(self.symbols)
                    bl, be = self._walk(kids[0], depth + 1)
                    sl, se = self._walk(kids[1], depth + 1)
                    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", be) and re.fullmatch(r"[A-Za-z0-9_]+", se):
                        self.symbols = snap
                        comb = f"{be}_{se}"
                        self._record_sym(comb)
                        pl, pe = self._walk(kids[2], depth + 1)
                        return f"{bl}_{{{sl}}}^{{{pl}}}", f"(({comb})**({pe}))"
                    pl, pe = self._walk(kids[2], depth + 1)
                    return f"{bl}_{{{sl}}}^{{{pl}}}", f"(({be}_{se})**({pe}))"
                return self._join_row(kids, depth)

            case "mover" | "munder" | "munderover":
                self.flags["has_operator_bound"] = True
                if tag == "mover" and len(kids) >= 2:
                    bl, be = self._walk(kids[0], depth + 1)
                    ol, _ = self._walk(kids[1], depth + 1)
                    if ol in {"¯", "-", r"\bar"}:
                        return f"\\bar{{{bl}}}", f"{be}_bar"
                    if ol in {"^", "ˆ"}:
                        return f"\\hat{{{bl}}}", f"{be}_hat"
                    if ol in {"→", r"\rightarrow"}:
                        return f"\\vec{{{bl}}}", be
                    return f"\\overset{{{ol}}}{{{bl}}}", be
                if tag == "munder" and len(kids) >= 2:
                    bl, be = self._walk(kids[0], depth + 1)
                    ul, _ = self._walk(kids[1], depth + 1)
                    return f"{bl}_{{{ul}}}", be
                if len(kids) >= 3:
                    bl, be = self._walk(kids[0], depth + 1)
                    ul, _ = self._walk(kids[1], depth + 1)
                    ol, _ = self._walk(kids[2], depth + 1)
                    return f"{bl}_{{{ul}}}^{{{ol}}}", be
                return self._join_row(kids, depth)

            case "mfenced":
                op_open = node.attrib.get("open", "(")
                op_close = node.attrib.get("close", ")")
                seps = node.attrib.get("separators", ",")
                items_l, items_e = [], []
                for k in kids:
                    kl, ke = self._walk(k, depth + 1)
                    items_l.append(kl)
                    items_e.append(ke)
                sep_ch = seps[0] if seps else ","
                if op_open == "{" and op_close == "":
                    self.flags["has_piecewise"] = True
                return (
                    f"\\left{op_open} {(sep_ch + ' ').join(items_l)} \\right{op_close or '.'}",
                    f"({', '.join(items_e)})",
                )

            case "mtable":
                self.flags["has_matrix_or_table"] = True
                rows_l: list[str] = []
                rows_e: list[str] = []
                for tr in kids:
                    cells = [self._walk(td, depth + 2) for td in list(tr)]
                    rows_l.append(" & ".join(c[0] for c in cells))
                    rows_e.append("[" + ", ".join(c[1] for c in cells if c[1]) + "]")
                return "\\begin{matrix} " + " \\\\ ".join(rows_l) + " \\end{matrix}", "[" + "; ".join(rows_e) + "]"

            case "mtr" | "mtd":
                return self._join_row(kids, depth)

            # Content MathML 4.0 subset
            case "apply":
                self.flags["has_content_mathml"] = True
                if not kids:
                    return "", ""
                op_tag = _local_tag(kids[0].tag)
                args = [self._walk(a, depth + 1) for a in kids[1:]]
                match op_tag:
                    case "eq" if len(args) >= 2:
                        return f"{args[0][0]} = {args[1][0]}", f"{args[0][1]} = {args[1][1]}"
                    case "plus":
                        return " + ".join(a[0] for a in args), "(" + " + ".join(a[1] for a in args) + ")"
                    case "minus" if len(args) == 1:
                        return f"-{args[0][0]}", f"(-({args[0][1]}))"
                    case "minus" if len(args) >= 2:
                        return f"{args[0][0]} - {args[1][0]}", f"(({args[0][1]}) - ({args[1][1]}))"
                    case "times":
                        return " \\cdot ".join(a[0] for a in args), "(" + " * ".join(a[1] for a in args) + ")"
                    case "divide" if len(args) >= 2:
                        self.flags["has_fraction"] = True
                        return f"\\frac{{{args[0][0]}}}{{{args[1][0]}}}", f"(({args[0][1]})/({args[1][1]}))"
                    case "power" if len(args) >= 2:
                        self.flags["has_superscript"] = True
                        return f"{args[0][0]}^{{{args[1][0]}}}", f"(({args[0][1]})**({args[1][1]}))"
                    case "exp" | "ln" | "log" | "sin" | "cos" | "tan" | "sqrt" if args:
                        return f"\\{op_tag}({args[0][0]})", f"{op_tag}({args[0][1]})"
                    case _:
                        return f"{op_tag}(" + ", ".join(a[0] for a in args) + ")", f"{op_tag}(" + ", ".join(a[1] for a in args) + ")"

            case "ci":
                l_tok = _atom_to_latex(raw_txt)
                e_tok = _atom_to_expr(raw_txt)
                if e_tok:
                    self._record_sym(e_tok)
                return l_tok, e_tok

            case "cn":
                return raw_txt, raw_txt

            case _:
                if kids:
                    return self._join_row(kids, depth)
                return _atom_to_latex(raw_txt), _atom_to_expr(raw_txt)

    @staticmethod
    def _insert_implicit_mul(expr: str) -> str:
        """Convert whitespace-separated adjacent operands like '6 pi eta r_h' into '6 * pi * eta * r_h'."""
        if not expr:
            return ""
        tokens = re.findall(r"\*\*|<=|>=|!=|==|[A-Za-z_][A-Za-z0-9_]*|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|[()=+\-*/,]", expr)
        if not tokens:
            return expr
        rebuilt: list[str] = []
        for idx, tok in enumerate(tokens):
            if idx > 0:
                prev = tokens[idx - 1]
                prev_is_val = bool(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|\)", prev))
                curr_is_val = bool(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|\(", tok))
                is_func_call = (prev in KNOWN_MATH_FUNCS) and (tok == "(")
                if prev_is_val and curr_is_val and not is_func_call:
                    rebuilt.append("*")
            rebuilt.append(tok)
        return " ".join(rebuilt)


def _parse_xml_root(raw_text: str) -> ET.Element | None:
    try:
        return ET.fromstring(raw_text)
    except ET.ParseError:
        pass
    if _lxml_et is not None:
        try:
            parser = _lxml_et.XMLParser(recover=True)
            lxml_root = _lxml_et.fromstring(raw_text.encode("utf-8", errors="ignore"), parser=parser)
            return ET.fromstring(_lxml_et.tostring(lxml_root, encoding="unicode"))
        except Exception:
            return None
    # Last-resort fragment wrap for loose <math> snippets inside .txt files
    try:
        return ET.fromstring(f"<fragment>{raw_text}</fragment>")
    except ET.ParseError:
        return None


def _latex_to_simple_expr(tex: str) -> tuple[str, list[str]]:
    """Lightweight LaTeX -> algebraic expression normalizer for non-MathML fallback equations."""
    s = tex.strip()
    s = re.sub(r"\\left|\\right|\\displaystyle|\\,|\\;|\\!|\\quad|\\qquad", "", s)
    s = re.sub(r"\\text\{([^}]*)\}", r"\1", s)
    s = re.sub(r"\\mathrm\{([^}]*)\}", r"\1", s)
    # Iteratively unfold \frac{a}{b}
    frac_re = re.compile(r"\\d?frac\{([^{}]+)\}\{([^{}]+)\}")
    for _ in range(8):
        nxt = frac_re.sub(r"((\1)/(\2))", s)
        if nxt == s:
            break
        s = nxt
    sqrt_re = re.compile(r"\\sqrt\{([^{}]+)\}")
    for _ in range(4):
        nxt = sqrt_re.sub(r"sqrt(\1)", s)
        if nxt == s:
            break
        s = nxt
    # Normalize Greek macros and operators
    s = s.replace(r"\cdot", "*").replace(r"\times", "*").replace(r"\pm", "+")
    s = re.sub(r"\\(alpha|beta|gamma|delta|epsilon|varepsilon|zeta|eta|theta|kappa|lambda|mu|nu|xi|pi|rho|sigma|tau|phi|varphi|chi|psi|omega|Gamma|Delta|Theta|Lambda|Pi|Sigma|Phi|Psi|Omega)\b", r"\1", s)
    s = re.sub(r"\\(exp|ln|log|sin|cos|tan|sinh|cosh|tanh|erf|erfc)\b", r"\1", s)
    # Subscripts x_{ab} -> x_ab
    s = re.sub(r"([A-Za-z][A-Za-z0-9]*)_\{([A-Za-z0-9_]+)\}", r"\1_\2", s)
    # Exponents x^{2} -> (x)**(2)
    s = re.sub(r"([A-Za-z0-9_\)]+)\^\{([^{}]+)\}", r"((\1)**(\2))", s)
    s = re.sub(r"([A-Za-z0-9_\)]+)\^([A-Za-z0-9_]+)", r"((\1)**(\2))", s)
    s = s.replace("{", "(").replace("}", ")")
    expr = MathMLTreeConverter._insert_implicit_mul(s)
    syms: list[str] = []
    for tok in re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", expr):
        if tok.lower() in KNOWN_MATH_FUNCS or tok in {"pi", "e", "i", "d"}:
            continue
        if tok not in syms:
            syms.append(tok)
    return expr, syms


def _extract_formulas_from_xml(
    raw_text: str,
    rel_path: str,
    formula_index: dict[str, FormulaNode],
    paragraphs: list[ParagraphRecord],
) -> None:
    root = _parse_xml_root(raw_text)
    if root is None:
        return

    # 1. Extract structured prose paragraphs & table captions for verbatim citation anchoring
    sec_title = "document"
    p_counter = len(paragraphs)
    for elem in root.iter():
        t = _local_tag(elem.tag)
        if t == "title":
            cand = _collapse_ws("".join(elem.itertext()))
            if cand:
                sec_title = cand[:90]
        elif t in {"p", "abstract", "caption", "article-title"}:
            txt = _collapse_ws("".join(elem.itertext()))
            if len(txt) >= 12:
                p_counter += 1
                paragraphs.append(
                    ParagraphRecord(
                        paragraph_id=f"P{p_counter:03d}",
                        source_rel=rel_path,
                        section=sec_title,
                        text=txt,
                    )
                )

    # 2. Extract formula containers (<disp-formula>, <inline-formula>, <formula>, <equation>)
    seen_math_ids: set[int] = set()
    seq_no = len(formula_index)

    def _register_formula(container: ET.Element, kind_hint: str) -> None:
        nonlocal seq_no
        math_elem = None
        tex_elem = None
        label_txt = container.attrib.get("label", "").strip()
        for sub in container.iter():
            st = _local_tag(sub.tag)
            if st == "math" and math_elem is None:
                math_elem = sub
                seen_math_ids.add(id(sub))
            elif st == "tex-math" and tex_elem is None:
                tex_elem = sub
            elif st == "label" and not label_txt:
                label_txt = _collapse_ws("".join(sub.itertext()))

        fid = (
            container.attrib.get("id")
            or container.attrib.get("{http://www.w3.org/XML/1998/namespace}id")
            or container.attrib.get("source_id")
            or container.attrib.get("formula-id")
            or ""
        ).strip()
        if not fid:
            seq_no += 1
            fid = f"eq-{seq_no:02d}"

        tex_raw = _collapse_ws("".join(tex_elem.itertext())) if tex_elem is not None else ""
        if math_elem is not None:
            conv = MathMLTreeConverter()
            ltx, expr = conv.convert(math_elem)
            ann = conv.annotation_tex or tex_raw
            rep = "mathml_semantics" if conv.flags["has_semantics_wrapper"] else (
                "mathml_content" if conv.flags["has_content_mathml"] else "mathml_presentation"
            )
            if ann and not ltx:
                ltx = ann
            if ann and (not expr or len(expr) < 3):
                expr, syms_fb = _latex_to_simple_expr(ann)
                syms = conv.symbols or syms_fb
            else:
                syms = conv.symbols
            flags = conv.flags
        elif tex_raw:
            ltx = tex_raw
            expr, syms = _latex_to_simple_expr(tex_raw)
            ann = tex_raw
            rep = "tex_math"
            flags = {"has_fraction": r"\frac" in tex_raw, "has_subscript": "_" in tex_raw, "has_superscript": "^" in tex_raw}
        else:
            return

        loc = f"{rel_path}#{fid}"
        ctx = _collapse_ws("".join(container.itertext()))[:320]
        if fid in formula_index:
            existing = formula_index[fid]
            if loc not in existing.all_locators:
                existing.all_locators.append(loc)
            if len(ctx) > len(existing.context_excerpt):
                existing.context_excerpt = ctx
            if not existing.label and label_txt:
                existing.label = label_txt
            return

        formula_index[fid] = FormulaNode(
            formula_id=fid,
            label=label_txt or f"({len(formula_index) + 1})",
            source_rel=rel_path,
            locator=loc,
            representation=rep,
            latex_canonical=ltx,
            expr_canonical=expr,
            annotation_tex=ann,
            symbols=syms,
            structure_flags={**flags, "container_tag": kind_hint},
            context_excerpt=ctx,
            all_locators=[loc],
        )

    for elem in root.iter():
        t = _local_tag(elem.tag)
        if t in {"disp-formula", "inline-formula", "formula", "equation"}:
            _register_formula(elem, t)

    # 3. Any standalone <math> elements not enclosed in formula containers
    for elem in root.iter():
        if _local_tag(elem.tag) == "math" and id(elem) not in seen_math_ids:
            _register_formula(elem, "math")


def _extract_formulas_from_markdown(
    text: str,
    rel_path: str,
    formula_index: dict[str, FormulaNode],
    paragraphs: list[ParagraphRecord],
) -> None:
    # Split into paragraphs for citation anchoring
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
    section = "document"
    p_counter = len(paragraphs)
    for blk in blocks:
        if blk.startswith("#"):
            section = blk.lstrip("#").strip()[:90]
        p_counter += 1
        paragraphs.append(
            ParagraphRecord(
                paragraph_id=f"P{p_counter:03d}",
                source_rel=rel_path,
                section=section,
                text=_collapse_ws(blk),
            )
        )

    # Also handle embedded MathML snippets inside plain-text/.txt fixtures
    if "<math" in text or "<disp-formula" in text or "<formula" in text:
        _extract_formulas_from_xml(text, rel_path, formula_index, [])

    # Extract display LaTeX blocks ($$ ... $$, \[ ... \], \begin{equation} ... \end{equation})
    patterns = [
        re.compile(r"\$\$(.+?)\$\$", re.S),
        re.compile(r"\\\[(.+?)\\\]", re.S),
        re.compile(r"\\begin\{equation\*?\}(.+?)\\end\{equation\*?\}", re.S),
        re.compile(r"\\begin\{align\*?\}(.+?)\\end\{align\*?\}", re.S),
    ]
    existing_latex = {re.sub(r"\s+", "", fn.latex_canonical) for fn in formula_index.values()}
    for pat in patterns:
        for m in pat.finditer(text):
            raw_tex = _collapse_ws(m.group(1))
            if len(raw_tex) < 3:
                continue
            key = re.sub(r"\s+", "", raw_tex)
            if key in existing_latex:
                continue
            existing_latex.add(key)
            expr, syms = _latex_to_simple_expr(raw_tex)
            fid = f"md-eq{len(formula_index) + 1:02d}"
            line_no = text[: m.start()].count("\n") + 1
            loc = f"{rel_path}:L{line_no}"
            formula_index[fid] = FormulaNode(
                formula_id=fid,
                label=f"({len(formula_index) + 1})",
                source_rel=rel_path,
                locator=loc,
                representation="latex_display",
                latex_canonical=raw_tex,
                expr_canonical=expr,
                annotation_tex=raw_tex,
                symbols=syms,
                structure_flags={
                    "has_fraction": r"\frac" in raw_tex,
                    "has_subscript": "_" in raw_tex,
                    "has_superscript": "^" in raw_tex,
                    "container_tag": "markdown_latex",
                },
                context_excerpt=_collapse_ws(text[max(0, m.start() - 120) : min(len(text), m.end() + 120)]),
                all_locators=[loc],
            )


def _extract_pdf_text(pdf_path: Path) -> tuple[str, str]:
    """Extract PDF text via guarded chain: PyMuPDF -> pypdf -> pdftotext -> stdlib FlateDecode."""
    if _fitz is not None:
        try:
            doc = _fitz.open(str(pdf_path))
            pages = [f"[Page {i + 1}] " + _collapse_ws(pg.get_text("text")) for i, pg in enumerate(doc)]
            doc.close()
            joined = "\n\n".join(p for p in pages if len(p) > 12)
            if joined:
                return joined, "pymupdf"
        except Exception:
            pass
    if _pypdf is not None:
        try:
            reader = _pypdf.PdfReader(str(pdf_path))
            pages = [f"[Page {i + 1}] " + _collapse_ws(pg.extract_text() or "") for i, pg in enumerate(reader.pages)]
            joined = "\n\n".join(p for p in pages if len(p) > 12)
            if joined:
                return joined, "pypdf"
        except Exception:
            pass
    try:
        proc = subprocess.run(
            ["pdftotext", str(pdf_path), "-"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout, "pdftotext"
    except Exception:
        pass
    # Stdlib FlateDecode stream scan
    try:
        raw = pdf_path.read_bytes()
        chunks: list[str] = []
        for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.S):
            body = m.group(1)
            try:
                dec = zlib.decompress(body)
            except Exception:
                dec = body
            for lit in re.findall(rb"\(([^()\\]{3,200})\)\s*Tj", dec):
                txt = lit.decode("latin-1", errors="ignore")
                if any(ch.isalpha() for ch in txt):
                    chunks.append(txt)
        if chunks:
            return " ".join(chunks), "stdlib_flate"
    except Exception:
        pass
    return "", "unreadable_pdf_or_scanned"


def _inspect_tabular_file(path: Path, rel_path: str) -> dict[str, Any] | None:
    try:
        raw = path.read_text(encoding="utf-8-sig", errors="replace")
        rows = list(csv.reader(raw.splitlines()))
        if len(rows) < 2:
            return None
        headers = [h.strip() for h in rows[0]]
        numeric_cells = 0
        for r in rows[1:50]:
            for cell in r:
                try:
                    float(cell.strip())
                    numeric_cells += 1
                except ValueError:
                    pass
        return {
            "source_rel": rel_path,
            "row_count": len(rows) - 1,
            "columns": headers[:20],
            "numeric_cells_sampled": numeric_cells,
        }
    except Exception:
        return None


def harvest_input_corpus(input_dir: Path, explicit_case_file: Path | None = None) -> CorpusBundle:
    """Walk `/input` (read-only) and harvest case contract, XML/MathML formulas, prose, and tables."""
    case_payload: dict[str, Any] = {}
    case_path = explicit_case_file if explicit_case_file is not None else (input_dir / "case.json")
    if case_path.is_file():
        try:
            parsed = json.loads(case_path.read_text(encoding="utf-8-sig"))
            if isinstance(parsed, dict):
                case_payload = parsed
        except Exception:
            case_payload = {}

    case_id = str(case_payload.get("case_id") or "").strip() or "unknown-case"
    task_text = ""
    task_file = input_dir / "task.md"
    if task_file.is_file():
        task_text = task_file.read_text(encoding="utf-8", errors="replace")
    elif case_payload.get("task_instruction"):
        task_text = str(case_payload.get("task_instruction"))

    files_inventoried: list[dict[str, Any]] = []
    files_unreadable: list[dict[str, str]] = []
    paragraphs: list[ParagraphRecord] = []
    formula_index: dict[str, FormulaNode] = {}
    raw_numeric_tables: list[dict[str, Any]] = []
    source_texts_by_rel: dict[str, str] = {}
    has_publisher_xml = False
    has_source_formulas_xml = False

    if not input_dir.is_dir():
        return CorpusBundle(
            case_id=case_id,
            case_payload=case_payload,
            task_text=task_text,
            files_inventoried=[],
            files_unreadable=[{"file": "/input", "reason": "input_directory_missing"}],
            paragraphs=[],
            formulas=[],
            raw_numeric_tables=[],
            has_publisher_xml=False,
            has_source_formulas_xml=False,
            source_texts_by_rel={},
        )

    # Prioritize source-formulas.xml before publisher-source.xml so curated formula IDs anchor first
    all_files = [p for p in sorted(input_dir.rglob("*")) if p.is_file()]

    def _priority(p: Path) -> tuple[int, str]:
        name = p.name.lower()
        if "source-formulas" in name or "source_formulas" in name:
            return (0, p.as_posix())
        if "publisher-source" in name or "publisher_source" in name:
            return (1, p.as_posix())
        if p.suffix.lower() in {".xml", ".mml", ".nxml"}:
            return (2, p.as_posix())
        if p.suffix.lower() in {".md", ".txt", ".tex"}:
            return (3, p.as_posix())
        return (4, p.as_posix())

    for fp in sorted(all_files, key=_priority):
        rel = fp.relative_to(input_dir).as_posix()
        ext = fp.suffix.lower()
        sz = fp.stat().st_size
        files_inventoried.append({"path": rel, "ext": ext, "bytes": sz})

        low_name = fp.name.lower()
        if "publisher-source" in low_name or "publisher_source" in low_name:
            has_publisher_xml = True
        if "source-formulas" in low_name or "source_formulas" in low_name:
            has_source_formulas_xml = True

        if rel in {"case.json", "task.md"}:
            raw_t = fp.read_text(encoding="utf-8", errors="replace")
            source_texts_by_rel[rel] = raw_t
            continue

        if ext in {".xml", ".mml", ".nxml"}:
            raw_xml = fp.read_text(encoding="utf-8", errors="replace")
            source_texts_by_rel[rel] = raw_xml
            _extract_formulas_from_xml(raw_xml, rel, formula_index, paragraphs)
        elif ext in {".md", ".txt", ".tex", ".rst"}:
            raw_txt = fp.read_text(encoding="utf-8", errors="replace")
            source_texts_by_rel[rel] = raw_txt
            _extract_formulas_from_markdown(raw_txt, rel, formula_index, paragraphs)
        elif ext in {".csv", ".tsv"}:
            raw_csv = fp.read_text(encoding="utf-8-sig", errors="replace")
            source_texts_by_rel[rel] = raw_csv
            tbl = _inspect_tabular_file(fp, rel)
            if tbl is not None:
                raw_numeric_tables.append(tbl)
        elif ext == ".json":
            raw_j = fp.read_text(encoding="utf-8-sig", errors="replace")
            source_texts_by_rel[rel] = raw_j
            try:
                jobj = json.loads(raw_j)
                if isinstance(jobj, list) and len(jobj) >= 2 and isinstance(jobj[0], dict):
                    raw_numeric_tables.append(
                        {"source_rel": rel, "row_count": len(jobj), "columns": list(jobj[0].keys())[:20], "numeric_cells_sampled": len(jobj)}
                    )
            except Exception:
                pass
        elif ext == ".pdf":
            pdf_txt, backend = _extract_pdf_text(fp)
            if pdf_txt:
                source_texts_by_rel[rel] = pdf_txt
                _extract_formulas_from_markdown(pdf_txt, rel, formula_index, paragraphs)
            else:
                files_unreadable.append({"file": rel, "reason": backend})
        else:
            files_unreadable.append({"file": rel, "reason": f"unsupported_binary_or_format:{ext}"})

    return CorpusBundle(
        case_id=case_id,
        case_payload=case_payload,
        task_text=task_text,
        files_inventoried=files_inventoried,
        files_unreadable=files_unreadable,
        paragraphs=paragraphs,
        formulas=list(formula_index.values()),
        raw_numeric_tables=raw_numeric_tables,
        has_publisher_xml=has_publisher_xml,
        has_source_formulas_xml=has_source_formulas_xml,
        source_texts_by_rel=source_texts_by_rel,
    )

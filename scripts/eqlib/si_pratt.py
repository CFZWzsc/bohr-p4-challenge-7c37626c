"""7-base rational SI DimVec algebra, Pratt AST expression parser, chained SI eval & limits."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any, NamedTuple

_DIM_NAMES: tuple[str, ...] = ("M", "L", "T", "I", "Theta", "N", "J")
_TRANSCENDENTALS = frozenset({
    "exp", "ln", "log", "log10", "sin", "cos", "tan",
    "sinh", "cosh", "tanh", "asin", "acos", "atan", "erf", "erfc",
})
_SI_PREFIXES: dict[str, float] = {
    "y": 1e-24, "z": 1e-21, "a": 1e-18, "f": 1e-15, "p": 1e-12,
    "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3,
    "c": 1e-2, "d": 1e-1, "da": 1e1, "h": 1e2, "k": 1e3,
    "M": 1e6, "G": 1e9, "T": 1e12, "P": 1e15, "E": 1e18,
}


class DimVec:
    """Immutable 7-base rational SI dimension vector [M, L, T, I, Theta, N, J]."""

    __slots__ = ("exps",)

    def __init__(self, exps: tuple[Fraction | int, ...] = (0, 0, 0, 0, 0, 0, 0)) -> None:
        if len(exps) != 7:
            raise ValueError("DimVec requires exactly 7 rational exponents")
        self.exps: tuple[Fraction, ...] = tuple(Fraction(x) for x in exps)

    def __mul__(self, other: DimVec) -> DimVec:
        return DimVec(tuple(a + b for a, b in zip(self.exps, other.exps)))

    def __truediv__(self, other: DimVec) -> DimVec:
        return DimVec(tuple(a - b for a, b in zip(self.exps, other.exps)))

    def __pow__(self, power: Fraction | int) -> DimVec:
        p = Fraction(power)
        return DimVec(tuple(a * p for a in self.exps))

    def __eq__(self, other: object) -> bool:
        return isinstance(other, DimVec) and self.exps == other.exps

    def __hash__(self) -> int:
        return hash(self.exps)

    def is_dimensionless(self) -> bool:
        return all(e == 0 for e in self.exps)

    def to_float_list(self) -> list[float]:
        return [float(e) for e in self.exps]

    def format_label(self) -> str:
        terms: list[str] = []
        for sym, exp in zip(_DIM_NAMES, self.exps):
            if exp == 0:
                continue
            if exp == 1:
                terms.append(sym)
            elif exp.denominator == 1:
                terms.append(f"{sym}^{exp.numerator}")
            else:
                terms.append(f"{sym}^({exp.numerator}/{exp.denominator})")
        return " ".join(terms) if terms else "dimensionless"

    def __repr__(self) -> str:
        return f"DimVec({self.format_label()})"


DIM_ONE = DimVec((0, 0, 0, 0, 0, 0, 0))

# Base and derived physical units: symbol -> (DimVec, scale_to_SI, affine_offset_to_SI)
_UNIT_CATALOG: dict[str, tuple[DimVec, float, float]] = {
    "1": (DIM_ONE, 1.0, 0.0),
    "dimensionless": (DIM_ONE, 1.0, 0.0),
    "unitless": (DIM_ONE, 1.0, 0.0),
    "rad": (DIM_ONE, 1.0, 0.0),
    "sr": (DIM_ONE, 1.0, 0.0),
    "%": (DIM_ONE, 1e-2, 0.0),
    "ppm": (DIM_ONE, 1e-6, 0.0),
    "ppb": (DIM_ONE, 1e-9, 0.0),
    "cycle": (DIM_ONE, 1.0, 0.0),
    "cycles": (DIM_ONE, 1.0, 0.0),
    "patient": (DIM_ONE, 1.0, 0.0),
    "patients": (DIM_ONE, 1.0, 0.0),
    "center": (DIM_ONE, 1.0, 0.0),
    "centers": (DIM_ONE, 1.0, 0.0),
    "sample": (DIM_ONE, 1.0, 0.0),
    "samples": (DIM_ONE, 1.0, 0.0),
    "trial": (DIM_ONE, 1.0, 0.0),
    "trials": (DIM_ONE, 1.0, 0.0),
    "time": (DIM_ONE, 1.0, 0.0),
    "times": (DIM_ONE, 1.0, 0.0),
    "g": (DimVec((1, 0, 0, 0, 0, 0, 0)), 1e-3, 0.0),
    "kg": (DimVec((1, 0, 0, 0, 0, 0, 0)), 1.0, 0.0),
    "Da": (DimVec((1, 0, 0, 0, 0, 0, 0)), 1.6605390666e-27, 0.0),
    "m": (DimVec((0, 1, 0, 0, 0, 0, 0)), 1.0, 0.0),
    "Å": (DimVec((0, 1, 0, 0, 0, 0, 0)), 1e-10, 0.0),
    "Angstrom": (DimVec((0, 1, 0, 0, 0, 0, 0)), 1e-10, 0.0),
    "L": (DimVec((0, 3, 0, 0, 0, 0, 0)), 1e-3, 0.0),
    "l": (DimVec((0, 3, 0, 0, 0, 0, 0)), 1e-3, 0.0),
    "s": (DimVec((0, 0, 1, 0, 0, 0, 0)), 1.0, 0.0),
    "sec": (DimVec((0, 0, 1, 0, 0, 0, 0)), 1.0, 0.0),
    "min": (DimVec((0, 0, 1, 0, 0, 0, 0)), 60.0, 0.0),
    "h": (DimVec((0, 0, 1, 0, 0, 0, 0)), 3600.0, 0.0),
    "hr": (DimVec((0, 0, 1, 0, 0, 0, 0)), 3600.0, 0.0),
    "day": (DimVec((0, 0, 1, 0, 0, 0, 0)), 86400.0, 0.0),
    "days": (DimVec((0, 0, 1, 0, 0, 0, 0)), 86400.0, 0.0),
    "Hz": (DimVec((0, 0, -1, 0, 0, 0, 0)), 1.0, 0.0),
    "A": (DimVec((0, 0, 0, 1, 0, 0, 0)), 1.0, 0.0),
    "K": (DimVec((0, 0, 0, 0, 1, 0, 0)), 1.0, 0.0),
    "degC": (DimVec((0, 0, 0, 0, 1, 0, 0)), 1.0, 273.15),
    "°C": (DimVec((0, 0, 0, 0, 1, 0, 0)), 1.0, 273.15),
    "℃": (DimVec((0, 0, 0, 0, 1, 0, 0)), 1.0, 273.15),
    "mol": (DimVec((0, 0, 0, 0, 0, 1, 0)), 1.0, 0.0),
    "M": (DimVec((0, -3, 0, 0, 0, 1, 0)), 1e3, 0.0),
    "cd": (DimVec((0, 0, 0, 0, 0, 0, 1)), 1.0, 0.0),
    "N": (DimVec((1, 1, -2, 0, 0, 0, 0)), 1.0, 0.0),
    "dyn": (DimVec((1, 1, -2, 0, 0, 0, 0)), 1e-5, 0.0),
    "Pa": (DimVec((1, -1, -2, 0, 0, 0, 0)), 1.0, 0.0),
    "bar": (DimVec((1, -1, -2, 0, 0, 0, 0)), 1e5, 0.0),
    "atm": (DimVec((1, -1, -2, 0, 0, 0, 0)), 101325.0, 0.0),
    "Torr": (DimVec((1, -1, -2, 0, 0, 0, 0)), 101325.0 / 760.0, 0.0),
    "mmHg": (DimVec((1, -1, -2, 0, 0, 0, 0)), 133.322387415, 0.0),
    "P": (DimVec((1, -1, -1, 0, 0, 0, 0)), 0.1, 0.0),
    "cP": (DimVec((1, -1, -1, 0, 0, 0, 0)), 1e-3, 0.0),
    "J": (DimVec((1, 2, -2, 0, 0, 0, 0)), 1.0, 0.0),
    "erg": (DimVec((1, 2, -2, 0, 0, 0, 0)), 1e-7, 0.0),
    "cal": (DimVec((1, 2, -2, 0, 0, 0, 0)), 4.184, 0.0),
    "eV": (DimVec((1, 2, -2, 0, 0, 0, 0)), 1.602176634e-19, 0.0),
    "W": (DimVec((1, 2, -3, 0, 0, 0, 0)), 1.0, 0.0),
    "C": (DimVec((0, 0, 1, 1, 0, 0, 0)), 1.0, 0.0),
    "V": (DimVec((1, 2, -3, -1, 0, 0, 0)), 1.0, 0.0),
    "F": (DimVec((-1, -2, 4, 2, 0, 0, 0)), 1.0, 0.0),
    "Ohm": (DimVec((1, 2, -3, -2, 0, 0, 0)), 1.0, 0.0),
    "Ω": (DimVec((1, 2, -3, -2, 0, 0, 0)), 1.0, 0.0),
    "S": (DimVec((-1, -2, 3, 2, 0, 0, 0)), 1.0, 0.0),
    "Wb": (DimVec((1, 2, -2, -1, 0, 0, 0)), 1.0, 0.0),
    "T": (DimVec((1, 0, -2, -1, 0, 0, 0)), 1.0, 0.0),
    "H": (DimVec((1, 2, -2, -2, 0, 0, 0)), 1.0, 0.0),
}
_PREFIXABLE_UNITS = frozenset({
    "g", "m", "L", "l", "s", "Hz", "A", "K", "mol", "M", "cd",
    "N", "Pa", "bar", "J", "cal", "eV", "W", "C", "V", "F", "Ohm", "Ω", "S", "Wb", "T", "H", "Da", "P",
})


class NumLit(NamedTuple):
    val: float


class SymRef(NamedTuple):
    name: str


class UnaryExpr(NamedTuple):
    op: str
    operand: Any


class BinaryExpr(NamedTuple):
    op: str
    left: Any
    right: Any


class CallExpr(NamedTuple):
    fn: str
    arg: Any


class _Token(NamedTuple):
    kind: str
    text: str


_EXPR_TOKEN_RE = re.compile(
    r"\s*(?:(?P<NUM>\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)|"
    r"(?P<IDENT>[A-Za-z°℃ΩÅµμ%][A-Za-z0-9_°℃ΩÅµμ]*)|"
    r"(?P<POW>\*\*|\^)|"
    r"(?P<OP>[+\-*/(),]))"
)
_PRECEDENCE: dict[str, int] = {"+": 10, "-": 10, "*": 20, "/": 20, "^": 30}


class PrattExprParser:
    """Top-down operator-precedence (Pratt) parser for equations and compound units."""

    def __init__(self, expr: str, *, unit_mode: bool = False) -> None:
        self.unit_mode = unit_mode
        self.tokens: list[_Token] = self._lex(expr)
        self.pos = 0

    def _lex(self, expr: str) -> list[_Token]:
        cleaned = expr.replace("·", "*").replace("⋅", "*").replace("×", "*").replace("−", "-")
        raw_toks: list[_Token] = []
        idx = 0
        while idx < len(cleaned):
            m = _EXPR_TOKEN_RE.match(cleaned, idx)
            if not m:
                idx += 1
                continue
            idx = m.end()
            kind = m.lastgroup or "OP"
            txt = m.group(kind)
            if kind == "POW":
                raw_toks.append(_Token("OP", "^"))
            else:
                raw_toks.append(_Token(kind, txt))
        if not self.unit_mode:
            return raw_toks
        # In unit mode, whitespace-separated unit atoms multiply implicitly (e.g., "kg m^-1 s^-1")
        out: list[_Token] = []
        for tok in raw_toks:
            if out and out[-1].kind in {"IDENT", "NUM"} or (out and out[-1].text == ")"):
                if tok.kind == "IDENT" or tok.text == "(":
                    out.append(_Token("OP", "*"))
            out.append(tok)
        return out

    def _peek(self) -> _Token | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def _take(self) -> _Token:
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def parse(self, min_bp: int = 0) -> Any:
        left = self._nud()
        while (tok := self._peek()) is not None:
            if tok.kind != "OP" or tok.text not in _PRECEDENCE:
                break
            bp = _PRECEDENCE[tok.text]
            if bp < min_bp:
                break
            op = self._take().text
            next_bp = bp if op == "^" else bp + 1
            right = self.parse(next_bp)
            left = BinaryExpr(op, left, right)
        return left

    def _nud(self) -> Any:
        tok = self._peek()
        if tok is None:
            raise ValueError("unexpected end of expression")
        match tok:
            case _Token("NUM", text):
                self._take()
                return NumLit(float(text))
            case _Token("IDENT", text):
                self._take()
                nxt = self._peek()
                if not self.unit_mode and nxt is not None and nxt.text == "(":
                    self._take()
                    arg = self.parse(0)
                    if self._peek() is not None and self._peek().text == ")":
                        self._take()
                    return CallExpr(text, arg)
                return SymRef(text)
            case _Token("OP", "-") | _Token("OP", "+"):
                op = self._take().text
                operand = self.parse(25)
                return UnaryExpr(op, operand)
            case _Token("OP", "("):
                self._take()
                inner = self.parse(0)
                if self._peek() is not None and self._peek().text == ")":
                    self._take()
                return inner
            case _:
                raise ValueError(f"unexpected token {tok.text!r}")


def parse_expression(expr: str) -> Any:
    return PrattExprParser(expr, unit_mode=False).parse(0)


def _resolve_atomic_unit(tok: str) -> tuple[DimVec, float, float] | None:
    if tok in _UNIT_CATALOG:
        return _UNIT_CATALOG[tok]
    for pref in ("da", "y", "z", "a", "f", "p", "n", "u", "µ", "μ", "m", "c", "d", "h", "k", "M", "G", "T", "P", "E"):
        if tok.startswith(pref) and len(tok) > len(pref):
            base = tok[len(pref) :]
            if base in _PREFIXABLE_UNITS and base in _UNIT_CATALOG:
                b_dim, b_scale, _ = _UNIT_CATALOG[base]
                return b_dim, b_scale * _SI_PREFIXES[pref], 0.0
    return None


@dataclass(frozen=True)
class ParsedUnit:
    raw: str
    dim: DimVec
    scale: float
    affine_offset: float
    valid: bool
    note: str = ""


def parse_unit_spec(unit_str: str) -> ParsedUnit:
    """Parse compound unit specification into (DimVec, scale_to_SI, affine_offset)."""
    raw = str(unit_str or "").strip()
    if not raw or raw.lower() in {"none", "null", "unknown", "n/a", "-"}:
        return ParsedUnit(raw=raw, dim=DIM_ONE, scale=1.0, affine_offset=0.0, valid=False, note="unit_absent")
    if raw.lower() in {"dimensionless", "unitless", "1", "ratio", "a.u.", "arb. units"}:
        return ParsedUnit(raw=raw, dim=DIM_ONE, scale=1.0, affine_offset=0.0, valid=True)

    # Normalize compact unit exponents like cm2 -> cm^2, m3 -> m^3, s-1 -> s^-1
    norm_u = re.sub(r"([A-Za-zµμ])(\d+)\b", r"\1^\2", raw)
    norm_u = re.sub(r"([A-Za-zµμ])(-\d+)\b", r"\1^\2", norm_u)

    # Check direct atomic unit (preserves affine Celsius offset!)
    direct = _resolve_atomic_unit(norm_u)
    if direct is not None:
        return ParsedUnit(raw=raw, dim=direct[0], scale=direct[1], affine_offset=direct[2], valid=True)

    try:
        ast_node = PrattExprParser(norm_u, unit_mode=True).parse(0)
    except Exception as exc:
        return ParsedUnit(raw=raw, dim=DIM_ONE, scale=1.0, affine_offset=0.0, valid=False, note=f"unit_parse_error:{exc}")

    def _eval_unit(node: Any) -> tuple[DimVec, float]:
        match node:
            case NumLit(val):
                return DIM_ONE, val
            case SymRef(name):
                res = _resolve_atomic_unit(name)
                if res is None:
                    raise ValueError(f"unknown_unit:{name}")
                return res[0], res[1]
            case UnaryExpr("-", operand):
                d, sc = _eval_unit(operand)
                return d, -sc
            case BinaryExpr("*", left, right):
                dl, sl = _eval_unit(left)
                dr, sr = _eval_unit(right)
                return dl * dr, sl * sr
            case BinaryExpr("/", left, right):
                dl, sl = _eval_unit(left)
                dr, sr = _eval_unit(right)
                return dl / dr, sl / sr
            case BinaryExpr("^", left, right):
                dl, sl = _eval_unit(left)
                exp_val = _const_rational(right)
                if exp_val is None:
                    raise ValueError("non_constant_unit_exponent")
                return dl ** exp_val, sl ** float(exp_val)
            case _:
                raise ValueError("unsupported_unit_ast")

    try:
        dim, scale = _eval_unit(ast_node)
        return ParsedUnit(raw=raw, dim=dim, scale=scale, affine_offset=0.0, valid=True)
    except Exception as exc:
        return ParsedUnit(raw=raw, dim=DIM_ONE, scale=1.0, affine_offset=0.0, valid=False, note=str(exc))


def verify_unit_string(unit_str: str) -> dict[str, Any]:
    """Validate an SI/derived unit expression and return its 7-base rational dimension vector."""
    pu = parse_unit_spec(unit_str)
    return {
        "raw": pu.raw,
        "valid": pu.valid,
        "dim_vector": pu.dim.to_float_list() if pu.valid else None,
        "dim_label": pu.dim.format_label() if pu.valid else "unknown",
        "scale": pu.scale if pu.valid else None,
        "affine_offset": pu.affine_offset if pu.valid else 0.0,
        "note": pu.note,
    }


def _const_rational(node: Any) -> Fraction | None:
    """Evaluate a pure constant rational subtree (for exact power exponents)."""
    match node:
        case NumLit(val):
            return Fraction(val).limit_denominator(120)
        case UnaryExpr("-", operand):
            inner = _const_rational(operand)
            return -inner if inner is not None else None
        case UnaryExpr("+", operand):
            return _const_rational(operand)
        case BinaryExpr("/", left, right):
            l_q, r_q = _const_rational(left), _const_rational(right)
            if l_q is not None and r_q is not None and r_q != 0:
                return l_q / r_q
            return None
        case BinaryExpr("*", left, right):
            l_q, r_q = _const_rational(left), _const_rational(right)
            return (l_q * r_q) if (l_q is not None and r_q is not None) else None
        case BinaryExpr("+", left, right):
            l_q, r_q = _const_rational(left), _const_rational(right)
            return (l_q + r_q) if (l_q is not None and r_q is not None) else None
        case BinaryExpr("-", left, right):
            l_q, r_q = _const_rational(left), _const_rational(right)
            return (l_q - r_q) if (l_q is not None and r_q is not None) else None
        case _:
            return None


def format_exact_sci(val: float | None) -> str:
    """Preserve >= 10 significant figures in scientific notation (never collapse 1e-12 to 0.0)."""
    if val is None:
        return ""
    if not math.isfinite(val):
        return str(val)
    if val == 0.0:
        return "0.0"
    if 1e-3 <= abs(val) < 1e5:
        return f"{val:.10g}"
    return f"{val:.9e}"


@dataclass(frozen=True)
class DimIssueRec:
    code: str
    detail: str


@dataclass
class EquationAuditRec:
    formula_id: str
    si_status: str
    lhs_si: str
    rhs_si: str
    issues: list[DimIssueRec] = field(default_factory=list)
    numeric_status: str = "not_computable"
    computability_flag: str = "not_computable"
    recomputed_si: float | None = None
    recomputed_si_formatted: str = ""
    recomputed_unit: str = ""
    paper_reported_si: float | None = None
    paper_reported_locator: str = ""
    paper_reported_kind: str = ""
    relative_diff_pct: float | None = None
    discrepancy_attribution: str = ""
    numeric_anomaly: dict[str, Any] | None = None
    intermediates: dict[str, str] = field(default_factory=dict)
    symbolic_derivatives: dict[str, str] = field(default_factory=dict)
    eyring_arrhenius: dict[str, str] = field(default_factory=dict)
    chained_dependencies: list[str] = field(default_factory=list)
    missing_inputs: list[str] = field(default_factory=list)
    asymptotics: list[dict[str, str]] = field(default_factory=list)

    def to_compact_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "formula_id": self.formula_id,
            "si_status": self.si_status,
            "lhs_si": self.lhs_si,
            "rhs_si": self.rhs_si,
            "issues": [{"code": i.code, "detail": i.detail} for i in self.issues],
            "numeric_status": self.numeric_status,
            "computability_flag": self.computability_flag,
            "recomputed_si": self.recomputed_si,
            "recomputed_si_formatted": self.recomputed_si_formatted,
            "recomputed_unit": self.recomputed_unit,
            "relative_diff_pct": self.relative_diff_pct,
            "discrepancy_attribution": self.discrepancy_attribution,
            "chained_dependencies": self.chained_dependencies,
            "missing_inputs": self.missing_inputs,
            "asymptotics": [
                {"var": a.get("variable", ""), "0+": a.get("limit_0_plus", ""), "+oo": a.get("limit_plus_inf", "")}
                for a in self.asymptotics
            ],
        }
        if self.paper_reported_kind == "illustrative_prose_value":
            out["illustrative_prose_si"] = self.paper_reported_si
            out["illustrative_prose_locator"] = self.paper_reported_locator
        else:
            out["paper_reported_si"] = self.paper_reported_si
            if self.paper_reported_locator:
                out["paper_reported_locator"] = self.paper_reported_locator
        if self.paper_reported_kind:
            out["paper_reported_kind"] = self.paper_reported_kind
        if self.numeric_anomaly:
            out["numeric_anomaly"] = self.numeric_anomaly
        if self.intermediates:
            out["intermediates"] = self.intermediates
        if self.symbolic_derivatives:
            out["symbolic_derivatives"] = self.symbolic_derivatives
        if self.eyring_arrhenius:
            out["eyring_arrhenius_relation"] = self.eyring_arrhenius
        return out


def _eval_dim_tree(
    node: Any,
    sym_dims: dict[str, DimVec | None],
    issues: list[DimIssueRec],
    missing_units: set[str],
) -> DimVec | None:
    """Evaluate 7-base SI dimension of Pratt AST node while checking all dimensional laws."""
    match node:
        case NumLit(_):
            return DIM_ONE
        case SymRef("pi") | SymRef("e"):
            return DIM_ONE
        case SymRef(name):
            dv = sym_dims.get(name)
            if dv is None:
                missing_units.add(name)
            return dv
        case UnaryExpr(_, operand):
            return _eval_dim_tree(operand, sym_dims, issues, missing_units)
        case BinaryExpr("+", left, right) | BinaryExpr("-", left, right):
            dl = _eval_dim_tree(left, sym_dims, issues, missing_units)
            dr = _eval_dim_tree(right, sym_dims, issues, missing_units)
            if dl is not None and dr is not None and dl != dr:
                issues.append(
                    DimIssueRec(
                        "ADDITIVE_DIM_MISMATCH",
                        f"Cannot add/subtract incompatible dimensions: ({dl.format_label()}) vs ({dr.format_label()}).",
                    )
                )
            return dl if dl is not None else dr
        case BinaryExpr("*", left, right):
            dl = _eval_dim_tree(left, sym_dims, issues, missing_units)
            dr = _eval_dim_tree(right, sym_dims, issues, missing_units)
            return (dl * dr) if (dl is not None and dr is not None) else None
        case BinaryExpr("/", left, right):
            dl = _eval_dim_tree(left, sym_dims, issues, missing_units)
            dr = _eval_dim_tree(right, sym_dims, issues, missing_units)
            return (dl / dr) if (dl is not None and dr is not None) else None
        case BinaryExpr("^", left, right):
            dl = _eval_dim_tree(left, sym_dims, issues, missing_units)
            dr = _eval_dim_tree(right, sym_dims, issues, missing_units)
            if dr is not None and not dr.is_dimensionless():
                issues.append(
                    DimIssueRec(
                        "NON_DIMENSIONLESS_EXPONENT",
                        f"Exponent carries non-zero dimension ({dr.format_label()}).",
                    )
                )
                return None
            exp_q = _const_rational(right)
            if dl is None:
                return None
            if exp_q is None:
                if not dl.is_dimensionless():
                    issues.append(
                        DimIssueRec(
                            "SYMBOLIC_EXPONENT_ON_DIMENSIONED_BASE",
                            f"Dimensioned base ({dl.format_label()}) cannot take a symbolic exponent.",
                        )
                    )
                    return None
                return DIM_ONE
            return dl ** exp_q
        case CallExpr(fn, arg):
            da = _eval_dim_tree(arg, sym_dims, issues, missing_units)
            if fn == "sqrt":
                return (da ** Fraction(1, 2)) if da is not None else None
            if fn == "cbrt":
                return (da ** Fraction(1, 3)) if da is not None else None
            if fn == "abs":
                return da
            if fn in _TRANSCENDENTALS:
                if da is not None and not da.is_dimensionless():
                    issues.append(
                        DimIssueRec(
                            "TRANSCENDENTAL_ARG_NOT_DIMENSIONLESS",
                            f"Function '{fn}' requires dimensionless argument, got ({da.format_label()}).",
                        )
                    )
                return DIM_ONE
            return da
        case _:
            return None


def _eval_num_tree(node: Any, si_vals: dict[str, float], missing_vals: set[str]) -> float | None:
    """Strictly evaluate numeric expression in base SI without zero-filling missing variables."""
    match node:
        case NumLit(val):
            return val
        case SymRef("pi"):
            return math.pi
        case SymRef("e"):
            return math.e
        case SymRef(name):
            if name not in si_vals or si_vals[name] is None:
                missing_vals.add(name)
                return None
            return si_vals[name]
        case UnaryExpr("-", operand):
            v = _eval_num_tree(operand, si_vals, missing_vals)
            return (-v) if v is not None else None
        case UnaryExpr("+", operand):
            return _eval_num_tree(operand, si_vals, missing_vals)
        case BinaryExpr(op, left, right):
            lv = _eval_num_tree(left, si_vals, missing_vals)
            rv = _eval_num_tree(right, si_vals, missing_vals)
            if lv is None or rv is None:
                return None
            match op:
                case "+":
                    return lv + rv
                case "-":
                    return lv - rv
                case "*":
                    return lv * rv
                case "/":
                    if rv == 0.0:
                        raise ZeroDivisionError("division_by_zero")
                    return lv / rv
                case "^":
                    return math.pow(lv, rv)
                case _:
                    return None
        case CallExpr(fn, arg):
            av = _eval_num_tree(arg, si_vals, missing_vals)
            if av is None:
                return None
            match fn:
                case "exp":
                    return math.exp(av)
                case "ln" | "log":
                    if av <= 0.0:
                        raise ValueError("log_nonpositive_domain")
                    return math.log(av)
                case "log10":
                    if av <= 0.0:
                        raise ValueError("log10_nonpositive_domain")
                    return math.log10(av)
                case "sqrt":
                    if av < 0.0:
                        raise ValueError("sqrt_negative_domain")
                    return math.sqrt(av)
                case "cbrt":
                    return math.copysign(abs(av) ** (1.0 / 3.0), av)
                case "abs":
                    return abs(av)
                case "sin":
                    return math.sin(av)
                case "cos":
                    return math.cos(av)
                case "tan":
                    return math.tan(av)
                case "sinh":
                    return math.sinh(av)
                case "cosh":
                    return math.cosh(av)
                case "tanh":
                    return math.tanh(av)
                case "erf":
                    return math.erf(av)
                case "erfc":
                    return math.erfc(av)
                case _:
                    return None
        case _:
            return None


_ASYMPTOTIC_PRIORITY: tuple[str, ...] = (
    "T", "dG", "Delta_G", "Delta_G_r_0", "kappa", "R", "L", "mu", "Delta_P", "K_eq", "k_B", "h_p",
)


def _probe_asymptotics(rhs_expr: str, rhs_node: Any, rhs_syms: list[str], si_vals: dict[str, float]) -> list[dict[str, str]]:
    """Evaluate up to 6 prioritized asymptotic limiting regimes via guarded SymPy or stdlib scaling probe."""
    candidates = [s for s in rhs_syms if s not in {"pi", "e"}]
    prio_rank = {nm: idx for idx, nm in enumerate(_ASYMPTOTIC_PRIORITY)}
    candidates.sort(key=lambda s: (prio_rank.get(s, 100), rhs_syms.index(s)))
    targets = candidates[:6]
    if not targets:
        return []

    try:
        import sympy as sp  # type: ignore
    except ImportError:
        sp = None

    results: list[dict[str, str]] = []
    if sp is not None:
        try:
            local_map: dict[str, Any] = {"pi": sp.pi, "e": sp.E, "ln": sp.log, "exp": sp.exp, "sqrt": sp.sqrt, "erf": sp.erf}
            for s in rhs_syms:
                local_map[s] = sp.Symbol(s, positive=True)
            sp_expr = sp.sympify(rhs_expr.replace("^", "**"), locals=local_map)
            for sym_name in targets:
                sym_obj = local_map[sym_name]
                lim_0 = str(sp.limit(sp_expr, sym_obj, 0, dir="+"))
                lim_inf = str(sp.limit(sp_expr, sym_obj, sp.oo))
                results.append({"variable": sym_name, "limit_0_plus": lim_0, "limit_plus_inf": lim_inf, "engine": "sympy"})
            if results:
                return results
        except Exception:
            results = []

    # Pure-Python geometric scaling fallback
    base_map = {s: (abs(si_vals[s]) if (s in si_vals and si_vals[s] not in (None, 0.0)) else 1.0) for s in rhs_syms}
    for sym_name in targets:
        v0 = base_map.get(sym_name, 1.0)
        lo_s, hi_s = "undetermined", "undetermined"
        for factor, is_low in ((1e-6, True), (1e6, False)):
            probe_env = dict(base_map)
            probe_env[sym_name] = v0 * factor
            try:
                val = _eval_num_tree(rhs_node, probe_env, set())
                if val is None or not math.isfinite(val):
                    label = "divergent"
                elif abs(val) < 1e-9 * max(1.0, abs(v0)):
                    label = "approaches_0"
                elif abs(val) > 1e9 * max(1.0, abs(v0)):
                    label = "diverges_oo"
                else:
                    label = f"finite({format_exact_sci(val)})"
            except Exception:
                label = "singular"
            if is_low:
                lo_s = label
            else:
                hi_s = label
        results.append({"variable": sym_name, "limit_0_plus": lo_s, "limit_plus_inf": hi_s, "engine": "stdlib_scaling"})
    return results


def _analyze_symbolic_and_intermediates(
    eq: Any,
    rhs_raw: str,
    rhs_node: Any,
    rhs_syms: list[str],
    eval_env: dict[str, float],
    recomputed: float | None,
) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    """Compute exact intermediate sub-expressions, symbolic derivatives, and Eyring-Arrhenius relations."""
    intermediates: dict[str, str] = {}
    derivatives: dict[str, str] = {}
    eyring_arrhenius: dict[str, str] = {}

    # 1. Exact intermediate evaluations (exp argument, exp factor, multiplicative prefactor, ln(LHS))
    def _flatten_mul(node: Any) -> list[Any]:
        if isinstance(node, BinaryExpr) and node.op == "*":
            return _flatten_mul(node.left) + _flatten_mul(node.right)
        return [node]

    def _node_to_str(node: Any) -> str:
        match node:
            case NumLit(val):
                return f"{val:g}"
            case SymRef(name):
                return name
            case UnaryExpr(op, operand):
                return f"{op}{_node_to_str(operand)}"
            case BinaryExpr(op, left, right):
                return f"({_node_to_str(left)} {op} {_node_to_str(right)})"
            case CallExpr(fn, arg):
                return f"{fn}({_node_to_str(arg)})"
            case _:
                return ""

    factors = _flatten_mul(rhs_node)
    exp_calls = [f for f in factors if isinstance(f, CallExpr) and f.fn == "exp"]
    non_exp_factors = [f for f in factors if f not in exp_calls]

    if non_exp_factors and exp_calls:
        pref_val = 1.0
        pref_ok = True
        pref_parts: list[str] = []
        for nf in non_exp_factors:
            miss_n: set[str] = set()
            try:
                nv = _eval_num_tree(nf, eval_env, miss_n)
            except Exception:
                nv = None
            if nv is None or miss_n or not math.isfinite(nv):
                pref_ok = False
                break
            pref_val *= nv
            pref_parts.append(_node_to_str(nf))
        if pref_ok:
            # Prefer canonical k_B*T/h_p label when present
            if {"k_B", "T", "h_p"}.issubset(eval_env.keys()):
                attempt_freq = eval_env["k_B"] * eval_env["T"] / eval_env["h_p"]
                intermediates["k_B*T/h_p"] = f"{format_exact_sci(attempt_freq)} s^-1"
                if "kappa" in eval_env and eval_env["kappa"] != 1.0:
                    intermediates["kappa*k_B*T/h_p"] = f"{format_exact_sci(eval_env['kappa'] * attempt_freq)} s^-1"
            else:
                label = " * ".join(pref_parts)[:48] or "prefactor"
                intermediates[label] = format_exact_sci(pref_val)

    for ec in exp_calls[:2]:
        miss_a: set[str] = set()
        try:
            arg_v = _eval_num_tree(ec.arg, eval_env, miss_a)
        except Exception:
            arg_v = None
        if arg_v is not None and not miss_a and math.isfinite(arg_v):
            arg_lbl = _node_to_str(ec.arg).strip("()")
            if {"dG", "R", "T"}.issubset(eval_env.keys()) and "dG" in arg_lbl:
                arg_lbl = "-dG/(R*T)"
            intermediates[arg_lbl[:40]] = format_exact_sci(arg_v)
            try:
                exp_v = math.exp(arg_v)
                if math.isfinite(exp_v):
                    intermediates[f"exp({arg_lbl[:34]})"] = format_exact_sci(exp_v)
            except OverflowError:
                pass

    if recomputed is not None and recomputed > 0.0:
        lhs_nm = eq.lhs_symbol or "LHS"
        intermediates[f"ln({lhs_nm})"] = format_exact_sci(math.log(recomputed))

    # 2. Eyring-Arrhenius exact thermodynamic relation (when T, R, and activation free energy dG / Delta_G present)
    dg_key = next((k for k in ("dG", "Delta_G", "Delta_G_ddagger", "Delta_G_r_0") if k in eval_env), None)
    if dg_key and "R" in eval_env and "T" in eval_env and exp_calls:
        r_v, t_v, dg_v = eval_env["R"], eval_env["T"], eval_env[dg_key]
        rt_v = r_v * t_v
        ea_v = dg_v + rt_v
        dlnk_dt = (1.0 / t_v) + (dg_v / (r_v * t_v * t_v))
        eyring_arrhenius["formula"] = f"E_a = {dg_key} + R*T (from d(ln {eq.lhs_symbol or 'k'})/dT = 1/T + {dg_key}/(R*T^2) = E_a/(R*T^2))"
        eyring_arrhenius["R*T"] = f"{format_exact_sci(rt_v)} J/mol"
        eyring_arrhenius["E_a_J_per_mol"] = f"{format_exact_sci(ea_v)} J/mol"
        eyring_arrhenius["E_a_kJ_per_mol"] = f"{format_exact_sci(ea_v / 1000.0)} kJ/mol"
        eyring_arrhenius["d(ln k)/dT"] = f"{format_exact_sci(dlnk_dt)} K^-1"
        if recomputed is not None:
            eyring_arrhenius["dk/dT"] = f"{format_exact_sci(recomputed * dlnk_dt)} s^-1/K"

    # 3. Symbolic derivatives via guarded SymPy (first 2 prioritized control variables)
    lhs_lbl = eq.lhs_symbol or "y"
    prio_rank = {nm: idx for idx, nm in enumerate(_ASYMPTOTIC_PRIORITY)}
    deriv_vars = sorted([s for s in rhs_syms if s not in {"pi", "e"}], key=lambda s: (prio_rank.get(s, 100), rhs_syms.index(s)))[:2]
    try:
        import sympy as sp  # type: ignore
    except ImportError:
        sp = None

    if sp is not None and deriv_vars:
        try:
            loc_sp: dict[str, Any] = {"pi": sp.pi, "e": sp.E, "ln": sp.log, "exp": sp.exp, "sqrt": sp.sqrt, "erf": sp.erf}
            for s in rhs_syms:
                loc_sp[s] = sp.Symbol(s, positive=True)
            sp_expr = sp.sympify(rhs_raw.replace("^", "**"), locals=loc_sp)
            for dv in deriv_vars:
                sym_obj = loc_sp[dv]
                d_expr = sp.simplify(sp.diff(sp_expr, sym_obj))
                derivatives[f"d({lhs_lbl})/d{dv}"] = str(d_expr).replace("**", "^")
                d_ln = sp.simplify(sp.diff(sp.log(sp_expr), sym_obj))
                derivatives[f"d(ln {lhs_lbl})/d{dv}"] = str(d_ln).replace("**", "^")
        except Exception:
            pass

    return intermediates, derivatives, eyring_arrhenius


_PROSE_QTY_UNIT_PAT = (
    r"(?:mg/cm\^?2|mg/cm2|g/cm\^?3|g/cm3|mA/cm\^?2|mA/cm2|mA/g|A/g|mAh/g|Wh/kg|W/kg|"
    r"Pa\*s/m\^?3|mPa\*s|Pa\*s|kPa|MPa|GPa|Pa|kJ/mol|J/mol|J/K|J|eV|"
    r"m\^?3/s|m\^?2/s|cm\^?2/s|um|µm|μm|nm|mm|cm|km|m|kg|mg|µg|μg|g|"
    r"°C|degC|K|Hz|kHz|MHz|GHz|mV|V|mA|A|W|mW|s\^-1|1/s|s|ms|min|hr|h|days?|cycles?|%)"
)
_PROSE_QTY_SCAN_RE = re.compile(
    rf"(?P<op><|>|<=|>=|≤|≥|≈|~|below|above|under|over)?\s*"
    rf"(?P<num>\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s*"
    rf"(?P<unit>{_PROSE_QTY_UNIT_PAT})(?![A-Za-z0-9_])",
    re.IGNORECASE,
)
_PROSE_FENCED_RE = re.compile(r"```[\s\S]*?```")


def _si_unit_label_from_dim(dim: DimVec, raw_unit: str) -> str:
    """Return human-readable coherent SI unit symbol for a 7-base DimVec."""
    e = dim.exps
    if dim.is_dimensionless():
        return "dimensionless_count" if raw_unit.lower().startswith("cycle") else "1 (dimensionless)"
    if e == (Fraction(-1), Fraction(0), Fraction(0), Fraction(1), Fraction(0), Fraction(0), Fraction(0)):
        return "A/kg"
    if e == (Fraction(1), Fraction(-2), Fraction(0), Fraction(0), Fraction(0), Fraction(0), Fraction(0)):
        return "kg/m^2"
    if e == (Fraction(0), Fraction(-2), Fraction(0), Fraction(1), Fraction(0), Fraction(0), Fraction(0)):
        return "A/m^2"
    if e == (Fraction(0), Fraction(0), Fraction(-1), Fraction(0), Fraction(0), Fraction(0), Fraction(0)):
        return "s^-1"
    if e == (Fraction(1), Fraction(-1), Fraction(-2), Fraction(0), Fraction(0), Fraction(0), Fraction(0)):
        return "Pa"
    if e == (Fraction(0), Fraction(0), Fraction(0), Fraction(0), Fraction(1), Fraction(0), Fraction(0)):
        return "K"
    return dim.format_label()


def _infer_quantity_label(sentence: str, unit_raw: str, op_raw: str) -> str:
    low = sentence.lower()
    ulow = unit_raw.lower()
    if ulow == "%":
        if "error" in low or "uncertain" in low or op_raw in {"<", "≤", "below", "under"}:
            return "measurement_error_bound"
        if "retai" in low or "capacity" in low:
            return "capacity_retention"
        if "sensitiv" in low:
            return "sensitivity"
        if "specific" in low:
            return "specificity"
        return "percentage_metric"
    if ulow.startswith("cycle"):
        return "cycle_count"
    if ulow in {"a/g", "ma/g"}:
        return "specific_current"
    if ulow in {"mg/cm2", "mg/cm^2", "g/cm2", "g/cm^2"}:
        return "areal_mass_loading"
    if ulow in {"s^-1", "1/s"}:
        return "rate_constant"
    if ulow in {"k", "degc", "°c"}:
        return "temperature"
    return f"quantity_{re.sub(r'[^a-z0-9]+', '_', ulow).strip('_') or 'value'}"


def _exact_scale_fraction(scale: float) -> Fraction:
    """Convert exact decimal SI unit scale (e.g. 1e-2, 1000, 0.01) to exact Fraction without IEEE-754 drift."""
    if scale == 0.0 or not math.isfinite(scale):
        return Fraction(0)
    return Fraction(f"{scale:.12g}").limit_denominator(10**12)


def _format_rational(frac: Fraction, unit_s: str = "") -> str:
    txt = f"{frac.numerator}/{frac.denominator}" if frac.denominator != 1 else str(frac.numerator)
    if unit_s and not unit_s.startswith(("1 ", "dimensionless")):
        return f"{txt} {unit_s}"
    return txt


def audit_prose_quantities(corpus: Any) -> dict[str, Any]:
    """Convert literal prose quantities to exact rational 7-base SI vectors, check compatibility, and catalog missing quantities."""
    from .corpus_loader import extract_centered_quote

    quantities: list[dict[str, Any]] = []
    seen_q: set[tuple[str, str, str]] = set()
    frac_by_qid: dict[str, Fraction] = {}
    full_prose_low = ""

    for p in getattr(corpus, "passages", []) or []:
        cleaned = _PROSE_FENCED_RE.sub("\n", p.text)
        full_prose_low += "\n" + cleaned.lower()
        for m in _PROSE_QTY_SCAN_RE.finditer(cleaned):
            raw_num = m.group("num")
            raw_unit = m.group("unit").strip()
            raw_op = (m.group("op") or "=").strip().lower()
            op_norm = {"below": "<", "under": "<", "above": ">", "over": ">", "~": "≈"}.get(raw_op, raw_op or "=")
            try:
                num_frac = Fraction(raw_num)
                num_val = float(num_frac)
            except (ValueError, ZeroDivisionError):
                continue
            pu = parse_unit_spec(raw_unit)
            if not pu.valid:
                continue
            loc = f"{p.source_file}#{p.passage_id}"
            dedup_k = (raw_num, raw_unit.lower(), loc)
            if dedup_k in seen_q:
                continue
            seen_q.add(dedup_k)
            quote = extract_centered_quote(cleaned, m.start(), m.end(), 220)
            si_frac = num_frac * _exact_scale_fraction(pu.scale) + _exact_scale_fraction(pu.affine_offset)
            si_val = round(float(si_frac), 12)
            si_unit_s = _si_unit_label_from_dim(pu.dim, raw_unit)
            lbl = _infer_quantity_label(quote, raw_unit, raw_op)
            qid = f"Q{len(quantities) + 1:02d}"
            frac_by_qid[qid] = si_frac
            quantities.append({
                "quantity_id": qid,
                "label": lbl,
                "operator": op_norm,
                "reported_value": f"{op_norm + ' ' if op_norm != '=' else ''}{raw_num} {raw_unit}".strip(),
                "numeric_value": num_val,
                "reported_unit": raw_unit,
                "si_value": si_val,
                "si_value_formatted": format_exact_sci(si_val),
                "si_exact_rational": _format_rational(si_frac, si_unit_s),
                "si_unit": si_unit_s,
                "dim_vector": pu.dim.to_float_list(),
                "si_label": pu.dim.format_label(),
                "provenance_tier": "reported_in_text",
                "locator": loc,
                "quote": quote,
            })

    # Cross-quantity dimensional compatibility checks (exact Fraction arithmetic — zero IEEE-754 drift!)
    compat_checks: list[dict[str, Any]] = []
    context_inferred_items: list[dict[str, Any]] = []
    spec_curr = next((q for q in quantities if q["dim_vector"] == [-1.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0]), None)
    mass_load = next((q for q in quantities if q["dim_vector"] == [1.0, -2.0, 0.0, 0.0, 0.0, 0.0, 0.0]), None)
    if spec_curr and mass_load:
        prod_frac = frac_by_qid[spec_curr["quantity_id"]] * frac_by_qid[mass_load["quantity_id"]]
        prod_si = round(float(prod_frac), 12)
        prod_ma_cm2 = round(float(prod_frac * Fraction(1, 10)), 12)
        prod_dim = [0.0, -2.0, 0.0, 1.0, 0.0, 0.0, 0.0]
        compat_checks.append({
            "check_id": "DC01",
            "expression": f"{spec_curr['label']} ({spec_curr['reported_value']}) * {mass_load['label']} ({mass_load['reported_value']})",
            "status": "dimensionally_compatible_conditional",
            "result_si_value": prod_si,
            "result_si_exact_rational": _format_rational(prod_frac, "A/m^2"),
            "result_si_formatted": f"{format_exact_sci(prod_si)} A/m^2 ({format_exact_sci(prod_ma_cm2)} mA/cm^2)",
            "dim_vector": prod_dim,
            "si_label": "L^-2 I",
            "condition": "Exact only if the specific current applies to the same mass basis as the overall areal mass loading (active-material mass fraction is not_reported).",
        })
        context_inferred_items.append({
            "symbol": "j_areal_conditional",
            "meaning": "Conditional areal current density from specific_current * areal_mass_loading",
            "si_unit": "A/m^2",
            "dim_vector": prod_dim,
            "si_label": "L^-2 I",
            "si_value": prod_si,
            "si_exact_rational": _format_rational(prod_frac, "A/m^2"),
            "provenance_tier": "context_inferred",
            "condition": "Conditional on 100% active-mass equivalence; active-material fraction not_reported.",
        })

    # Catalog missing / unquantified entities referenced or implied by the prose (strictly value=null, zero-fill refused!)
    not_reported_items: list[dict[str, Any]] = []
    if "capacity" in full_prose_low and not any("mah/g" in q["reported_unit"].lower() for q in quantities):
        not_reported_items.append({
            "item": "C_initial",
            "meaning": "Absolute initial specific capacity (mAh/g) referenced by capacity retention percentage",
            "value": None,
            "given_value_or_missing": "missing",
            "provenance_tier": "not_reported",
            "detail": "Capacity retention percentage is reported without absolute initial capacity C_initial (zero-fill refused).",
        })
        not_reported_items.append({
            "item": "C_after_cycles",
            "meaning": "Absolute retained capacity after cycling (mAh/g)",
            "value": None,
            "given_value_or_missing": "missing",
            "provenance_tier": "not_reported",
            "detail": "Cannot compute absolute retained capacity without C_initial (zero-fill refused).",
        })
    if mass_load and not any(q["dim_vector"] == [0.0, 2.0, 0.0, 0.0, 0.0, 0.0, 0.0] for q in quantities):
        not_reported_items.append({
            "item": "electrode_area",
            "meaning": "Geometric electrode area (m^2 or cm^2) needed to convert areal mass loading to total mass",
            "value": None,
            "given_value_or_missing": "missing",
            "provenance_tier": "not_reported",
            "detail": "Overall mass loading is reported without geometric electrode area or active-material mass fraction (zero-fill refused).",
        })
    if "error" in full_prose_low and any(q["label"] == "measurement_error_bound" for q in quantities):
        not_reported_items.append({
            "item": "error_std_dev",
            "meaning": "Exact standard deviation / error statistic definition behind the upper bound",
            "value": None,
            "given_value_or_missing": "missing",
            "provenance_tier": "not_reported",
            "detail": "Only an inequality upper bound on error is reported; exact standard deviation and statistical metric definition are not_reported.",
        })
    if "figure 2" in full_prose_low or "table 1" in full_prose_low:
        not_reported_items.append({
            "item": "figure_2_and_table_1_data",
            "meaning": "Referenced Figure 2 cycling-stability curves and Table 1 sample names",
            "value": None,
            "given_value_or_missing": "missing",
            "provenance_tier": "not_reported",
            "detail": "Text references Figure 2 and Table 1, but neither the figure data nor Table 1 is attached in /input.",
        })

    provenance_summary = {
        "reported_in_text": [f"{q['label']}={q['reported_value']} ({q['locator']})" for q in quantities],
        "context_inferred": [f"{c['symbol']}={format_exact_sci(c['si_value'])} {c['si_unit']}" for c in context_inferred_items],
        "not_reported": [n["item"] for n in not_reported_items],
    }

    return {
        "quantities": quantities,
        "dimensional_compatibility_checks": compat_checks,
        "context_inferred": context_inferred_items,
        "not_reported": not_reported_items,
        "provenance_summary": provenance_summary,
    }


def _topological_order(equations: list[Any]) -> list[Any]:
    """Order equations so LHS definitions evaluate before downstream dependents."""
    by_id = {eq.formula_id: eq for eq in equations}
    visited: set[str] = set()
    visiting: set[str] = set()
    ordered: list[Any] = []

    def _visit(fid: str) -> None:
        if fid in visited or fid in visiting or fid not in by_id:
            return
        visiting.add(fid)
        for dep in by_id[fid].depends_on:
            dep_fid = dep.split(":", 1)[0]
            _visit(dep_fid)
        visiting.remove(fid)
        visited.add(fid)
        ordered.append(by_id[fid])

    for eq in equations:
        _visit(eq.formula_id)
    return ordered


def audit_equations(
    equations: list[Any],
    symbol_entries: dict[str, Any],
) -> tuple[dict[str, dict[str, Any]], list[EquationAuditRec]]:
    """Run 7-base SI homogeneity audit, chained SI recomputation, and asymptotic probes."""
    sym_dims: dict[str, DimVec | None] = {}
    si_vals: dict[str, float] = {}
    symbol_si_meta: dict[str, dict[str, Any]] = {}

    for sym_key, entry in symbol_entries.items():
        parsed_u = parse_unit_spec(entry.unit)
        if parsed_u.valid:
            sym_dims[sym_key] = parsed_u.dim
            si_label = parsed_u.dim.format_label()
            si_vec = parsed_u.dim.to_float_list()
        else:
            sym_dims[sym_key] = None
            si_label = "unknown"
            si_vec = None

        si_numeric: float | None = None
        if entry.value is not None and parsed_u.valid:
            si_numeric = float(entry.value) * parsed_u.scale + parsed_u.affine_offset
            si_vals[sym_key] = si_numeric
        elif entry.value is not None and not parsed_u.valid:
            si_numeric = float(entry.value)
            si_vals[sym_key] = si_numeric

        symbol_si_meta[sym_key] = {
            "si_label": si_label,
            "si_vector": si_vec,
            "si_value": si_numeric,
            "si_scale": parsed_u.scale if parsed_u.valid else None,
            "affine_offset": parsed_u.affine_offset if parsed_u.valid else 0.0,
        }

    # Evaluate equations in dependency order while returning final audits in original equation order
    explicit_case_vals: set[str] = {
        sk for sk, ent in symbol_entries.items() if getattr(ent, "value_from_case_json", False)
    }
    computed_lhs_map: dict[str, tuple[str, float, DimVec | None]] = {}
    audit_by_id: dict[str, EquationAuditRec] = {}

    for eq in _topological_order(equations):
        issues: list[DimIssueRec] = []
        missing_units: set[str] = set()

        if "=" not in eq.infix_expr or eq.role == "constraint_inequality":
            audit_by_id[eq.formula_id] = EquationAuditRec(
                formula_id=eq.formula_id,
                si_status="structural_only",
                lhs_si="n/a",
                rhs_si="n/a",
                numeric_status="not_applicable_inequality_or_expr",
            )
            continue

        segs = [s.strip() for s in eq.infix_expr.split("=") if s.strip()]
        if len(segs) < 2:
            audit_by_id[eq.formula_id] = EquationAuditRec(
                formula_id=eq.formula_id,
                si_status="parse_error",
                lhs_si="unknown",
                rhs_si="unknown",
                issues=[DimIssueRec("EXPRESSION_PARSE_ERROR", "empty_equality_side")],
                numeric_status="blocked_parse_error",
            )
            continue

        try:
            seg_nodes = [parse_expression(seg) for seg in segs]
        except Exception as exc:
            audit_by_id[eq.formula_id] = EquationAuditRec(
                formula_id=eq.formula_id,
                si_status="parse_error",
                lhs_si="unknown",
                rhs_si="unknown",
                issues=[DimIssueRec("EXPRESSION_PARSE_ERROR", str(exc))],
                numeric_status="blocked_parse_error",
            )
            continue

        rhs_node = seg_nodes[1]
        rhs_raw = segs[1]
        seg_dims = [_eval_dim_tree(n, sym_dims, issues, missing_units) for n in seg_nodes]
        lhs_dim, rhs_dim = seg_dims[0], seg_dims[1]

        # If LHS is a single symbol without explicit unit, infer its dimension from verified RHS
        if lhs_dim is None and eq.lhs_symbol and rhs_dim is not None and not issues:
            lhs_dim = rhs_dim
            seg_dims[0] = rhs_dim
            sym_dims[eq.lhs_symbol] = rhs_dim
            if eq.lhs_symbol in symbol_si_meta:
                symbol_si_meta[eq.lhs_symbol]["si_label"] = rhs_dim.format_label()
                symbol_si_meta[eq.lhs_symbol]["si_vector"] = rhs_dim.to_float_list()
            missing_units.discard(eq.lhs_symbol)

        # Verify dimensional equivalence across ALL adjacent equality segments (supports a = b = c!)
        for idx in range(len(seg_dims) - 1):
            d_left, d_right = seg_dims[idx], seg_dims[idx + 1]
            if d_left is not None and d_right is not None and d_left != d_right:
                ratio = d_left / d_right
                issues.append(
                    DimIssueRec(
                        "LHS_RHS_DIM_MISMATCH",
                        f"Segment {idx} ({d_left.format_label()}) != Segment {idx + 1} ({d_right.format_label()}); "
                        f"mismatch ratio = {ratio.format_label()}.",
                    )
                )

        if issues:
            si_status = "inhomogeneous_fail"
        elif missing_units or any(d is None for d in seg_dims):
            si_status = "undetermined_missing_unit"
        else:
            si_status = "homogeneous_pass"

        # Numerical evaluation (blocked on dim mismatch or missing inputs; never zero-filled!)
        rhs_syms = [s for s in eq.symbols_referenced if s != eq.lhs_symbol]
        asymptotics = _probe_asymptotics(rhs_raw, rhs_node, rhs_syms, si_vals)
        paper_si = si_vals.get(eq.lhs_symbol) if eq.lhs_symbol else None
        paper_loc = ""
        paper_kind = "reported_in_text" if paper_si is not None else ""
        if eq.lhs_symbol and eq.lhs_symbol in symbol_entries:
            lhs_ent = symbol_entries[eq.lhs_symbol]
            if paper_si is not None:
                paper_loc = getattr(lhs_ent, "source_locator", "")
            elif getattr(lhs_ent, "illustrative_prose_value", None):
                ipv = lhs_ent.illustrative_prose_value
                ipv_val = ipv.get("value")
                ipv_unit = str(ipv.get("unit") or lhs_ent.unit or "")
                pu_ipv = parse_unit_spec(ipv_unit)
                if ipv_val is not None:
                    paper_si = float(ipv_val) * pu_ipv.scale + pu_ipv.affine_offset if pu_ipv.valid else float(ipv_val)
                    paper_loc = str(ipv.get("locator") or "")
                    paper_kind = "illustrative_prose_value"

        chained_deps = [
            f"{s}<-{computed_lhs_map[s][0]}"
            for s in rhs_syms
            if s in computed_lhs_map and s not in explicit_case_vals
        ]

        if si_status == "inhomogeneous_fail":
            audit_by_id[eq.formula_id] = EquationAuditRec(
                formula_id=eq.formula_id,
                si_status=si_status,
                lhs_si=lhs_dim.format_label() if lhs_dim is not None else "unknown",
                rhs_si=rhs_dim.format_label() if rhs_dim is not None else "unknown",
                issues=issues,
                numeric_status="blocked_dim_mismatch",
                paper_reported_si=paper_si,
                chained_dependencies=chained_deps,
                asymptotics=asymptotics,
            )
            continue

        # Assemble evaluation environment: explicit case.json inputs + exact chained upstream SI values
        eval_env = dict(si_vals)
        for sym_c, (_src_fid, val_c, _dim_c) in computed_lhs_map.items():
            if sym_c not in explicit_case_vals:
                eval_env[sym_c] = val_c

        missing_vals: set[str] = set()
        recomputed: float | None = None
        num_status = "blocked_missing_inputs"
        rhs_evals: list[float] = []
        try:
            for seg_idx, s_node in enumerate(seg_nodes[1:], start=1):
                seg_missing: set[str] = set()
                seg_val = _eval_num_tree(s_node, eval_env, seg_missing)
                if seg_val is not None and not seg_missing:
                    if not math.isfinite(seg_val):
                        raise ValueError("non_finite_result")
                    rhs_evals.append(seg_val)
                elif seg_idx == 1:
                    missing_vals |= seg_missing
            if rhs_evals:
                recomputed = rhs_evals[0]
                missing_vals.clear()
                num_status = "computed_chained_si" if chained_deps else "computed_exact_si"
                if len(rhs_evals) >= 2 and not math.isclose(rhs_evals[0], rhs_evals[1], rel_tol=1e-4, abs_tol=1e-12):
                    issues.append(
                        DimIssueRec(
                            "CHAINED_EQUALITY_NUMERIC_MISMATCH",
                            f"Multi-equality segments disagree numerically: {format_exact_sci(rhs_evals[0])} vs {format_exact_sci(rhs_evals[1])}.",
                        )
                    )
            else:
                num_status = "blocked_missing_inputs"
        except (ZeroDivisionError, ValueError, OverflowError) as exc:
            num_status = f"domain_singularity:{exc}"
            recomputed = None

        rel_diff: float | None = None
        discrepancy_attr = ""
        num_anom: dict[str, Any] | None = None
        if recomputed is not None and paper_si is not None and abs(recomputed) > 0.0:
            rel_vs_recomp_pct = abs(recomputed - paper_si) / abs(recomputed) * 100.0
            rel_vs_paper_pct = (abs(recomputed - paper_si) / abs(paper_si) * 100.0) if abs(paper_si) > 0.0 else rel_vs_recomp_pct
            rel_diff = round(rel_vs_paper_pct, 6)
            if rel_vs_recomp_pct > 0.1:
                kind_lbl = "numeric_discrepancy_in_illustrative_prose" if paper_kind == "illustrative_prose_value" else "numeric_discrepancy_vs_reported"
                discrepancy_attr = f"{kind_lbl} ({rel_vs_paper_pct:.3f}% > rounding tolerance)"
                num_anom = {
                    "code": "NUMERIC_DISCREPANCY_EXCEEDS_ROUNDING",
                    "formula_id": eq.formula_id,
                    "recomputed_si": recomputed,
                    "recomputed_si_formatted": format_exact_sci(recomputed),
                    "prose_value_si": paper_si,
                    "prose_locator": paper_loc or "reported",
                    "paper_reported_kind": paper_kind,
                    "relative_diff_pct": round(rel_vs_paper_pct, 4),
                    "detail": (
                        f"Recomputed exact SI value ({format_exact_sci(recomputed)} {rhs_dim.format_label() if rhs_dim else ''}) "
                        f"differs from {paper_loc or 'reported'} value ({paper_si:g}) by {rel_vs_paper_pct:.3f}% "
                        f"(> 0.1% rounding tolerance); cannot be dismissed as rounding."
                    ),
                }
            else:
                discrepancy_attr = "consistent"
        elif recomputed is not None:
            discrepancy_attr = "exact_si_recomputed"
        elif missing_vals:
            discrepancy_attr = "missing_inputs"

        intermediates, sym_derivs, eyring_arr = _analyze_symbolic_and_intermediates(
            eq, rhs_raw, rhs_node, rhs_syms, eval_env, recomputed
        )

        if recomputed is not None and eq.lhs_symbol:
            computed_lhs_map[eq.lhs_symbol] = (eq.formula_id, recomputed, rhs_dim)
            if eq.lhs_symbol in symbol_entries and symbol_entries[eq.lhs_symbol].value is None:
                symbol_entries[eq.lhs_symbol].derived_si_value = recomputed
                if symbol_entries[eq.lhs_symbol].value_origin == "not_reported":
                    symbol_entries[eq.lhs_symbol].value_origin = "derived_recomputed"
                if symbol_entries[eq.lhs_symbol].provenance_tier == "not_reported":
                    symbol_entries[eq.lhs_symbol].provenance_tier = "context_inferred"

        comp_flag = "recomputed" if recomputed is not None else "not_computable"
        audit_by_id[eq.formula_id] = EquationAuditRec(
            formula_id=eq.formula_id,
            si_status=si_status,
            lhs_si=lhs_dim.format_label() if lhs_dim is not None else "unknown",
            rhs_si=rhs_dim.format_label() if rhs_dim is not None else "unknown",
            issues=issues,
            numeric_status=num_status,
            computability_flag=comp_flag,
            recomputed_si=recomputed,
            recomputed_si_formatted=format_exact_sci(recomputed),
            recomputed_unit=(rhs_dim.format_label() if rhs_dim is not None else ""),
            paper_reported_si=paper_si,
            paper_reported_locator=paper_loc,
            paper_reported_kind=paper_kind,
            relative_diff_pct=rel_diff,
            discrepancy_attribution=discrepancy_attr,
            numeric_anomaly=num_anom,
            intermediates=intermediates,
            symbolic_derivatives=sym_derivs,
            eyring_arrhenius=eyring_arr,
            chained_dependencies=chained_deps,
            missing_inputs=sorted(missing_vals),
            asymptotics=asymptotics,
        )

    ordered_audits = [audit_by_id[eq.formula_id] for eq in equations if eq.formula_id in audit_by_id]
    return symbol_si_meta, ordered_audits

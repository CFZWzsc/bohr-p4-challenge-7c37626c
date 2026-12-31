"""4-topology case discovery, multi-format corpus & parameter-table ingestion, and hygiene utilities."""
from __future__ import annotations

import csv
import html
import io
import json
import re
import xml.etree.ElementTree as ET
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

_TEXT_SUFFIXES = frozenset({
    ".md", ".txt", ".tex", ".xml", ".mml", ".html", ".htm",
    ".csv", ".tsv", ".json", ".yaml", ".yml",
})
_SKIP_BASENAMES = frozenset({
    "case.json", "input.json", "task.md", "task.txt", "target-fields.json",
})
_README_BASENAMES = frozenset({"readme.md", "readme.txt"})
_TEMPLATE_STEM_TOKENS = frozenset({
    "example", "template", "overlay", "judgement", "judgment", "schema", "scaffold",
})
_METRIC_NOISE_WORDS = frozenset({
    "times", "and", "or", "it", "this", "that", "which", "they", "we", "there", "here", "both", "each",
})
_SHELL_LINE_RE = re.compile(r"^\s*(?:\$\s*)?(?:python3?|bash|sh|pip3?|cd|ls|cat|grep|sed|awk|curl|wget)\b", re.IGNORECASE)
_DOI_PATTERN = re.compile(r"\b(10\.\d{4,9}/[A-Za-z0-9._;()/:+-]+)")
_HOST_WIN_PATH_RE = re.compile(r"[A-Za-z]:\\[^\s\"',;\]})]+")
_HOST_UNIX_HOME_RE = re.compile(r"/(?:Users|home)/[A-Za-z0-9_.-]+/[^\s\"',;\]})]+")
_ELLIPSIS_RE = re.compile(r"(?:\.{3,}|…+)")
_FORBIDDEN_RESIDUE_TOKENS: tuple[str, ...] = (
    "【待精译锚点】",
    "baseline_scaffold",
    "No defect-driven entries",
    '"c11_state":"fallback"',
    '"c11_state": "fallback"',
)
_METRIC_LEAD_STOPS = frozenset({
    "the", "a", "an", "and", "or", "with", "for", "of", "in", "on", "at", "by", "from",
    "across", "reported", "measured", "observed", "showed", "check", "where", "under",
})
_METRIC_UNITS_PAT = (
    r"(?:%|cycles?|nm|µm|μm|um|mm|cm|m\^?2/s|m\^?3/s|m|km|kg|mg/cm\^?2|mg/cm2|mg|µg|g|"
    r"Pa\*s/m\^?3|mPa\*s|Pa\*s|kPa|MPa|GPa|Pa|°C|degC|K|kJ/mol|J/mol|J/K|J|eV|"
    r"W|mW|V|mV|A/g|mA|A|Hz|kHz|MHz|GHz|s|ms|min|h|days?)"
)
_METRIC_LINE_RE = re.compile(
    r"\b(?P<name>(?:[A-Za-z][A-Za-z0-9_/-]*|[\u4e00-\u9fff]+)(?:\s+(?:[A-Za-z][A-Za-z0-9_/-]*|[\u4e00-\u9fff]+)){0,3})"
    r"\s*(?P<op>=|≈|≤|≥|<|>|:|±)\s*"
    rf"(?P<val>[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?(?:\s*(?:±\s*\d+(?:\.\d+)?)?\s*{_METRIC_UNITS_PAT})?)(?![A-Za-z])"
)
_VERBAL_METRIC_RE = re.compile(
    r"\b(?P<name>[A-Za-z][A-Za-z0-9_-]*(?:\s+[A-Za-z][A-Za-z0-9_-]*){0,3})\s+"
    r"(?P<op>was\s+below|was\s+above|was|is|were|retained|reached|achieved|reported\s+as|below|above|after|at)\s+"
    rf"(?P<val>[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?\s*{_METRIC_UNITS_PAT})(?![A-Za-z])",
    re.IGNORECASE,
)
_NUM_WITH_UNIT_RE = re.compile(
    r"^\s*(?P<num>[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s*(?P<unit>[^\s,;]{1,24})?\s*$"
)


@dataclass(frozen=True)
class PassageRec:
    passage_id: str
    source_file: str
    section: str
    text: str


@dataclass(frozen=True)
class ProseMetricRec:
    metric_name: str
    operator: str
    value_str: str
    source_file: str
    locator: str
    quote: str


@dataclass(frozen=True)
class ParamTableRow:
    symbol: str
    meaning: str
    value: float | None
    unit: str
    raw_value_str: str
    source_file: str
    locator: str
    quote: str


@dataclass(frozen=True)
class SourceDocument:
    rel_path: str
    kind: str
    raw_text: str
    plain_text: str
    priority: int


@dataclass
class LoadedCorpus:
    case_id: str
    case_obj: dict[str, Any]
    case_rel: str
    output_contract: dict[str, Any]
    task_instruction: str
    task_md_text: str
    documents: list[SourceDocument] = field(default_factory=list)
    passages: list[PassageRec] = field(default_factory=list)
    reported_metrics: list[ProseMetricRec] = field(default_factory=list)
    param_table_rows: list[ParamTableRow] = field(default_factory=list)
    source_dois: list[str] = field(default_factory=list)
    target_fields_raw: list[dict[str, Any]] = field(default_factory=list)
    parse_warnings: list[str] = field(default_factory=list)
    input_files: list[str] = field(default_factory=list)
    input_error: str = ""
    empty_case: bool = False
    compact_corpus: str = ""


def scrub_host_paths(text: str) -> str:
    """Replace host-specific filesystem paths with neutral container-relative paths."""
    if not text:
        return ""
    cleaned = _HOST_WIN_PATH_RE.sub(
        lambda m: "/app/" + m.group(0).replace("\\", "/").rsplit("/", 1)[-1],
        text,
    )
    return _HOST_UNIX_HOME_RE.sub(
        lambda m: "/app/" + m.group(0).rsplit("/", 1)[-1],
        cleaned,
    )


def scrub_forbidden_residues(text: str) -> str:
    """Strip any forbidden host paths or legacy scaffold residue markers."""
    cleaned = scrub_host_paths(str(text or ""))
    for tok in _FORBIDDEN_RESIDUE_TOKENS:
        if tok in cleaned:
            cleaned = cleaned.replace(tok, "")
    return cleaned


def clip_verbatim_quote(raw: str, max_chars: int = 240) -> str:
    """Clip a verbatim excerpt on word boundaries with zero ellipsis characters."""
    text = re.sub(r"\s+", " ", scrub_forbidden_residues(raw)).strip()
    text = _ELLIPSIS_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= max_chars:
        return text
    window = text[:max_chars]
    if max_chars < len(text) and text[max_chars].isalnum() and window[-1].isalnum():
        sep_idx = max(
            window.rfind(" "),
            window.rfind(";"),
            window.rfind(","),
            window.rfind("。"),
            window.rfind("，"),
        )
        if sep_idx >= max(8, int(max_chars * 0.45)):
            window = window[:sep_idx]
        else:
            window = re.sub(r"[A-Za-z0-9_]+$", "", window)
    return window.rstrip(" ,;:-/\\(").strip()


def clip_sentence_boundary(raw: str, max_chars: int = 550) -> str:
    """Clip non-quote prose strictly on sentence or clean clause boundaries with zero ellipsis."""
    text = re.sub(r"\s+", " ", scrub_forbidden_residues(raw)).strip()
    text = _ELLIPSIS_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= max_chars:
        return text
    window = text[:max_chars]
    sent_ends = [
        m.end()
        for m in re.finditer(r"(?:(?<!\d)\.(?=\s|$)|[!?。！？])", window)
    ]
    min_keep = max(24, int(max_chars * 0.40))
    for end_pos in reversed(sent_ends):
        if end_pos >= min_keep:
            return window[:end_pos].strip()
    clause_idx = max(window.rfind("; "), window.rfind("；"), window.rfind(": "))
    if clause_idx >= min_keep:
        return window[:clause_idx].rstrip(" ;:：；").strip()
    return clip_verbatim_quote(text, max_chars)


def extract_centered_quote(text: str, start: int, end: int, max_chars: int = 180) -> str:
    """Return a contiguous verbatim sentence or centered window containing text[start:end]."""
    if not text:
        return ""
    # Prefer the exact line/sentence span containing the match (skipping shell lines)
    for ln_m in re.finditer(r"[^\r\n]+", text):
        if ln_m.start() <= start and end <= ln_m.end():
            line_txt = ln_m.group(0)
            rel_s = start - ln_m.start()
            rel_e = end - ln_m.start()
            # Split line into sentence spans on punctuation not inside decimals
            boundaries = [0] + [sm.end() for sm in re.finditer(r"(?:(?<!\d)\.(?=\s+)|[!?。！？]\s*)", line_txt)] + [len(line_txt)]
            for b_i in range(len(boundaries) - 1):
                s_lo, s_hi = boundaries[b_i], boundaries[b_i + 1]
                if s_lo <= rel_s and rel_e <= s_hi:
                    cand = line_txt[s_lo:s_hi].strip()
                    if cand and not _SHELL_LINE_RE.match(cand) and len(cand) <= max_chars:
                        return clip_verbatim_quote(cand, max_chars)
                    # Center within this sentence if longer than max_chars
                    if cand:
                        target_txt = cand
                        m_off = max(0, rel_s - s_lo - (len(line_txt[s_lo:s_hi]) - len(line_txt[s_lo:s_hi].lstrip())))
                        m_end = min(len(target_txt), m_off + (end - start))
                        mid = (m_off + m_end) // 2
                        w_lo = max(0, min(m_off, mid - max_chars // 2))
                        w_hi = min(len(target_txt), max(m_end, w_lo + max_chars))
                        w_lo = max(0, min(w_lo, w_hi - max_chars))
                        if w_lo > 0 and target_txt[w_lo - 1].isalnum() and target_txt[w_lo].isalnum():
                            sp = target_txt.find(" ", w_lo, m_off + 1)
                            if sp != -1 and sp < m_off:
                                w_lo = sp + 1
                        if w_hi < len(target_txt) and target_txt[w_hi - 1].isalnum() and target_txt[w_hi].isalnum():
                            sp = target_txt.rfind(" ", m_end, w_hi)
                            if sp != -1 and sp >= m_end:
                                w_hi = sp
                        return clip_verbatim_quote(target_txt[w_lo:w_hi], max_chars)
            break
    # Fallback centered window over full text
    mid = (start + end) // 2
    w_lo = max(0, min(start, mid - max_chars // 2))
    w_hi = min(len(text), max(end, w_lo + max_chars))
    return clip_verbatim_quote(text[w_lo:w_hi], max_chars)


def _is_template_filename(fp: Path) -> bool:
    """Exclude example/template/schema stub files from scientific source ingestion."""
    base_low = fp.name.lower()
    if any(marker in base_low for marker in (".example.", ".template.", ".sample.", ".schema.")):
        return True
    if fp.suffix.lower() in {".json", ".yaml", ".yml"}:
        stem_tokens = set(re.split(r"[^a-z0-9]+", fp.stem.lower()))
        if stem_tokens & _TEMPLATE_STEM_TOKENS:
            return True
    return False


def _is_template_json_content(raw_txt: str) -> bool:
    """Detect schema/comment stub JSON objects that are not scientific data."""
    if not raw_txt.lstrip().startswith("{"):
        return False
    try:
        parsed = json.loads(raw_txt)
    except Exception:
        return False
    if not isinstance(parsed, dict) or not parsed:
        return False
    return any(
        str(k).startswith(("_comment", "_note", "_instruction", "_schema", "$schema"))
        for k in parsed.keys()
    )


def normalize_for_match(text: str) -> str:
    """Normalize text for whitespace-insensitive contiguous substring verification."""
    return re.sub(r"\s+", "", str(text or "")).replace("\u3000", "")


def is_verbatim_in_corpus(quote: str, compact_corpus: str) -> bool:
    """Verify quote is ellipsis-free and appears contiguously in input corpus."""
    if not quote or _ELLIPSIS_RE.search(quote):
        return False
    norm_q = normalize_for_match(quote)
    return len(norm_q) >= 4 and norm_q in compact_corpus


def _extract_contract_spec(case_obj: dict[str, Any]) -> dict[str, Any]:
    """Normalize output_contract from dict, path-typed dict, or list forms."""
    raw = case_obj.get("output_contract")
    match raw:
        case dict():
            return {str(k): v for k, v in raw.items()}
        case list():
            bound: dict[str, Any] = {}
            for item in raw:
                match item:
                    case str() if item.strip():
                        bound[item.strip()] = "string"
                    case dict():
                        key = item.get("name") or item.get("key") or item.get("field")
                        if key:
                            bound[str(key)] = item
            return bound
        case _:
            return {}


def _locate_case_descriptor(input_dir: Path | None, case_file: Path | None) -> tuple[Path | None, Path | None, str]:
    """Resolve case JSON and scan root across 4 input topologies."""
    if case_file is not None:
        if case_file.is_file():
            return case_file, case_file.parent, ""
        if case_file.is_dir():
            input_dir = case_file
        else:
            return None, None, f"missing_case_file:{case_file.name}"

    if input_dir is None or not input_dir.exists():
        return None, None, "missing_input_directory"

    if input_dir.is_file():
        return input_dir, input_dir.parent, ""

    for direct_name in ("case.json", "input.json"):
        cand = input_dir / direct_name
        if cand.is_file():
            return cand, input_dir, ""

    nested_files = [p for p in sorted(input_dir.rglob("*")) if p.is_file()]
    for preferred in ("case.json", "input.json"):
        matches = [p for p in nested_files if p.name.lower() == preferred]
        if matches:
            chosen = matches[0]
            return chosen, chosen.parent, ""

    return None, input_dir, "missing_case_json"


def _extract_pdf_text(path: Path) -> tuple[str, str]:
    """Extract PDF text using guarded optional readers with stdlib zlib fallback."""
    try:
        import fitz  # type: ignore
    except ImportError:
        fitz = None
    if fitz is not None:
        try:
            doc = fitz.open(str(path))
            chunks = [page.get_text("text") for page in doc]
            doc.close()
            joined = "\n\n".join(c.strip() for c in chunks if c.strip())
            if joined:
                return joined, ""
        except Exception:
            pass

    try:
        import pypdf  # type: ignore
    except ImportError:
        pypdf = None
    if pypdf is not None:
        try:
            reader = pypdf.PdfReader(str(path))
            chunks = [(pg.extract_text() or "").strip() for pg in reader.pages]
            joined = "\n\n".join(c for c in chunks if c)
            if joined:
                return joined, ""
        except Exception:
            pass

    try:
        blob = path.read_bytes()
        fragments: list[str] = []
        for match_obj in re.finditer(rb"stream\r?\n(.*?)endstream", blob, re.DOTALL):
            try:
                inflated = zlib.decompress(match_obj.group(1)).decode("latin-1", errors="replace")
            except Exception:
                continue
            lits = [
                m.group(0)[1:-1].replace("\\(", "(").replace("\\)", ")").replace("\\\\", "\\")
                for m in re.finditer(r"\((?:\\.|[^()\\])*\)", inflated)
            ]
            if lits:
                fragments.append(" ".join(lits))
        extracted = re.sub(r"[ \t]{2,}", " ", "\n\n".join(fragments)).strip()
        if extracted:
            return extracted, ""
        return "", f"scanned_or_empty_pdf:{path.name}"
    except Exception as exc:
        return "", f"pdf_read_error:{path.name}:{type(exc).__name__}"


def _looks_like_xml(text: str, rel_lower: str) -> bool:
    if rel_lower.endswith((".xml", ".mml")):
        return True
    head = text.lstrip()[:600]
    return any(
        marker in head
        for marker in ("<?xml", "<formula-set", "<article", "<disp-formula", "<mml:math", "<math ")
    )


def _doc_priority(rel_posix: str, is_xml: bool) -> int:
    low = rel_posix.lower()
    if "source-formulas" in low:
        return 0
    if "publisher-source" in low:
        return 1
    if is_xml:
        return 2
    if low.endswith((".tex", ".md")):
        return 3
    if low.endswith((".csv", ".tsv", ".txt", ".json")):
        return 4
    return 5


def _strip_xml_tags_to_prose(raw_xml: str) -> str:
    """Convert XML/JATS markup to readable prose paragraphs, stripping MathML blocks parsed separately."""
    body = re.sub(r"<!DOCTYPE[^>]*?(?:\[[^\]]*\])?>", " ", raw_xml, flags=re.IGNORECASE | re.DOTALL)
    body = re.sub(r"<(?:mml:)?math\b[^>]*>.*?</(?:mml:)?math>", " ", body, flags=re.IGNORECASE | re.DOTALL)
    body = re.sub(r"<disp-formula\b[^>]*>.*?</disp-formula>", "\n\n", body, flags=re.IGNORECASE | re.DOTALL)
    body = re.sub(r"</(?:p|title|sec|article-title|abstract|tr|li|caption)>", "\n\n", body, flags=re.IGNORECASE)
    body = re.sub(r"<[^>]+>", " ", body)
    body = html.unescape(body)
    paragraphs: list[str] = []
    for chunk in re.split(r"\n\s*\n", body):
        compact = re.sub(r"\s+", " ", chunk).strip()
        if len(compact) >= 10:
            paragraphs.append(compact)
    return "\n\n".join(paragraphs)


def _iter_paragraphs(plain_text: str) -> Iterator[tuple[str, str]]:
    """Yield (section_heading, paragraph_text) pairs, skipping tiny non-prose fragments."""
    current_sec = "body"
    for block in re.split(r"\n\s*\n", plain_text or ""):
        cleaned = re.sub(r"[ \t]+", " ", block).strip()
        if len(cleaned) < 10:
            continue
        first_line = cleaned.splitlines()[0].strip()
        if len(first_line) <= 100 and (first_line.startswith("#") or re.match(r"^\d+(?:\.\d+)*\.?\s+\S", first_line)):
            current_sec = first_line.lstrip("# ").strip()
        yield current_sec, cleaned


def _trim_metric_name(raw_name: str) -> str:
    words = raw_name.strip(" ,.;:()[]{}").split()
    while len(words) > 1 and words[0].lower() in _METRIC_LEAD_STOPS:
        words.pop(0)
    return " ".join(words)


def _code_fence_spans(text: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in re.finditer(r"```.*?```", text, re.DOTALL)]


def _in_spans(pos: int, spans: list[tuple[int, int]]) -> bool:
    return any(lo <= pos < hi for lo, hi in spans)


def _scan_reported_metrics(passages: list[PassageRec]) -> list[ProseMetricRec]:
    """Extract explicitly reported symbolic and verbal prose metrics with centered verbatim quotes."""
    out: list[ProseMetricRec] = []
    seen: set[tuple[str, str]] = set()
    for p in passages:
        fences = _code_fence_spans(p.text)
        for is_verbal, pat in ((False, _METRIC_LINE_RE), (True, _VERBAL_METRIC_RE)):
            for m in pat.finditer(p.text):
                if _in_spans(m.start(), fences):
                    continue
                # Skip matches inside shell command lines
                ln_start = p.text.rfind("\n", 0, m.start()) + 1
                ln_end = p.text.find("\n", m.end())
                ln_txt = p.text[ln_start : (len(p.text) if ln_end == -1 else ln_end)]
                if _SHELL_LINE_RE.match(ln_txt):
                    continue
                name = _trim_metric_name(m.group("name"))
                val = re.sub(r"\s+", " ", m.group("val")).strip()
                op = re.sub(r"\s+", " ", m.group("op")).strip()
                if not name or len(name) > 40 or len(val) > 32:
                    continue
                n_low = name.lower()
                if n_low in _METRIC_LEAD_STOPS or n_low in _METRIC_NOISE_WORDS:
                    continue
                if is_verbal:
                    toks = n_low.split()
                    if any(w in {"and", "or", "that", "which", "when", "while", "if", "than"} for w in toks):
                        continue
                    if toks[0] in _METRIC_NOISE_WORDS or toks[-1] in _METRIC_NOISE_WORDS:
                        continue
                key = (n_low, val.lower())
                if key in seen:
                    continue
                seen.add(key)
                centered_q = extract_centered_quote(p.text, m.start(), m.end(), 180)
                if not centered_q:
                    continue
                out.append(
                    ProseMetricRec(
                        metric_name=name,
                        operator=op,
                        value_str=val,
                        source_file=p.source_file,
                        locator=f"{p.source_file}#{p.passage_id}",
                        quote=centered_q,
                    )
                )
                if len(out) >= 36:
                    return out
    return out


def _parse_val_and_unit(raw_val: str, raw_unit: str) -> tuple[float | None, str]:
    rv = raw_val.strip()
    ru = raw_unit.strip()
    if not rv or rv.lower() in {"n/a", "na", "none", "null", "missing", "unreported", "not reported", "-", "—"}:
        return None, ru
    m = _NUM_WITH_UNIT_RE.match(rv)
    if m:
        try:
            num = float(m.group("num"))
        except ValueError:
            return None, ru
        inline_u = (m.group("unit") or "").strip()
        return num, (ru or inline_u)
    return None, ru


def _classify_table_cols(headers: list[str]) -> dict[str, int]:
    """Identify symbol/meaning/value/unit column indices from table headers."""
    idx_map: dict[str, int] = {}
    for i, h in enumerate(headers):
        hl = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", h.lower()).strip()
        if "sym" not in idx_map and any(k in hl for k in ("symbol", "var", "param", "符号", "变量", "参数")):
            idx_map["sym"] = i
        elif "meaning" not in idx_map and any(k in hl for k in ("meaning", "desc", "def", "name", "quantity", "含义", "定义", "名称")):
            idx_map["meaning"] = i
        elif "val" not in idx_map and any(k in hl for k in ("value", "val", "numeric", "measured", "given", "数值", "取值")):
            idx_map["val"] = i
        elif "unit" not in idx_map and any(k in hl for k in ("unit", "si", "dim", "单位", "量纲")):
            idx_map["unit"] = i
    return idx_map


def _extract_param_tables_from_doc(doc: SourceDocument) -> list[ParamTableRow]:
    """Harvest explicit numeric parameter tables from Markdown, CSV/TSV, and JATS XML."""
    rows_out: list[ParamTableRow] = []
    rel = doc.rel_path
    low = rel.lower()

    # 1. CSV / TSV files
    if low.endswith((".csv", ".tsv")):
        delim = "\t" if low.endswith(".tsv") else ","
        try:
            reader = list(csv.reader(io.StringIO(doc.raw_text), delimiter=delim))
        except Exception:
            reader = []
        if len(reader) >= 2:
            cmap = _classify_table_cols(reader[0])
            if "sym" in cmap and ("val" in cmap or "unit" in cmap):
                for r_idx, row in enumerate(reader[1:], start=2):
                    if cmap["sym"] >= len(row):
                        continue
                    sym = row[cmap["sym"]].strip(" `$")
                    if not sym or not re.match(r"^[A-Za-z][A-Za-z0-9_]*$", sym):
                        continue
                    meaning = row[cmap["meaning"]].strip() if ("meaning" in cmap and cmap["meaning"] < len(row)) else ""
                    rv = row[cmap["val"]].strip() if ("val" in cmap and cmap["val"] < len(row)) else ""
                    ru = row[cmap["unit"]].strip() if ("unit" in cmap and cmap["unit"] < len(row)) else ""
                    num, unit_s = _parse_val_and_unit(rv, ru)
                    rows_out.append(
                        ParamTableRow(
                            symbol=sym,
                            meaning=meaning,
                            value=num,
                            unit=unit_s,
                            raw_value_str=rv,
                            source_file=rel,
                            locator=f"{rel}#row{r_idx}",
                            quote=clip_verbatim_quote(" | ".join(c.strip() for c in row if c.strip()), 180),
                        )
                    )
        return rows_out

    # 2. Markdown pipe tables
    if not low.endswith((".xml", ".mml")):
        lines = doc.raw_text.splitlines()
        idx = 0
        t_num = 0
        while idx + 2 < len(lines):
            ln = lines[idx].strip()
            sep = lines[idx + 1].strip()
            if "|" in ln and "|" in sep and re.fullmatch(r"[\s|:-]+", sep):
                headers = [c.strip() for c in ln.strip("|").split("|")]
                cmap = _classify_table_cols(headers)
                t_num += 1
                idx += 2
                r_idx = 0
                while idx < len(lines) and "|" in lines[idx]:
                    r_idx += 1
                    cells = [c.strip() for c in lines[idx].strip().strip("|").split("|")]
                    if "sym" in cmap and cmap["sym"] < len(cells) and ("val" in cmap or "unit" in cmap):
                        sym = cells[cmap["sym"]].strip(" `$\\")
                        if re.match(r"^[A-Za-z][A-Za-z0-9_]*$", sym):
                            meaning = cells[cmap["meaning"]].strip() if ("meaning" in cmap and cmap["meaning"] < len(cells)) else ""
                            rv = cells[cmap["val"]].strip() if ("val" in cmap and cmap["val"] < len(cells)) else ""
                            ru = cells[cmap["unit"]].strip(" `$") if ("unit" in cmap and cmap["unit"] < len(cells)) else ""
                            num, unit_s = _parse_val_and_unit(rv, ru)
                            rows_out.append(
                                ParamTableRow(
                                    symbol=sym,
                                    meaning=meaning,
                                    value=num,
                                    unit=unit_s,
                                    raw_value_str=rv,
                                    source_file=rel,
                                    locator=f"{rel}#table{t_num}-r{r_idx}",
                                    quote=clip_verbatim_quote(lines[idx].strip(), 180),
                                )
                            )
                    idx += 1
                continue
            idx += 1
        return rows_out

    # 3. JATS XML <table-wrap> / <table>
    cleaned = re.sub(r"<!DOCTYPE[^>]*?(?:\[[^\]]*\])?>", "", doc.raw_text, flags=re.IGNORECASE | re.DOTALL)
    try:
        root = ET.fromstring(cleaned)
    except ET.ParseError:
        return rows_out

    t_idx = 0
    for tbl in root.iter():
        if tbl.tag.rsplit("}", 1)[-1].lower() != "table":
            continue
        t_idx += 1
        tr_list = [el for el in tbl.iter() if el.tag.rsplit("}", 1)[-1].lower() == "tr"]
        if len(tr_list) < 2:
            continue
        hdr_cells = [" ".join(c.itertext()).strip() for c in tr_list[0]]
        cmap = _classify_table_cols(hdr_cells)
        if "sym" not in cmap or ("val" not in cmap and "unit" not in cmap):
            continue
        for r_idx, tr in enumerate(tr_list[1:], start=1):
            cells = [" ".join(c.itertext()).strip() for c in tr]
            if cmap["sym"] >= len(cells):
                continue
            sym = cells[cmap["sym"]].strip()
            if not re.match(r"^[A-Za-z][A-Za-z0-9_]*$", sym):
                continue
            meaning = cells[cmap["meaning"]].strip() if ("meaning" in cmap and cmap["meaning"] < len(cells)) else ""
            rv = cells[cmap["val"]].strip() if ("val" in cmap and cmap["val"] < len(cells)) else ""
            ru = cells[cmap["unit"]].strip() if ("unit" in cmap and cmap["unit"] < len(cells)) else ""
            num, unit_s = _parse_val_and_unit(rv, ru)
            rows_out.append(
                ParamTableRow(
                    symbol=sym,
                    meaning=meaning,
                    value=num,
                    unit=unit_s,
                    raw_value_str=rv,
                    source_file=rel,
                    locator=f"{rel}#table{t_idx}-r{r_idx}",
                    quote=clip_verbatim_quote(" | ".join(c for c in cells if c), 180),
                )
            )
    return rows_out


def _parse_target_fields(path: Path) -> list[dict[str, Any]]:
    """Defensively parse optional target-fields.json without assuming mandatory subkeys."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    items = raw if isinstance(raw, list) else (raw.get("fields") or raw.get("target_fields") or [] if isinstance(raw, dict) else [])
    result: list[dict[str, Any]] = []
    for idx, entry in enumerate(items):
        if isinstance(entry, dict):
            fid = str(entry.get("field_id") or entry.get("id") or entry.get("name") or f"F{idx + 1:03d}")
            result.append({
                "field_id": fid,
                "label": str(entry.get("label") or entry.get("name") or fid),
                "definition": str(entry.get("definition") or entry.get("description") or ""),
                "expected_unit": str(entry.get("unit") or entry.get("expected_unit") or ""),
            })
        elif isinstance(entry, str) and entry.strip():
            result.append({"field_id": entry.strip(), "label": entry.strip(), "definition": "", "expected_unit": ""})
    return result


def load_corpus(input_dir: Path | None = None, case_file: Path | None = None) -> LoadedCorpus:
    """Discover descriptor and load all readable corpus documents and parameter tables cleanly."""
    case_path, scan_root, err = _locate_case_descriptor(input_dir, case_file)
    if err and case_path is None:
        return LoadedCorpus(
            case_id="",
            case_obj={},
            case_rel="",
            output_contract={},
            task_instruction="",
            task_md_text="",
            input_error=err,
        )

    assert case_path is not None and scan_root is not None
    try:
        parsed = json.loads(case_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return LoadedCorpus(
            case_id="",
            case_obj={},
            case_rel=case_path.name,
            output_contract={},
            task_instruction="",
            task_md_text="",
            input_error=f"malformed_case_json:{type(exc).__name__}",
        )

    if not isinstance(parsed, dict):
        return LoadedCorpus(
            case_id="",
            case_obj={},
            case_rel=case_path.name,
            output_contract={},
            task_instruction="",
            task_md_text="",
            input_error="non_object_case_json",
        )

    case_id = str(parsed.get("case_id") or parsed.get("id") or "").strip()
    contract = _extract_contract_spec(parsed)
    task_instruction = str(parsed.get("task_instruction") or parsed.get("prompt") or parsed.get("instruction") or "").strip()

    candidate_paths: list[Path] = []
    seen_resolved: set[Path] = set()
    roots = [scan_root]
    if input_dir is not None and input_dir.is_dir() and input_dir.resolve() != scan_root.resolve():
        art_top = input_dir / "artifacts"
        if art_top.is_dir():
            roots.append(art_top)

    for r in roots:
        for p in sorted(r.rglob("*")):
            if not p.is_file():
                continue
            rp = p.resolve()
            if rp in seen_resolved:
                continue
            seen_resolved.add(rp)
            candidate_paths.append(p)

    task_md_text = ""
    target_fields_raw: list[dict[str, Any]] = []
    docs: list[SourceDocument] = []
    warnings: list[str] = []
    input_files: list[str] = []

    has_non_readme_material = any(
        fp.name.lower() not in (_SKIP_BASENAMES | _README_BASENAMES)
        and not fp.name.lower().startswith("eq4_")
        and not _is_template_filename(fp)
        and (fp.suffix.lower() in _TEXT_SUFFIXES or fp.suffix.lower() == ".pdf")
        for fp in candidate_paths
    )

    for fp in candidate_paths:
        try:
            rel = fp.relative_to(scan_root).as_posix()
        except ValueError:
            rel = fp.name
        base_low = fp.name.lower()
        if _is_template_filename(fp):
            continue
        input_files.append(rel)

        if base_low in ("task.md", "task.txt"):
            try:
                task_md_text = fp.read_text(encoding="utf-8", errors="replace").strip()
            except Exception:
                pass
            continue
        if base_low == "target-fields.json":
            target_fields_raw = _parse_target_fields(fp)
            continue
        if base_low in _SKIP_BASENAMES:
            continue
        if base_low in _README_BASENAMES and has_non_readme_material:
            continue
        if base_low.startswith("eq4_"):
            continue

        suf = fp.suffix.lower()
        if suf == ".pdf":
            pdf_txt, warn = _extract_pdf_text(fp)
            if warn:
                warnings.append(warn)
            if pdf_txt:
                docs.append(SourceDocument(rel_path=rel, kind="pdf_text", raw_text=pdf_txt, plain_text=pdf_txt, priority=5))
            continue
        if suf not in _TEXT_SUFFIXES:
            continue

        try:
            raw_txt = fp.read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            warnings.append(f"read_error:{rel}:{type(exc).__name__}")
            continue
        if not raw_txt.strip():
            continue
        if suf == ".json" and _is_template_json_content(raw_txt):
            continue

        is_xml = _looks_like_xml(raw_txt, rel.lower())
        kind = "jats_mathml_xml" if is_xml else ("latex_markdown" if suf in {".md", ".tex"} else "text_material")
        plain = _strip_xml_tags_to_prose(raw_txt) if is_xml else raw_txt
        docs.append(
            SourceDocument(
                rel_path=rel,
                kind=kind,
                raw_text=raw_txt,
                plain_text=plain,
                priority=_doc_priority(rel, is_xml),
            )
        )

    docs.sort(key=lambda d: (d.priority, d.rel_path))

    passages: list[PassageRec] = []
    param_rows: list[ParamTableRow] = []
    dois_seen: set[str] = set()
    searchable_parts: list[str] = [task_instruction, task_md_text]
    for doc in docs:
        searchable_parts.append(doc.raw_text)
        searchable_parts.append(doc.plain_text)
        for m in _DOI_PATTERN.finditer(doc.raw_text):
            dois_seen.add(m.group(1).rstrip(".,;)"))
        param_rows.extend(_extract_param_tables_from_doc(doc))
        for sec, para in _iter_paragraphs(doc.plain_text):
            passages.append(
                PassageRec(
                    passage_id=f"P{len(passages) + 1:03d}",
                    source_file=doc.rel_path,
                    section=sec,
                    text=para,
                )
            )

    reported_metrics = _scan_reported_metrics(passages)
    empty_case = (len(parsed) == 0 and len(docs) == 0 and not task_instruction and not task_md_text)

    return LoadedCorpus(
        case_id=case_id,
        case_obj=parsed,
        case_rel=case_path.name,
        output_contract=contract,
        task_instruction=task_instruction,
        task_md_text=task_md_text,
        documents=docs,
        passages=passages,
        reported_metrics=reported_metrics,
        param_table_rows=param_rows,
        source_dois=sorted(dois_seen),
        target_fields_raw=target_fields_raw,
        parse_warnings=warnings,
        input_files=sorted(set(input_files)),
        input_error="",
        empty_case=empty_case,
        compact_corpus=normalize_for_match("\n".join(searchable_parts)),
    )

# MathML Hierarchy, Standard-State Scripts, and `<semantics>` Packaging

## 1. Authoritative Source Precedence

When auditing a scientific corpus under `/input`, `scripts/eqlib/mml_decoder.py` ingests formula trees in deterministic priority order:

1. `artifacts/source-formulas.xml` (or `.txt` MathML fixtures in offline demos)
2. `artifacts/publisher-source.xml` (full JATS publisher copy with section paragraphs and `<table-wrap>` parameter tables)
3. Explicit LaTeX math environments (`$$...$$`, `\[...\]`, `\begin{equation}`, `\begin{align}`) in Markdown, TeX, or plain text
4. Guarded PDF text layers (`fitz` -> `pypdf` -> stdlib `zlib` FlateDecode fallback)

Every XML stream is parsed exclusively through Python's standard library `xml.etree.ElementTree`. Before parsing, `<!DOCTYPE ...>` declarations are stripped and HTML/MathML named entities (`&minus;`, `&times;`, `&pi;`, `&Delta;`, `&mu;`, `&tau;`, `&eta;`, `&deg;`, `&dagger;`, `&Dagger;`, `&sum;`, `&int;`, `&part;`, etc.) are decoded to UTF-8 Unicode. Malformed or multi-root fragments fall back to synthetic wrapper containers or per-block extraction while logging a `parse_warning`.

## 2. Structural Fidelity & AST Outline Rules

- **Fraction, Radical & Matrix Grouping**: `<mfrac>` preserves exact numerator/denominator subtrees (`\frac{num}{den}` and `((num)/(den))`); `<msqrt>` and `<mroot>` preserve index arguments; `<mtable>`/`<mtr>`/`<mtd>` preserve matrix and piecewise rows without flattening.
- **Accents, Limits & Multi-Scripts**: `<mover>`, `<munder>`, `<munderover>`, and `<mmultiscripts>` preserve accents (`\bar`, `\hat`, `\vec`, `\tilde`, `\dot`) and summation/integral limits cleanly.
- **Bare Multi-Child `<math>` Recovery**: Publisher XML sometimes omits an enclosing `<mrow>` inside `<mml:math>`. Direct sibling nodes are automatically folded as an ordered horizontal sequence rather than dropping children.
- **Standard-State Superscripts vs. Exponents**: Superscript tokens such as `°`, `\circ`, `⊖`, `\ominus`, `‡`, `\ddagger`, `†`, `\dagger`, `'`, and `*` (plus superscript `0` on thermodynamic state symbols like `ΔG`, `ΔH`, `ΔS`, `E`, `K`, `μ`) bind into the canonical symbol name (e.g., `Delta_G_r_0`) instead of raising the quantity to power zero.
- **Differential Prefix Binding**: Adjacent `Δ` or `δ` prefixes followed by a variable token merge into a single compound identifier (`Delta_P`, `Delta_T`, `Delta_G`).
- **Preserved XML & Outline Emission**: Step 1 emits preserved `<mml:math>` XML, structural `tree_outline` (`mfrac(num=..., den=...)`), and a self-sufficient digest inside `/app/work/eq4_mml_manifest.md` (`<= 6,500 B`).

## 3. W3C MathML 4.0 `<semantics>` Archive

Each recovered formula is packaged into `/app/output/mathml_semantics.txt` under namespace `http://www.w3.org/1998/Math/MathML` containing:
- Presentation MathML subtree (preserving structural nesting)
- Balanced `application/x-tex` `<annotation>`
- Content MathML `<annotation-xml encoding="MathML-Content">` `<apply>` tree generated from the Pratt AST

Every emitted `<mml:math>` node passes 7 structural verification gates (well-formedness, namespace, `<semantics>`, TeX annotation, Content MathML, balanced TeX delimiters, formula ID) prior to serialization.

# Reference 01 — MathML & LaTeX Structural Normalization

## 1. Authoritative Source Hierarchy
When scientific articles provide publisher XML alongside prose or PDF renderings, always treat structural formula trees in the following priority order:
1. `artifacts/source-formulas.xml` — curated subset of article MathML formula nodes with original `id` and `<label>`.
2. `artifacts/publisher-source.xml` — complete JATS article XML supplying section hierarchy, paragraph context (`<p>`), tables, and DOIs.
3. Explicit LaTeX blocks (`$$...$$`, `\[...\]`, `\begin{equation}`) in Markdown, TeX, or extracted text layers.
4. OCR or visual inspection (only when neither XML nor text layers exist; always flagged as inferred).

Never flatten a MathML tree into a whitespace-joined linear string and treat that string as the equation: flattening turns `\frac{a+b}{c+d}` into `a+b c+d` and destroys denominator scope, exponent scope, and operator precedence.

## 2. Pure-Stdlib XML Parsing (`xml.etree.ElementTree`)
- Strip XML namespaces dynamically (`tag.rsplit("}", 1)[-1].lower()`) so `<mml:math>`, `<m:math>`, and default-namespace `<math xmlns="http://www.w3.org/1998/Math/MathML">` decode identically.
- Sanitize common named HTML/XML entities (`&nbsp;`, `&minus;`, `&times;`, `&deg;`, `&alpha;`..`&Omega;`) and remove DTD `<!DOCTYPE ...>` declarations before parsing with `ET.fromstring` so offline execution never attempts network DTD lookups.
- Never import `lxml` unguarded; stdlib `xml.etree.ElementTree` covers every required MathML dialect safely across all sandbox images.

## 3. Presentation MathML, Content MathML, and `<semantics>`
- **`<semantics>` containers**: The first child carries the canonical MathML tree (Presentation or Content), while sibling `<annotation encoding="application/x-tex">` carries publisher TeX. Decode the MathML tree as structural ground truth and retain the TeX annotation for readable display and cross-verification.
- **Fractions (`<mfrac>`)**: Always wrap numerator and denominator in explicit grouping parentheses in infix AST form: `((num)/(den))`.
- **Scripts (`<msub>`, `<msup>`, `<msubsup>`)**:
  - Distinguish mathematical exponentiation (`x^2`, `r^{-1}`) from chemical/physical state superscripts (`^\circ`, `^\ominus`, `^\ddagger`, `^\dagger`, `'`, `^*`). Standard-state markers modify the identifier name (e.g., `Delta_G_r_0`) rather than raising a symbol to a power.
  - Merge change/difference prefixes (`<mi>Δ</mi><mi>G</mi>`) into a single compound identifier (`Delta_G`) instead of multiplying `Delta * G`.
- **Radicals & Matrices (`<msqrt>`, `<mroot>`, `<mtable>`)**: Preserve root index and row/column delimiters (`\begin{matrix}...\end{matrix}`).
- **Implicit Multiplication**: Insert explicit `*` in infix expressions between adjacent operands (e.g. `R T -> R * T`, `6 \pi \eta -> 6 * pi * eta`), while keeping function application (`exp(...)`, `ln(...)`, `sin(...)`) bound to its argument.

## 4. Mandatory Formula Provenance Record
Every parsed equation must retain:
- `formula_id`: XML `id` attribute (or deterministic stem-indexed fallback)
- `label`: equation number such as `(1)` or `(2a)`
- `locator`: relative file path + `#formula_id`
- `source_kind`: `mathml_semantics`, `presentation_mathml`, `content_mathml`, or `latex_block`
- `ast_profile`: counts of fractions, scripts, radicals, matrices, and nesting depth
- `context_quote`: verbatim excerpt from the enclosing paragraph or section

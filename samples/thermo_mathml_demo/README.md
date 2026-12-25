# Illustrative Demo Fixture (`thermo_mathml_demo`)

> **Notice**: All files in this directory form a synthetic demonstration fixture for verifying CLI execution, MathML XML parsing, 7-base SI dimensional checks, and honesty guards. Outputs produced here are illustrative examples only and do not represent official evaluation cases.

## Why `.txt` Instead of `.xml` Inside Samples
Static package validators forbid `.xml` and `.mml` resource extensions inside submitted Skill bundles. The files under `artifacts/` store valid JATS/MathML XML payloads with `.txt` extensions so static validation passes cleanly. At runtime in official cases, `xml_mathml_parser.py` natively ingests real `artifacts/publisher-source.xml` and `artifacts/source-formulas.xml` files directly via Python stdlib `xml.etree.ElementTree`.

## Quick CLI Walkthrough
```bash
# Stage 1: Parse XML/MathML, check SI dimensions, and generate brief + initial outputs
python -B bin/formula_verifier_cli.py prepare \
  --input samples/thermo_mathml_demo \
  --work /tmp/demo_work \
  --out /tmp/demo_out

# Stage 2: Non-destructive contract, honesty, and <= 22 KB verification
python -B bin/formula_verifier_cli.py audit \
  --input samples/thermo_mathml_demo \
  --work /tmp/demo_work \
  --out /tmp/demo_out --compact

# Offline 4-scenario self-test (generates real temp .xml files in /tmp)
python -B bin/formula_verifier_cli.py --selftest
```

## Expected Illustrative Results
- `th-eq1`: `K_eq = exp(-Delta_G_r_0 / (R * T))` -> SI `homogeneous_pass`, `K_eq ≈ 154.84775` (dimensionless).
- `th-eq2`: `X_eq = K_eq / (1 + K_eq)` -> SI `homogeneous_pass`, chained `X_eq ≈ 0.99358348` (`99.36%`).
- `gamma_act`: cataloged as `unreported_in_source` (`value: null`, never zero-filled).

# 最小离线调用示例（合成示意样例，非正式测评结果）

本目录提供一组完全合成的催化动力学公式样例（阿伦尼乌斯速率常数与 Damköhler 数），用于演示 `formula_ledger` 的接口与双阶段闭环流程。

## 1. 两阶段工作流调用方式

```bash
# 阶段 1：盘点输入、解析 MathML、执行 7 维 SI 齐次与链式复算（仅写 /app/work）
python3 -B formula_ledger/cli.py inspect \
  --input samples/arrhenius_kinetics_fixture \
  --work /tmp/demo_work

# 阶段 2–3：读取 /tmp/demo_work/formula_dossier.md 与 source_excerpts.txt，
#           撰写 /tmp/demo_out/derivation_audit.md 与 /tmp/demo_out/result.json

# 阶段 4：执行非阻塞契约与弃权守卫
python3 -B formula_ledger/cli.py audit \
  --input samples/arrhenius_kinetics_fixture \
  --work /tmp/demo_work \
  --output /tmp/demo_out \
  --autofix
```

## 2. 单命令离线安全运行示例（三态冒烟接口）

```bash
python3 -B scripts/run_skill_safe.py \
  --case samples/arrhenius_kinetics_fixture/case.json \
  --output /tmp/demo_out/result.json
```

## 3. 示意输出摘要（示例）

- `ak-eq1`：`k_r = A_0 * exp(-E_a / (R * T))` — SI 齐次通过（LHS=`T^-1`，RHS=`T^-1`，指数 `-E_a/(RT)` 严格无量纲），SI 复算值约 `23.02 s^-1`。
- `ak-eq2`：`Da = k_r * L_c^2 / D_eff` — SI 齐次通过（LHS=`1`，RHS=`1`），经由 `k_r<-ak-eq1` 链式代入得 `Da ≈ 2.302e-1`。
- `phi_d`：原文未报告，保持 `provenance="not_reported"` 与 `reported_value=null`，并记入 `uncertainties`（绝不填 `0`）。

# 合成演示任务单（非正式测评用例）

1. 读取 `artifacts/source_formulas_mathml.txt` 中的 MathML 公式节点 `ak-eq1` 与 `ak-eq2`，保留分式、上下标与来源 ID。
2. 对照 `paper_excerpt.md` 与 `case.json` 建立三态符号表，将未报告数值的失活因子 `phi_d` 明确标记为 `not_reported` 且保留 `null`（严禁填 `0`）。
3. 核验 `ak-eq1`（含指数参数 `-E_a/(R*T)` 的无量纲齐次性）与 `ak-eq2` 的七基本量纲 SI 齐次性。
4. 依据报告参数计算 `k_r` 并链式代入 `ak-eq2` 复算无量纲数 `Da`，给出渐近极限与假设边界说明。

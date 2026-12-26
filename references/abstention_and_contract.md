# 缺失分支诚实弃权、动态契约适配与 22 KiB 序列化协议

本文档定义面向不完整快照的诚实弃权门禁、运行时契约适配规则与 `/app/output/result.json` 体积控制机制。

## 1. 缺失分支（无公式表示 / 无原始数据）诚实弃权协议

部分真实科研阅读案例的原快照既不包含 MathML/LaTeX 公式节点，也没有逐条预测表或可复算的原始测量数据。遇到此类分支必须遵守以下四条铁律：

1. **准确识别边界**：当 `inspect` 检测到 `formulas_extracted == 0`、`has_source_formulas_xml == false` 且 `raw_numeric_tables` 为空时，自动置 `missing_formula_branch = true`。
2. **仅核对已有事实**：仍然完整核查正文中明确写出的聚合指标、样本量、实验条件与引用位置，并给出逐字证据片段。
3. **如实降级状态**：凡任务要求依赖缺失公式或原始数据的推导/复算，最终 `status` 必须如实置为 `partial`（正文仍有部分可核对指标）或 `insufficient_evidence`（核心证据完全缺失），并在 `uncertainties` 中逐项登记 `missing_artifacts` 与人工接管建议。
4. **双禁红线**：
   - 严禁根据结论数值或领域常识**反推虚构公式**；
   - 严禁把 `not_reported` 的符号或缺失测量项**填为 `0` 或 `0.0`** 来强行跑通代入。

在第四步执行 `audit --autofix` 时，审校器会自动执行两项防线：
- 若 `missing_formula_branch == true` 但草稿错标 `status = "answered"`，自动降级为建议的 `partial` / `insufficient_evidence` 并追加结构化不确定性条目；
- 扫描 `result.json` 中所有标记为 `not_reported` 的符号，若被赋予数值 `0`/`0.0` 则立即在 `issues` 中报警拦截。

## 2. 运行时动态契约适配（`output_contract`）

`/input/case.json` 中的 `output_contract` 可能是对象字典（`{"field": "说明"}`）或字段列表（`[{"name": "field", "description": "..."}]`）。
- 必须以运行时实际读取到的键名为唯一权威，原样回填 `case_id` 并确保每个契约顶层键均有非 `null` 的结构化内容。
- 严禁先在第一轮写入空壳 `result.json`；应由 Agent 在第三步并行完成 `/app/output/derivation_audit.md` 与 `/app/output/result.json`，再由 `audit --autofix` 做非破坏性复核与补漏。

## 3. 逐字引文校验与 22,528 B 体积上限

- `evidence` 与 `claims` 中的 `quote` 须为输入语料中的连续逐字片段（建议 <= 220 字符），严禁跨句拼接或改写后冒充原文。
- `result.json` 的 UTF-8 字节数上限设定为 **`22,528 B`（22 KiB）**。超出上限时，序列化器先切换紧凑 JSON 分隔符，仅在仍超限时渐进裁剪次要长摘录字段，确保全部契约顶层键、核心公式、符号账本与不确定性条目完好无损；详细长文推导始终完整保留在 `/app/output/derivation_audit.md` 中，绝不被覆盖或截断。

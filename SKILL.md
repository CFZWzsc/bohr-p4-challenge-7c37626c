---
name: formula-ledger-audit
description: 解析科研文献中的出版商 XML/MathML 4.0 公式树、建立三态符号溯源账本、执行七基本量纲 SI 齐次代数与链式数值复算，并在缺少公式或原始数据分支上严格执行诚实弃权审校。
---

# 论文公式账本与量纲复算审校 Skill

面向真实学术文献的纯离线双阶段公式审校引擎：从 `/input` 中的 `artifacts/source-formulas.xml`、`artifacts/publisher-source.xml`、PDF 及文本材料无损解析 MathML 分式、上下标、根式、矩阵与来源 ID；以精确有理数七维 SI 向量 `[M, L, T, I, Theta, N, J]` 与多步拓扑代入完成量纲齐次性与数值复核；并针对“无公式表示/无原始数据”的缺失快照执行强制诚实弃权边界。

## 核心纪律

1. **首轮绝不预写空壳 `result.json`**：第一阶段仅在 `/app/work/` 生成结构化简报与摘录，确保 `/app/output/result.json` 由完整推理直接产出。
2. **缺失分支诚实弃权红线**：若简报提示 `missing_formula_branch: true`（原文快照缺少公式节点、逐条预测或可复算原始测量值），仅可核对正文明确给出的指标与实验条件；凡依赖缺失对象的推导或复算，必须如实标为 `partial` 或 `insufficient_evidence` 并列出 `missing_artifacts`，**严禁反推虚构公式，严禁将未报告变量填 `0`**。
3. **符号三态严格隔离**：区分 `reported_in_text`（附原文定位与逐字片段）、`context_inferred`（上下文或标准常数推断）与 `not_reported`（保留 `null`，绝不伪装成原文定义或零值）。
4. **严守四步快轨、零冗余探测**：禁止修改 `/input`，禁止执行 `ls`/`cat`/`head`/`wc`/`python3 -c` 单行脚本，禁止查阅 `/skills/weekly-skill/` 下的任何 `.py` 源码或 `/app/work/extracted_state.json`，禁止写临时复算脚本；第一阶段简报 `/app/work/formula_dossier.md` 已给出全部公式、7 维 SI 向量、12 位有效数字链式复算值与渐近极限，读完即刻落盘交付物。

## 五步标准闭环（5–6 轮稳定收口）

### 第 1 步：运行输入盘点与 MathML / SI 预审（仅写 `/app/work/`）

```bash
python3 -B /skills/weekly-skill/formula_ledger/cli.py inspect --input /input --work /app/work
```

脚本无损提取 XML/MathML 公式树（优先锁定 `source-formulas.xml` 节点 ID 并合并 `publisher-source.xml` 语境）、计算 7 维 SI 齐次性与链式代入值，产出 `/app/work/formula_dossier.md` 与 `/app/work/source_excerpts.txt`。

### 第 2 步：同一轮并行读取契约与预审材料

在同一轮并行调用 `read_file` 读取以下 4 个文件（不存在者跳过，无需额外探测）：
- `/input/case.json`（确认 `case_id` 与 `output_contract` 全部顶层键）
- `/input/task.md`（确认具体数学问题、推导范围与约束）
- `/app/work/formula_dossier.md`（完整公式 LaTeX、7 维 SI 向量、链式精确 SI 复算值、SymPy 极限与缺失分支警报）
- `/app/work/source_excerpts.txt`（带 `[P001]` 段号的原文逐字语境）

### 第 3 步：单独落盘深度审校报告 `/app/output/derivation_audit.md`

**不要再做额外探测或读代码**，先用单次 `write_file` 写入简明高信息量的 `/app/output/derivation_audit.md`（聚焦核心结论，避免单轮冗长超时）：
- **公式无损还原**：逐条列出公式编号、来源节点 ID、完整 LaTeX 与分式/上下标层级；
- **符号三态账本**：列明每个变量的定义、报告值、原单位、7 维 SI 向量、`reported_in_text / context_inferred / not_reported` 标签与原文定位；
- **分步推导与前提**：拆解代数变形依据、假设、近似阶数、边界条件及跨公式依赖；
- **量纲齐次与复算核验**：给出左右两端与超越函数参数的量纲对照、渐近极限检验，以及“论文报告值”与“SI 链式复算值”对照（缺值如实标无法代入）。

### 第 4 步：单独落盘结构化结果 `/app/output/result.json`

下一轮再用单次 `write_file` 写入紧凑结构化的 `/app/output/result.json`（严格控制在 **`<= 22,528 B`** 内，勿与报告合并同一轮输出）：
- 原样回填 `case_id`，覆盖 `output_contract` 声明的每一个顶层键且非 `null`；
- 正常完整可答案例置 `status = "answered"`；缺失公式或原始数据分支诚实置 `status = "partial"` 或 `"insufficient_evidence"`；
- 每条 `claims` 与 `evidence` 均绑定可逐字回查的 `source_id`、`location` 与 `quote`，所有未报告符号与缺失对象写入结构化 `uncertainties`。

### 第 5 步：执行非阻塞契约与弃权守卫（`--autofix`）

```bash
python3 -B /skills/weekly-skill/formula_ledger/cli.py audit --input /input --work /app/work --output /app/output --autofix
```

审校器**绝不覆盖** `/app/output/derivation_audit.md`，始终以退出码 `0` 返回，自动校验 `case_id`、补齐遗漏契约键、守卫 Case-3 弃权与反填零规则、校验 `result.json <= 22,528 B` 并按需补充机器可读 CSV 表（`formulas_catalog.csv`、`symbols_ledger.csv`、`dimensional_checks.csv`）。
- 收到 `"next_action": "STOP_AND_SUMMARIZE"` 时立即收尾并输出简洁中文总结；
- 若 `issues` 非空，仅针对具体问题修正一次后复跑 `audit --autofix`。

## 异常降级

输入目录缺失、空 `case.json`、损坏 XML 或无文本层扫描件均由工具链安全捕获，输出合法降级 `result.json`（`insufficient_evidence` 或 `input_error`）并保持退出码 `0`。

## 渐进式参考文档（按需查阅）

- MathML 4.0 语义树映射与跨公式依赖规范：[references/mathml_semantics_guide.md](references/mathml_semantics_guide.md)
- 七基本量纲 SI 代数、超越函数无量纲与链式复算细则：[references/si_dimension_and_recompute.md](references/si_dimension_and_recompute.md)
- 缺失分支诚实弃权、动态契约适配与 22 KiB 序列化协议：[references/abstention_and_contract.md](references/abstention_and_contract.md)

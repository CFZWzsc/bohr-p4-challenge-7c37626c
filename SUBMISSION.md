# SUBMISSION — 论文公式账本与量纲复算审校 Skill

## 好任务

科研文献中的核心数学关系通常嵌套在出版商 XML/MathML 的分式、复合上下标、根式与跨公式引用链中。一旦在阅读环节被粗暴拍平成单行文本，分子分母归属、指数作用域与符号下标极易失真；同时，不同论文的符号口径与单位体系并不统一，单靠人工回查极易漏检量纲不齐次或数量级换算错误。更棘手的是真实文献快照中还存在“不含公式表示或可复算原始数据”的残缺案例，若模型盲目反推公式或用 `0` 替代未报告参数，会产生极具误导性的虚假复算结论。因此，构建一套兼顾“MathML 无损结构还原、七维 SI 量纲代数学核验、链式数值复算与缺失分支诚实弃权”的专用阅读审校 Skill 具有直接科研复核价值。

## 好作品

本作品采用独立干净室模块化架构 `formula_ledger/`（零外部强依赖，纯 Python 标准库优先，可选 `lxml`/`fitz`/`pypdf`/`sympy` 均通过 `try ... except ImportError` 安全隔离）：

1. **`formula_ledger/mml_parser.py`（W3C MathML 4.0 与多格式提取器）**：基于结构模式匹配遍历 Presentation/Content MathML 与 `<semantics>`/`<annotation>`，优先锁定 `artifacts/source-formulas.xml` 中的公式节点 ID 并合并 `artifacts/publisher-source.xml` 的正文段落语境，同步支持 LaTeX 块、CSV 原始表及四级 PDF 文本回退提取。
2. **`formula_ledger/si_algebra.py`（有理数七维 SI 代数与拓扑复算器）**：使用 `fractions.Fraction` 表达 `[M, L, T, I, Theta, N, J]` 精确量纲向量，借助自研递归下降解析器检查等式两端、加减项及超越函数参数的量纲齐次性；通过多轮拓扑代入自动串联上游公式输出至下游公式，全程保留完整科学计数精度，且在缺少数值输入时严格拒算，绝不以 `0` 填补未知量。
3. **`formula_ledger/abstention_probe.py`（三态符号溯源与缺失分支探针）**：将符号严格区隔为 `reported_in_text`、`context_inferred` 与 `not_reported`，自动识别无公式表示/无原始数据的残缺快照并触发诚实弃权建议（`partial` / `insufficient_evidence`）。
4. **`formula_ledger/contract_auditor.py` 与 `formula_ledger/cli.py`（双阶段非破坏性审校闭环）**：第一阶段 `inspect` 仅写入 `/app/work/`（绝不预写空壳 `result.json`）；待 Agent 并行落盘 `/app/output/derivation_audit.md` 与 `/app/output/result.json` 后，第四步 `audit --autofix` 在不覆盖人工复核报告的前提下动态补齐契约键、执行反填零与缺失分支守卫、控制 `result.json <= 22,528 B` 并按需输出辅助 CSV 账本。

适用条件：离线 Python >= 3.10 环境；提供 `scripts/run_skill_safe.py` 适配三态冒烟校验，以及 `samples/arrhenius_kinetics_fixture/` 完整离线合成演示样例（仅用于说明接口流程，非正式评测输出）。

## 好效果

本包不捏造任何评测分数或对比数值，最终质量增益、效率增益与对照结论以平台在相同固定案例上对基础 Agent 与加载本 Skill 的 Agent 实测记录为准。设计上可被复核人员直接检验的改进锚点包括：

- **公式结构可核验**：每条提取公式均保留原始节点 ID、标签、无损 LaTeX 及结构标志，可逐节点对照原 XML；
- **量纲与链式复算确定性**：纯确定性有理数 SI 向量检验与高精度科学计数复算消除人工换算误差与小数截断归零陷阱；
- **缺失分支零幻觉**：对缺少公式节点与原始数据的案例自动触发 `partial`/`insufficient_evidence` 状态与显式 `missing_artifacts` 诊断，防止反推公式或零值填充污染科研结论；
- **稳健契约交付**：离线三态（正常/缺失路径/空对象）与本地沙盒回放均保证退出码 `0`、契约键完整且 `result.json` 严格不超过 `22,528 B`。

---

## 包内资源清单

| 路径 | 职责 |
|---|---|
| `SKILL.md` | 核心指令集、四步执行闭环与缺失分支红线 |
| `formula_ledger/` | 干净室核心引擎（`mml_parser.py`、`si_algebra.py`、`abstention_probe.py`、`contract_auditor.py`、`cli.py`） |
| `scripts/run_skill_safe.py` | 离线单案例与三态冒烟安全入口 |
| `references/` | MathML 4.0 语义、七维 SI 代数与诚实弃权协议参考文档 |
| `samples/arrhenius_kinetics_fixture/` | 阿伦尼乌斯热活化与 Damköhler 数合成演示样例（示意用途） |
| `environment/resources.yaml` | 运行时环境与离线约束声明 |

# 作品说明 — 论文公式层级保真与分轮量纲推导审计技能（`equation-dim-audit`）

## 好任务

科研文献阅读中的数学推导核验高度依赖完整公式树结构（分式嵌套、复合上下标、标准态上标、根式、矩阵与算符上下限）以及严格的量纲与参数溯源。传统线性文本抽取往往会破坏 `<mfrac>`、`<msup>`、`<msub>`、`<msubsup>` 层级，导致分子分母错配或幂次丢失；而无约束对话推理容易混淆原文定义与领域常识、漏检量纲失配与超越函数无量纲约束，更会在缺少公式节点或原始数据的研究快照上强行反推公式或把未知参数填为 `0`。本作品面向高可信科研公式复核，构建一套离线、可复跑、结合确定性符号/量纲引擎与分轮深度推导的透明审校工作流。

## 好作品

本作品以统一命令行入口 `scripts/run_skill.py` 与独立核心库 `scripts/eqlib/` 实现 **首轮完备三步协同审计架构（Run -> Enrich -> Finalize）**：

1. **第一步 `run`（别名 `extract`：无损 MathML 解码、七维 SI 校验与首轮完整交付）**：
   - `scripts/eqlib/corpus_loader.py` 兼容四类输入路径拓扑（`case.json`、`input.json`、嵌套目录及 `--case`），跳过模板/示例 JSON，除解析 JATS/MathML XML、LaTeX、Markdown 与受保护 PDF 文本层外，自动抽取 Markdown/CSV/XML 数值参数表。
   - `scripts/eqlib/mml_decoder.py` 仅依赖标准库 `xml.etree.ElementTree` 解析全部 MathML 节点（含 `<mfrac>`、`<msup>`、`<msub>`、`<msubsup>`、`<msqrt>`、`<mroot>`、`<mtable>`、`<mover>`、`<munder>`、`<munderover>`），保留原始 XML 子树与结构化 AST 大纲，区分标准态上标与数值幂次，识别跨式依赖链，并合成通过七项结构校验的 W3C MathML 4.0 `<semantics>` 双视图文件。
   - `scripts/eqlib/si_pratt.py` 与 `scripts/eqlib/provenance_ledger.py` 基于有理数七维量纲向量 `[M, L, T, I, Theta, N, J]` 与 Pratt 表达式/单位语法器，执行五项量纲法则检测、拓扑序链式 SI 复算（仅采用原文显式给出数值与无歧义 SI 定义常数，缺失即诚实标注 `missing_formula` / `not_computable`，严禁填零）及 `0+`/`+oo` 渐近行为探测。
   - `scripts/eqlib/chunk_planner.py` 与 `scripts/eqlib/contract_pipeline.py` 首轮即直接输出完整 `status="answered"` 的 `/app/output/result.json`（`100..19,000 B`）及全部 8 类伴随产物，同时生成内置完整公式、原文引文与可直接复用 JSON 模板的 `<= 6,500 B` 自完备摘要清单 `/app/work/eq4_mml_manifest.md`。
2. **第二步双小文件并行增补（`/app/work/eq4_enrichment.json <= 8,500 B` + `/app/work/eq4_derivation_notes.md <= 3,500 B`）**：
   - Agent 仅阅读 `/app/work/eq4_mml_manifest.md` 后，同轮分别写入纯结构化精简 JSON（`eq4_enrichment.json`，含逐式推导、符号量纲复核、居中逐字引文校验的 `prose_metric_checks`、`claims`、`uncertainties`）与独立推导附录（`eq4_derivation_notes.md`，由 `finalize --autofix` 自动拼接进 `/app/output/derivation_report.md`）。
3. **第三步 `finalize --autofix`（无损回退、交叉校验与诚实弃权守卫）**：
   - `scripts/eqlib/contract_pipeline.py` 将有效增补与首轮确定性 MathML/SI 结论交叉比对，拦截伪造公式、缺失参数零值填充、非原文逐字引文、未落地 DOI、`/app/work` 文件名泄漏及残留占位符；若增补文件缺失、为空或损坏，无损完整保留首轮 `status="answered"` 全部交付物并以退出码 `0` 结束。

## 好效果

全部验证均基于离线内置回归套件与微流控 Hagen-Poiseuille 独立合成样例（`examples/demo-case/`，仅用于验证接口与工程稳定性，不冒充正式评测案例或虚构基准分）：

- **八场景端到端自检（`python3 -B -X utf8 /skills/weekly-skill/scripts/run_skill.py selftest`）**：覆盖首轮独立完备交付、增补缺失/损坏无损回退、单文件 `eq4_enrichment.json` 合流、耦合微流控三方程链式精确复算（`R_h` -> `Q` -> `tau_w = 12.0 Pa`）与未测量滑移长度 `beta_s = missing (null)` 保全、`exp(L)`/`L+t`/`v=L*t` 三类量纲陷阱捕获、缺失公式分支拦截伪造方程与零填、25 方程高负载紧缩、模板 JSON 过滤与热力学标准态复算。
- **代码卫生与静检**：全包纯标准库优先、可选第三方库（`sympy`/`pypdf`/`fitz`）均做异常降级保护，命令行顶层与入口均具备异常兜底退出码 `0`，通过 `pyflakes` 零未定义符号检查。

## 目录结构

- `SKILL.md`：技能规范与首轮完备三步执行规程
- `scripts/run_skill.py`：唯一命令行入口（`run` / `extract` / `finalize` / `selftest`）
- `scripts/eqlib/`：语料与参数表加载、MathML 层级解码、七维 SI Pratt 引擎、三态符号溯源、分片规划、契约合流与自检模块
- `references/`：MathML 层级规范、七维 SI 代数与极限、分轮契约协议、缺失弃权与容错手册
- `examples/demo-case/`：微流控层流耦合方程离线演示样例
- `environment/resources.yaml`、`environment/runtime.txt`、`LICENSE`：环境依赖清单与 MIT 许可

# MathML 符号解析与七维量纲核验套件 — 作品提交说明

## 好任务

学术文献中的核心定量关系往往编码在嵌套分式、复杂上下标、标准态标记与跨公式耦合链路中。日常科研阅读里，直接把公式拍平成纯文本或依赖通用对话模型做口头推演，极易触发四类失真：
- **层级塌缩**：分子分母范围错位、上下标与幂次混淆，或将出版社 XML 公式目录误作现成推导结论；
- **变量出处混杂**：把文献原文明确定义的物理量、语境推断项与完全未披露的参数混为一谈；
- **量纲与数量级失察**：难以系统拦截左右端量纲失衡、异量纲相加、超越函数自变量带量纲以及小量级物理常数舍入归零等问题；
- **缺失材料越界编造**：在原始快照本就不含公式表达、逐条预测或可复算数据时，擅自反推隐藏公式或将未知参数填 `0` 强行凑数。

本作品聚焦于“结构可保真、出处可溯源、量纲与耦合复算可复跑、缺失分支敢于诚实弃权”的离线工程闭环，使 Agent 在复杂论文公式核验场景中产出可供科研人员直接复核的证据化交付物。

## 好作品

本套件采用独立模块化目录结构（`mathml_symbolic_verifier/` + `bin/formula_verifier_cli.py` + `scripts/run_skill_safe.py` + `references/` + `samples/thermo_mathml_demo/`），全流程严格离线、只读 `/input` 且不产生字节码缓存：

1. **纯标准库 MathML 树解码与语料摄取（`xml_mathml_parser.py`）**：
   - 仅依靠 Python 标准库 `xml.etree.ElementTree`（零 `lxml` 依赖），命名空间无关地解析 `artifacts/source-formulas.xml` 与 `artifacts/publisher-source.xml` 中的 `<disp-formula>`、`<inline-formula>`、`<semantics>`/`<annotation>`、Presentation MathML（分式/上下标/标准态符号/根号/矩阵）与 Content MathML（`<apply>` 树），同步兼容受保护的 PDF 文本回退链与 LaTeX 公式块。
   - 自动将差量前缀（如 `ΔG`）与标准态上标（如 `°`、`‡`）保留为规范标识符，并记录每个公式的节点 ID、编号、AST 深度统计与段落原文语境；自动识别无公式节点与无原始数据的缺失分支并汇总原文已披露的显式指标。
2. **精确七基量纲代数与拓扑耦合复算（`dimension_algebra_check.py`）**：
   - 使用有理数 `Fraction` 表示 `[M, L, T, I, Theta, N, J]` 七个国际单位制基本量纲指数，内置递归下降复合单位解析器与纯 Python 表达式语法树核验器，自动检查等式两边一致、加减项同量纲、指数无量纲及 `exp/ln/log/sin/cos/erf` 自变量无量纲五大物理约束。
   - 在严格禁止未知量填 `0` 的前提下，支持多公式拓扑链路传播（将前式由显式输入算得的 SI 中间量带入后式复算并注明依赖来源），并用科学计数法保留完整有效数字；`sympy` 严格包裹在 `try...except ImportError` 内，可用时补充符号化简与 `0+`/`+oo` 渐近极限检验，缺失时无缝退回纯 Python 引擎。
3. **动态契约同步与非破坏性诚实审计（`honesty_contract_sync.py`）**：
   - 第一阶段（`prepare`）一次性输出 `extracted_equations.csv`、`symbol_provenance.csv`、`dimensional_verification.csv`、精简简报 `/app/work/formula_brief.md`（`<= 5.5 KB`）、可读摘录 `/app/work/source_digest.txt` 及契约齐全的初始 `result.json` 与 `derivation_report.md`。
   - 第二阶段（`audit --compact`）绝不覆盖 Agent 撰写的深度推导正文 `derivation_report.md`，专注核查 `case_id` 一致性、`output_contract` 顶层键完备性、缺失分支禁止误报 `answered`、禁止未报告符号填 `0`、禁止未依据 DOI，并在 `result.json` 超出 `22,528 B`（22 KB）时自动分级压缩确保契约完整。
4. **分模块参考手册与离线演示样例**：配套 5 份按需查阅的专题规范文档（`references/01–05_*.md`）与独立热力学 Van 't Hoff 耦合平衡演示样例（`samples/thermo_mathml_demo/`，仅作接口与流程示意，不冒充官方评测结果）。

**适用条件与边界**：面向离线本地文本/XML/PDF 材料的公式结构解析、符号溯源、量纲代数与数值复核；对无文本层的纯扫描件提示借助平台 OCR 工具并标注推断属性；遇到缺失公式或缺失原始数据的案例坚持诚实标明边界，绝不反推或补零。

## 好效果

以下全部校验均基于本机离线自检与受控回放实测（不编造任何平台评测分或外部榜单数据）：
- **四场景内置自检（`bin/formula_verifier_cli.py --selftest`）**：覆盖（1）运行时动态生成的真实 `publisher-source.xml` + `source-formulas.xml` 耦合热力学方程解析、七维 SI 齐次校验、链路精确复算与非破坏性二阶段审计；（2）异量纲求和与带量纲指数参数陷阱精准检出；（3）模拟缺失公式快照准确触发 `missing_formula_branch=True` 并拦截强标 `answered` 与伪造公式；（4）`result.json` 超限自动压至 `<= 22 KB` 及缺目录优雅降级。
- **三态健壮性验证**：通过 `scripts/run_skill_safe.py` 对 `normal`、`missing`、`empty` 三种输入状态执行自动化检查，均稳定以退出码 `0` 交付合法 JSON 与明确不确定性记录。
- **端到端沙盒回放验证**：在 `samples/thermo_mathml_demo` 耦合热力学样例（含显式未报告参数 `gamma_act`）上进行完整多轮沙盒回放，验证 `result.json` 契约零缺键、`<= 22 KB` 体积受控、未报告符号零填零，以及深度推导报告完整保留；正式评测表现将由平台在固定案例上与基础 Agent 公平对照产生。

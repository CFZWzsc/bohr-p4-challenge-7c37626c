# MathML 4.0 语义树映射与跨公式依赖规范

本文档说明 `formula_ledger/mml_parser.py` 在处理出版商 XML、公式节点子集与论文文本时的无损解析规则与人工复核要点。

## 1. 节点优先级与去重合并

当 `/input/artifacts/` 同时包含 `source-formulas.xml` 与 `publisher-source.xml` 时：
1. 优先读取 `source-formulas.xml` 中精选的公式容器（`<disp-formula>`、`<inline-formula>`、`<formula>`、`<equation>`），保留原始 `id` / `xml:id` / `source_id` 与 `<label>` 编号；
2. 再扫描 `publisher-source.xml`，若同一公式 ID 再次出现，将出版商全文中的段落语境补充写入 `context_excerpt` 并把双方定位同时记入 `all_locators`，避免公式重复计数；
3. 若 `publisher-source.xml` 中存在未列入子集的额外公式，一并提取并标注实际文件路径。

## 2. Presentation / Content / `<semantics>` 双轨保真

遵循 W3C MathML 4.0 树结构规范，所有 XML 命名空间前缀（如 `mml:`、`m:` 或默认命名空间）均归一化至局部标签名后递归映射：

| MathML 标签 | 语义含义 | 无损 LaTeX 映射 | 代数表达式映射 |
|---|---|---|---|
| `<mfrac>` | 分式 | `\frac{分子}{分母}` | `((num)/(den))` |
| `<msub>` | 下标符号 | `a_{b}` | 复合原子符号 `a_b`（如 `E_a`、`D_eff`） |
| `<msup>` | 上标/指数 | `a^{b}` | `((a)**(b))`；底数为 `e` 时转 `exp(b)` |
| `<msubsup>` | 同位上下标 | `a_{b}^{c}` | `((a_b)**(c))` |
| `<msqrt>` / `<mroot>` | 平方根 / n 次根 | `\sqrt{x}` / `\sqrt[n]{x}` | `sqrt(x)` / `((x)**(1/(n)))` |
| `<mtable>` / `<mtr>` / `<mtd>` | 矩阵与分段对齐表 | `\begin{matrix}...\end{matrix}` | 结构化行向量标记并置位 `has_matrix_or_table` |
| `<mfenced>` | 括号/分段花括号 | `\left( ... \right)` | 左 `{` 无右括号时置位 `has_piecewise` |
| `<semantics>` | 表现层 + 语义注释封装 | 优先表现层树，同时保留 `<annotation encoding="application/x-tex">` | 若两者存在语义分歧，于审校报告中显式并列核对 |
| `<apply>` + `<divide>`/`<times>`/`<power>` | Content MathML 算子树 | 按算子精确重建分式与乘幂 | 直接转为可求值表达式并置位 `has_content_mathml` |

## 3. 跨公式依赖与推导链标注

撰写 `/app/output/derivation_audit.md` 时，每条推导步骤须显式标出：
- **输入来源**：引用原始节点 ID（如 `artifacts/source-formulas.xml#eq1`）；
- **代数操作**：如移项、取对数、消元、泰勒展开至一阶；
- **假设与边界条件**：如理想气体假设、稳态近似、一维扩散几何因子 `2` 与三维 `6` 的区别；
- **跨式依赖**：若式 (2) 依赖式 (1) 的左端变量，须注明上游计算口径并在数值复核中写明是否进行链式代入。

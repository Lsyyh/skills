---
name: software-copyright-optimizer
description: >-
  Optimize Chinese software copyright (软著 / CPCC) registration materials from real codebases:
  diagnose AI/template boilerplate in existing .docx submissions, refactor source code cleanly
  without altering logic, rewrite comments into factual engineering decisions, draft evidence-backed
  manuals and 500-1300 char application descriptions, verify AST/functional equivalence, and build
  CPCC-compliant A4 Word documents. Use when preparing software copyright materials, polishing docs
  to pass substantive review, or fixing a CPCC amendment notice (补正通知书).
---

# Software Copyright Optimizer

优化和生成符合中国版权保护中心（CPCC）当前实质审查标准的软件著作权申请材料。核心原则：**只做基于真实代码证据的工程化整理，绝不更改核心业务逻辑，绝不虚构不存在的功能**。

## 1. Workflow Intent Routing

根据用户当前输入，路由至对应的工作模式（可串联或单独进入）：

| 模式 | 触发场景 | 核心动作 |
| :--- | :--- | :--- |
| **`Diagnose`**（体检诊断） | 已有代码或已提交被拒的 `.docx` | 扫描选材缺陷、AI 生成痕迹、格式硬伤与“三合一”偏差，输出诊断清单 |
| **`Optimize-Source`**（源程序重构与排版） | 准备源程序鉴别材料，或源码“模板化程度较高” | 复制副本 → 过滤选材 → 去痕重构 → 客观注释重写 → 验真 → 合规 `.docx` |
| **`Polish-Docs`**（申请表与说明书优化） | 编写/改写操作手册、设计说明书、500–1300 字功能描述 | 抽取代码事实 → 剔除 AI 营销空话 → 对齐截图、接口与参数 → 核对三合一一致性 |
| **`Correct`**（补正定向整改） | 收到官方补正通知书（含二次补正） | 逐条映射补正意见 → 确定根本原因 → 同步修订源码/文档 → 输出补正说明 |

## 2. Hard Rules & Confirmation Gates

### 不可违背的铁律
1. **只改副本，不动原仓**：所有源码筛选、重排、注释改写与脱敏均在独立临时副本目录完成，严禁直接覆盖用户生产仓库。
2. **零业务逻辑变更**：禁止修改算法公式、业务规则、校验阈值、状态机流转、接口路由、对外函数签名及返回结构；禁止引入语法或运行时 Bug。
3. **证据驱动写作**：说明书与申请表中的所有模块名、参数阈值、页面路径、字段说明必须在真实代码中有对应实现，严禁脑补或编造。

### 4 处强制人工确认门禁
在以下关键节点暂停并向用户确认，确认后方可进入下一阶段：
1. **元数据锁定**：确认软件**正式全称**与**版本号**（申请表、源程序页眉、说明书窗口截图与正文须一字不差）。
2. **选材与黑名单确认**：向用户展示拟纳入的业务模块顺序及排除文件列表（开源模板、纯 DDL/DTO、脚本工具、冗余样板）。
3. **重构或补正方案确认**：确认代码重构边界（尤其是 `Correct` 模式下针对补正通知的整改范围与文档替换策略）。
4. **交付前验收确认**：核对最终 Word 实测页数、渲染行数、首尾页截图效果及“三合一”一致性报告。

## 3. Step-by-Step Procedure

### Step 1: 诊断与信息锁定
- 阅读 [CPCC 2026 审查与三合一规范](./references/cpcc-2026-rules.md)，核对当前材料类型与官方要求差异。
- 若存在已提交的 `.docx` 或 `.pdf`，先抽取文本与页数/字体/页眉统计；若仅有源码仓库，列出目录结构与核心业务模块清单。
- 完成 **门禁 1（全称与版本）** 与 **门禁 2（选材范围）** 确认，并将待处理源码复制到独立工作副本。

### Step 2: 源程序去模板化重构与注释重写（`Optimize-Source` / `Correct`）
按需加载 [源程序重构与客观注释指南](./references/source-refactoring-guide.md)，分两阶段处理副本源码：
1. **结构去痕与去模板化**：
   - 将仅调用 1 次的 2~15 行微小私有 helper 内联回主流程；
   - 清理删改半成品留下的局部类型注解（含嵌套泛型）、未使用的 `typing` 导入、`@dataclass` 过度包装、内部多余判空与 `# pragma: no cover` / `# noqa` / 装饰 emoji；
   - 按实际业务主线重排文件，确保第 1 页开篇即见核心入口与业务逻辑，末尾收尾于完整核心函数/模块（不腰斩函数）。
2. **客观决策型注释重写**：
   - 删掉废话注释与模板化 docstring，改为克制的边界兼容性说明与关键实现决策；
   - 严禁臆想代码中不存在的组织、人物、业务场景故事，严禁使用推测性或情绪化措辞。
3. **执行自动化卫生与语法审计**：
   ```bash
   python ./scripts/audit_source_hygiene.py --src <rewritten_dir>
   ```
   若仅调整注释（未改逻辑结构），传入 `--orig <before_comment_dir>` 校验 `ast.dump` **字节级 AST 同构性**；若重构了逻辑结构，必须编写并跑通新旧模块等价测试后再继续。

### Step 3: 申请表与说明书润色（`Polish-Docs` / `Correct`）
按需加载 [申请表与说明书证据驱动写作指南](./references/doc-writing-guide.md)：
- 先从源码抽取**代码事实清单**（真实入口、核心功能链路、状态机与关键阈值），再撰写或润色：
  - 新版申请表 500–1300 字功能与技术特点描述；
  - 用户操作手册或软件设计说明书（剔除 AI 营销套话，补齐真实操作流、边界提示与脱敏截图）。
- 若处理补正通知，逐条生成《补正修改说明》，将补正意见与具体修订文件/页数/改动点一一对应。

### Step 4: 生成合规 Word 文档并闭环验真
1. 使用通用排版脚本生成 A4 格式 `.docx`（无封面页、西文 `Times New Roman` 9pt + 中文 `宋体`、固定行距、1×2 全宽表格页眉确保页码严格右对齐最右侧）：
   ```bash
   python ./scripts/build_cpcc_docx.py \
     --src-dir <rewritten_dir> \
     --files "main.py,core.py:def helper_to_exclude(" \
     --title "软件全称V1.0" \
     --output "<output_dir>/软件全称_源程序.docx"
   ```
   超过 60 页时，确认截断边界停在完整函数/类结尾，或按前 30 页 + 后 30 页（各约 1550–1700 行）组织。
2. 调用 Word COM 验真脚本测量真实渲染页数、每页平均行数，并导出首尾页截图：
   ```bash
   python ./scripts/verify_docx_word.py \
     --docx "<output_dir>/软件全称_源程序.docx" \
     --out-dir <preview_dir> --max-pages 60 --min-avg-lines 50
   ```
   若总页数超出 60 页或平均不足 50 行/页，调整 `--line-spacing`（推荐 `13.0–13.8pt`）或调整完整模块/函数边界后重新生成并复测。
3. 目视检查 `<preview_dir>/page1.png` 与 `page_last.png`，确认字体、页眉左标题、右对齐页码、首行代码与末行收尾均无异常。

## 4. Acceptance Checklist

交付前必须全部满足：
- [ ] `audit_source_hygiene.py` 通过：0 语法错误、0 局部类型注解、0 残留 AI 符号/禁用词；
- [ ] 核心逻辑经过等价验证或 AST 同构校验，原业务仓库未被修改；
- [ ] `verify_docx_word.py` 通过：A4、页数 ≤ 60 页（通常 56–60 页）、平均 ≥ 50 行/页；
- [ ] 渲染截图确认：第 1 页第 1 行直接是代码、页码严格位于页眉最右侧、西文字体为 `Times New Roman`；
- [ ] 申请表、说明书与源程序三者的软件全称、版本号、模块术语与参数阈值完全一致。

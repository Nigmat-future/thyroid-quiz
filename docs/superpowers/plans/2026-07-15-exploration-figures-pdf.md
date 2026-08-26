# 生产环境甲状腺答题探索图集 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 基于生产环境 `answers_export.csv`，完成病例争议、五档评分校准、不确定性覆盖率、医生级稳健性、跨中心泛化、医生决策风格和人类-AI互补分析，并将结果合并为一个可读的中文 PDF 图集。

**Architecture:** 四个并行分析脚本各自拥有独立的脚本、测试和图表输出目录，统一从 `.tmp/answers_export.csv` 读取数据；本地汇总脚本只负责检查固定输出合同、合并 PDF 和生成目录页，不重新计算分析结果。分析单位优先按医生/病例聚类，避免把 34,346 条答题误当成完全独立观测。

**Tech Stack:** Python 3.11、Polars/DuckDB、NumPy、Matplotlib、PyMuPDF、pytest、uv。

---

### Task 1: 固定共享输出合同和数据口径

**Files:**
- Create: `docs/superpowers/plans/2026-07-15-exploration-figures-pdf.md`
- Create: `output/exploration/README.md`

- [ ] **Step 1: 定义输出文件名**

四个分析脚本必须分别输出：

```text
output/exploration/fig_case_calibration_abstention.pdf
output/exploration/fig_robustness_center.pdf
output/exploration/fig_decision_style.pdf
output/exploration/fig_human_ai_complementarity.pdf
```

- [ ] **Step 2: 记录分析限制**

README 明确写出：医院小样本组只做描述性分析；病例级重抽样按医生或病例聚类；`doctor_malignancy_score` 是五档有序风险分，不直接等同于概率。

### Task 2: 病例争议、校准和不确定性分析

**Files:**
- Create: `scripts/explore_case_calibration_abstention.py`
- Test: `tests/test_explore_case_calibration_abstention.py`
- Create: `output/exploration/fig_case_calibration_abstention.{png,pdf,svg,json}`

- [ ] **Step 1: 先写测试**

测试固定三个纯函数行为：五档分数映射到有序标签、病例投票熵在完全一致时为零、排除“不确定”后覆盖率与条件准确率按预期计算。

- [ ] **Step 2: 生成病例级汇总**

每个 `question_id` 输出回答数、真实标签、五档分布、恶性评分均值、投票熵、共识比例、错误率、不确定率、来源中心和反馈标记。

- [ ] **Step 3: 生成图**

图中包含：五档评分的实际恶性率校准图、病例共识度/难度散点图、覆盖率-准确率曲线、最有争议病例的汇总表。

### Task 3: 医生级稳健性与跨中心泛化

**Files:**
- Create: `scripts/explore_robustness_center.py`
- Test: `tests/test_explore_robustness_center.py`
- Create: `output/exploration/fig_robustness_center.{png,pdf,svg,json}`

- [ ] **Step 1: 先写测试**

测试 macro/micro 平均、按医生留一法聚合和来源中心矩阵在小型固定数据上的结果。

- [ ] **Step 2: 计算稳健性结果**

同时报告 pooled/micro、医生 macro、医生聚类 bootstrap 区间和 leave-one-doctor-out 范围；按来源中心计算医生 × 中心的 AUC/准确率矩阵。

- [ ] **Step 3: 生成图**

图中包含：micro vs macro 比较、医生级森林图、医生×中心表现热图、中心病例构成与反馈比例概览。

### Task 4: 医生决策风格

**Files:**
- Create: `scripts/explore_decision_styles.py`
- Test: `tests/test_explore_decision_styles.py`
- Create: `output/exploration/fig_decision_style.{png,pdf,svg,json}`

- [ ] **Step 1: 先写测试**

测试医生级敏感度、特异度、不确定率、过度呼叫和漏判的计算，以及风格标签的确定性。

- [ ] **Step 2: 计算医生画像**

每位医生输出 AUC、准确率、敏感度、特异度、PPV、NPV、不确定率、过度呼叫和漏判，并按预先定义的规则标注激进、保守、平衡或犹豫型。

- [ ] **Step 3: 生成图**

输出敏感度-特异度散点、AUC-不确定率散点、过度呼叫-漏判权衡图和医生画像表。

### Task 5: 人类-AI 互补性

**Files:**
- Create: `scripts/explore_human_ai_complementarity.py`
- Test: `tests/test_explore_human_ai_complementarity.py`
- Create: `output/exploration/fig_human_ai_complementarity.{png,pdf,svg,json}`

- [ ] **Step 1: 先写测试**

测试病例级 human/AI 正误四象限分类、互补增益和匹配子集筛选。

- [ ] **Step 2: 读取匹配数据**

优先使用现有 `.tmp/ai_2000_matched_scores.csv` 与生产答案，通过 `question_id` 匹配；如果缺少可比字段，则明确输出不可计算项，不伪造结果。

- [ ] **Step 3: 生成图**

输出 human-only、AI-only、ensemble 的性能比较、正误重叠图、human/AI 分歧散点图和分歧病例表。

### Task 6: 统一合并 PDF

**Files:**
- Create: `scripts/merge_exploration_figures.py`
- Test: `tests/test_merge_exploration_figures.py`
- Create: `output/exploration/exploration_figures_combined.pdf`

- [ ] **Step 1: 先写测试**

测试源 PDF 缺失时给出明确错误；完整源文件存在时产生非空 PDF，页数与图表清单一致。

- [ ] **Step 2: 实现目录页和合并**

按病例/校准、不确定性、稳健性/跨中心、决策风格、人类-AI互补顺序合并，保留各源 PDF 的矢量内容，并增加中文标题页和方法限制页。

- [ ] **Step 3: 运行全套分析和合并**

运行四个分析脚本，再运行合并脚本，生成 PNG/PDF/SVG/JSON 和最终 PDF。

### Task 7: 完成前验证

**Files:**
- Modify: `output/exploration/README.md`

- [ ] **Step 1: 运行测试**

```powershell
uv run pytest tests/test_explore_case_calibration_abstention.py tests/test_explore_robustness_center.py tests/test_explore_decision_styles.py tests/test_explore_human_ai_complementarity.py tests/test_merge_exploration_figures.py -q
```

- [ ] **Step 2: 运行静态检查**

```powershell
uv run ruff check scripts tests
```

- [ ] **Step 3: 检查产物**

确认所有 PDF/PNG/SVG/JSON 非空，PDF 页数与目录一致，图表标题、图例、中文字体、样本量和限制说明可读。

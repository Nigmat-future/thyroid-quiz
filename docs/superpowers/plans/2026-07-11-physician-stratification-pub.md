# 医师分层论文分析 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将现有生产环境 EDA 升级为可发表的医师分层统计报告，产出 Table 1、Figure 1–3（Nature 风格）及 Supplementary 图表。

**Architecture:** 从 `prod_eda_nature.py` 抽取分层逻辑到 `app/services/stratification.py`；新增 `pub_strat_stats.py` 负责 Bootstrap CI 与推断检验；`pub_stratified_analysis.py` 作为单一入口串联数据加载、统计表、主文/补充出图。复用 `attempt_metrics` 与现有 Nature 绘图惯例，不改动生产 API。

**Tech Stack:** Python 3.11+, numpy, scipy, matplotlib, openpyxl, pytest

**Spec:** `docs/superpowers/specs/2026-07-11-physician-stratification-pub-design.md`

---

## File Map

| 文件 | 职责 |
|------|------|
| `app/services/stratification.py` | 年限/职称/医院分层纯函数 |
| `app/services/pub_strat_stats.py` | Bootstrap AUC CI、Wilson 区间、MWU/KW/Dunn |
| `scripts/pub_stratified_analysis.py` | CLI 入口、Table/Figure 生成 |
| `scripts/pub_plot_figures.py` | 主文 Figure 1–3 + SI 绘图（可被主脚本 import） |
| `tests/test_stratification.py` | 分层规则单元测试 |
| `tests/test_pub_strat_stats.py` | 统计函数单元测试 |
| `output/pub/` | 发表产物目录 |

---

### Task 1: 分层分类模块

**Files:**
- Create: `app/services/stratification.py`
- Create: `tests/test_stratification.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_stratification.py
from app.services.stratification import (
    classify_years_binary,
    classify_title_tier,
    classify_hospital_tier,
)


def test_years_binary():
    assert classify_years_binary(9) == "初级(<10年)"
    assert classify_years_binary(10) == "高级(≥10年)"
    assert classify_years_binary(None) == "未知"


def test_title_tier_junior():
    assert classify_title_tier("住院医师", "practitioner", 8) == "初级"
    assert classify_title_tier("无", "graduate", 0) == "初级"
    assert classify_title_tier("医师", "practitioner", 3) == "初级"


def test_title_tier_mid_senior():
    assert classify_title_tier("主治医师", "practitioner", 12) == "中级"
    assert classify_title_tier("副主任医师", "practitioner", 14) == "高级"
    assert classify_title_tier("主任医师", "practitioner", 20) == "高级"


def test_hospital_tier():
    assert classify_hospital_tier("桂林医科大学第一附属医院") == "三级-大学附属"
    assert classify_hospital_tier("吉安市中心人民医院") == "地市-中心医院"
    assert classify_hospital_tier("余江区人民医院") == "基层/其他"
    assert classify_hospital_tier("南昌") == "其他/未注明"
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd F:/甲状腺Web && pytest tests/test_stratification.py -v
```
Expected: FAIL — `ModuleNotFoundError: app.services.stratification`

- [ ] **Step 3: Implement stratification module**

从 `scripts/prod_eda_nature.py` 复制并纯化三个 `classify_*` 函数到 `app/services/stratification.py`，无 matplotlib 依赖。

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_stratification.py -v
```
Expected: 4 passed

- [ ] **Step 5: Refactor prod_eda_nature to import stratification**

Modify: `scripts/prod_eda_nature.py` — 删除本地 `classify_*`，改为：
```python
from app.services.stratification import (
    classify_years_binary,
    classify_title_tier,
    classify_hospital_tier,
)
```
运行 `python -m scripts.prod_eda_nature` 确认输出不变。

---

### Task 2: 统计推断模块

**Files:**
- Create: `app/services/pub_strat_stats.py`
- Create: `tests/test_pub_strat_stats.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_pub_strat_stats.py
import numpy as np
from app.services.pub_strat_stats import (
    bootstrap_auc_ci,
    wilson_ci,
    compare_two_groups_scores,
    compare_multi_groups_scores,
)


def test_wilson_ci_bounds():
    lo, hi = wilson_ci(80, 100)
    assert 0 < lo < 0.85 < hi < 1


def test_bootstrap_auc_ci_deterministic_with_seed():
    # 2 physicians, simple points
    by_user = {
        "a": [(1, 0.9), (1, 0.8), (0, 0.2), (0, 0.1)],
        "b": [(1, 0.7), (0, 0.3), (0, 0.4)],
    }
    lo, point, hi = bootstrap_auc_ci(by_user, n_boot=500, seed=42)
    assert lo <= point <= hi
    assert 0 <= lo <= 1 and 0 <= hi <= 1


def test_mann_whitney_two_groups():
    g1 = [0.2, 0.3, 0.4, 0.5]
    g2 = [0.6, 0.7, 0.8, 0.9]
    result = compare_two_groups_scores(g1, g2)
    assert result["test"] == "mannwhitneyu"
    assert result["p"] < 0.05


def test_kruskal_three_groups():
    g = {"初级": [0.2, 0.3], "中级": [0.4, 0.5], "高级": [0.8, 0.9]}
    result = compare_multi_groups_scores(g)
    assert result["test"] == "kruskal"
    assert "p" in result
```

- [ ] **Step 2: Run tests — expect FAIL**

```bash
pytest tests/test_pub_strat_stats.py -v
```

- [ ] **Step 3: Implement pub_strat_stats.py**

核心函数：

```python
def bootstrap_auc_ci(
    by_user: dict[str, list[tuple[int, float]]],
    *,
    n_boot: int = 2000,
    seed: int | None = None,
) -> tuple[float, float, float]:
    """按医师聚类 bootstrap，返回 (lo, point, hi)。"""

def wilson_ci(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    ...

def compare_two_groups_scores(a: list[float], b: list[float]) -> dict:
    # scipy.stats.mannwhitneyu, two-sided

def compare_multi_groups_scores(groups: dict[str, list[float]]) -> dict:
    # scipy.stats.kruskal; if p<0.05 and len>=3, posthoc Dunn via scipy or manual ranks
```

AUC 计算复用 `app.services.attempt_metrics.calculate_auc` + `AucPoint`。

- [ ] **Step 4: Run tests — expect PASS**

```bash
pytest tests/test_pub_strat_stats.py -v
```

---

### Task 3: 数据加载与 Table 1

**Files:**
- Create: `scripts/pub_stratified_analysis.py`（骨架）
- Modify: `scripts/pub_stratified_analysis.py`

- [ ] **Step 1: 实现数据加载函数**

```python
# scripts/pub_stratified_analysis.py 片段
@dataclass
class PubRecord:
    username: str
    truth: int
    score: float
    answer: str
    years_bin: str
    title_tier: str
    hospital_tier: str

def load_qualified_records(
    data_path: Path,
    users_path: Path,
    *,
    min_n: int = 50,
) -> list[PubRecord]:
    ...
```

数据源默认：
- `ROOT/.tmp/auc_curve_points.json`
- `ROOT/.tmp/prod_users.json`

- [ ] **Step 2: 实现 build_table1_cohort**

输出 `output/pub/table1_cohort.csv` 与 `table1_cohort.xlsx`：

| 分层维度 | 组名 | 医师数 | 答题数 | 年限均值 | 年限SD | 恶性占比% |

- [ ] **Step 3: 手动验证**

```bash
python -m scripts.pub_stratified_analysis --table1-only
```
检查：合计 26 人、34346 题与 `output/eda_summary.json` 一致。

---

### Task 4: 主分析指标表（含 CI）

**Files:**
- Modify: `scripts/pub_stratified_analysis.py`

- [ ] **Step 1: 实现 summarize_stratum_with_ci**

对每个分层组输出：
```python
@dataclass
class StratumReport:
    name: str
    n_physicians: int
    n_answers: int
    auc: float
    auc_ci: tuple[float, float, float]  # lo, point, hi
    accuracy: float
    accuracy_ci: tuple[float, float]
    sensitivity: float
    specificity: float
    uncertain_rate: float
    overcall_benign: float
    undercall_malignant: float
    answer_dist: dict[str, float]
```

- [ ] **Step 2: 写入 main_metrics.csv / .xlsx**

三个 sheet：执业年限、职称、医院。

- [ ] **Step 3: 写入 inferential_stats.json**

```json
{
  "years_score_mwu": {"p": 0.001, "n1": 10793, "n2": 23553},
  "title_score_kw": {"p": 0.02, "posthoc": [...]},
  "hospital_score_kw": {"p": 0.15}
}
```

- [ ] **Step 4: 验证**

```bash
python -m scripts.pub_stratified_analysis --metrics-only
```
确认初级 AUC ≈ 0.773、高级 ≈ 0.826（与 EDA 一致），且 CI 合理（lo < point < hi）。

---

### Task 5: Figure 1 — 队列概览

**Files:**
- Create: `scripts/pub_plot_figures.py`

- [ ] **Step 1: 实现 plot_figure1_cohort**

3 面板宽图（183mm 双栏宽度），风格对齐 `prod_eda_nature.setup_nature_style()`：
- a: 三维度医师数柱状
- b: 各组答题量 + 恶性占比折线/柱
- c: 总体五档 100% 堆叠

- [ ] **Step 2: 导出**

```python
def save_pub(fig, stem: Path):
    for ext in (".svg", ".pdf", ".png", ".tiff"):
        fig.savefig(stem.with_suffix(ext), bbox_inches="tight", dpi=600)
```

输出：`output/pub/figure1_cohort.*`

- [ ] **Step 3: 目视检查 PNG**

确认中文标签、图例、面板标注 a/b/c 齐全。

---

### Task 6: Figure 2 — 诊断性能（核心）

**Files:**
- Modify: `scripts/pub_plot_figures.py`

- [ ] **Step 1: 实现 plot_figure2_performance**

3 行 × 4 指标分组柱状图，带 Bootstrap 95% CI 误差线：
- 执业年限 / 职称 / 医院 各一 panel 组
- 指标：AUC×100、准确率、敏感度、特异度
- 图注：Primary endpoint = AUC

- [ ] **Step 2: 导出 `output/pub/figure2_performance.*`**

- [ ] **Step 3: 对比 EDA 数值**

高级 AUC CI 应包含 0.826；初级 CI 应包含 0.773。

---

### Task 7: Figure 3 — 答题策略

**Files:**
- Modify: `scripts/pub_plot_figures.py`

- [ ] **Step 1: 实现 plot_figure3_strategy**

4 面板：
- a 不确定率 + Wilson CI
- b 过度呼叫 vs 漏判
- c 五档分布热图（三维度合并或分面）
- d 良/恶性均分

- [ ] **Step 2: 导出 `output/pub/figure3_strategy.*`**

- [ ] **Step 3: 确认主治医师不确定率 ~21% 在图中可见**

---

### Task 8: Supplementary 材料

**Files:**
- Modify: `scripts/pub_stratified_analysis.py`, `scripts/pub_plot_figures.py`

- [ ] **Step 1: Fig S1 森林图**

26 人 AUC 横向点图 + CI，按 `title_tier` 着色。

```python
def plot_fig_s1_forest(physician_rows: list[dict]) -> plt.Figure:
    ...
```

输出：`output/pub/supplementary/fig_s1_forest.*`

- [ ] **Step 2: Fig S2 pooled ROC**

复用 `scripts/plot_auc_nature.py` 的 `roc_curve`，按年限/职称/医院各画一条 pooled ROC。
输出：`output/pub/supplementary/fig_s2_roc.*`

- [ ] **Step 3: Table S1 排除反馈图**

数据源：`.tmp/auc_curve_points_no_feedback.json`
重复 Task 4 指标表。
输出：`output/pub/supplementary/table_s1_no_feedback.xlsx`

- [ ] **Step 4: Table S2 严格二分类**

复用 `export_physician_comparison_excels.summarize_binary_strict` 逻辑，按分层 pooling。
输出：`output/pub/supplementary/table_s2_binary_strict.xlsx`

- [ ] **Step 5: Table S3 完整检验**

所有 MWU/KW/Dunn p 值、效应量（rank-biserial 或 epsilon²）。
输出：`output/pub/supplementary/table_s3_tests.xlsx`

---

### Task 9: CLI 集成与摘要

**Files:**
- Modify: `scripts/pub_stratified_analysis.py`

- [ ] **Step 1: 添加 argparse**

```python
parser.add_argument("--table1-only", action="store_true")
parser.add_argument("--metrics-only", action="store_true")
parser.add_argument("--figures-only", action="store_true")
parser.add_argument("--all", action="store_true", default=True)
```

- [ ] **Step 2: main() 串联全流程**

```bash
python -m scripts.pub_stratified_analysis
```

产出清单写入 `output/pub/manifest.json`。

- [ ] **Step 3: 端到端运行**

```bash
python -m scripts.fetch_prod_auc_points   # 可选：刷新数据
python -m scripts.pub_stratified_analysis
ls output/pub/
ls output/pub/supplementary/
```

Expected files:
- `table1_cohort.xlsx`
- `main_metrics.xlsx`
- `figure1_cohort.png`
- `figure2_performance.png`
- `figure3_strategy.png`
- `supplementary/fig_s1_forest.png`
- `supplementary/fig_s2_roc.png`
- `supplementary/table_s1_no_feedback.xlsx`
- `supplementary/table_s2_binary_strict.xlsx`
- `supplementary/table_s3_tests.xlsx`
- `manifest.json`

---

### Task 10: 测试与回归

**Files:**
- Modify: `tests/test_pub_strat_stats.py`

- [ ] **Step 1: 添加快照测试（固定种子小样本）**

用 4 名虚构医师的 JSON fixture（`tests/fixtures/pub_mini_auc.json`）验证：
- 分层计数
- bootstrap CI 可重复（seed=0）
- 主指标在容忍范围内

- [ ] **Step 2: 运行全量测试**

```bash
pytest tests/test_stratification.py tests/test_pub_strat_stats.py -v
pytest tests/test_admin_attempt_metrics.py -v  # 回归 attempt_metrics
```

Expected: all pass

- [ ] **Step 3: prod_eda 回归**

```bash
python -m scripts.prod_eda_nature
```
确认重构后 EDA 输出与之前一致。

---

## Spec Coverage Checklist

| Spec 要求 | Task |
|-----------|------|
| 分层规则复用 | Task 1 |
| Bootstrap AUC CI（医师聚类） | Task 2, 4 |
| MWU / KW / Dunn | Task 2, 4 |
| Table 1 | Task 3 |
| Figure 1–3 | Task 5–7 |
| Fig S1 森林图 | Task 8 |
| Fig S2 ROC | Task 8 |
| Table S1 排除反馈 | Task 8 |
| Table S2 二分类 | Task 8 |
| Table S3 检验 | Task 8 |
| 局限性注释（manifest/metadata） | Task 9 |
| 不碰 AI 对比 | — |

## 估算

- Task 1–2：基础设施，~1h
- Task 3–4：表格统计，~1.5h
- Task 5–7：主文出图，~2h
- Task 8–10：补充材料 + 测试，~1.5h
- **合计：~6h**

---

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-07-11-physician-stratification-pub.md`.

**两种执行方式：**

1. **Subagent-Driven（推荐）** — 每个 Task 派发独立 subagent，任务间做 review，迭代快
2. **Inline Execution** — 本会话按 Task 顺序直接实现，关键节点停顿给你确认

你想用哪种？

# ThyroPADA–医生性能比较主图 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 生成一张基于 Web-2000 配对队列的中文性能比较主图，且不覆盖现有科研图。

**Architecture:** 新增独立 Python 绘图脚本，读取既有的配对专家团分数、病例级医生/AI结果和已计算的 AUC 统计。脚本只向新的输出目录写入四种图形格式和摘要 JSON，并在目标存在时拒绝覆盖。

**Tech Stack:** Python 3.11、Matplotlib、NumPy、pypdf、pytest。

---

### Task 1: 锁定输出契约

**Files:**
- Create: `tests/test_thyrfig_physician_performance.py`
- Create: `scripts/thyrfig_physician_performance.py`

- [ ] **Step 1: Write the failing test**

```python
result = render_paired_performance_figure(scores, cases, stats, output_base)
assert result.metrics.cohort_size == 4
assert all(path.exists() for path in result.exports)
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.venv\\Scripts\\python.exe -m pytest -q tests\\test_thyrfig_physician_performance.py`

Expected: import failure because the renderer does not yet exist.

- [ ] **Step 3: Implement the minimal renderer**

Load CSV/JSON inputs into typed immutable records; calculate paired ROC/AUC and case-level subgroup metrics; export PDF/SVG/PNG/TIFF and a JSON summary. Reject an existing output base before saving.

- [ ] **Step 4: Run the test to verify it passes**

Run: `.venv\\Scripts\\python.exe -m pytest -q tests\\test_thyrfig_physician_performance.py`

Expected: PASS.

### Task 2: Generate and verify the new figure

**Files:**
- Create: `output/pub/thyropada_vs_physician_performance_zh/figure_thyropada_vs_physician_performance_zh.{pdf,svg,png,tiff}`
- Create: `output/pub/thyropada_vs_physician_performance_zh/figure_thyropada_vs_physician_performance_zh.summary.json`

- [ ] **Step 1: Run the renderer into the new output directory**

```powershell
.venv\\Scripts\\python.exe scripts\\thyrfig_physician_performance.py --out-dir output\\pub\\thyropada_vs_physician_performance_zh
```

- [ ] **Step 2: Verify format, text and one-page PDF contract**

```powershell
.venv\\Scripts\\python.exe -m pytest -q tests\\test_thyrfig_physician_performance.py
```

- [ ] **Step 3: Inspect the PNG at final reading size and extract PDF text**

Check panel labels, Chinese labels, cohort definition, numerical comparison text, and absence of clipping or overlap.

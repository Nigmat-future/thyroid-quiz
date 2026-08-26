# FNA AUC 风险分映射调整 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将 FNA 五档答案的 AUC 风险分映射改为 `0.0 / 0.3 / 0.5 / 0.7 / 1.0`，并把管理员明细里的相关文案改得更准确，同时保持正确率逻辑不变。

**Architecture:** 风险分仍由 `app/services/fna.py` 中的常量表统一提供，AUC 计算逻辑不变，所有 attempt 指标、用户整体 AUC、管理员详情和 CSV 导出都通过已有调用链自动跟随。前端只改管理员详情页文案，不改接口字段名。

**Tech Stack:** FastAPI, SQLAlchemy, pytest, 原生 ES module 前端脚本

---

### Task 1: 更新测试到新口径

**Files:**
- Modify: `tests/test_fna_binary_scoring.py`
- Modify: `tests/test_admin_attempt_metrics.py`
- Modify: `tests/test_admin_user_metrics.py`
- Test: `tests/test_fna_binary_scoring.py`
- Test: `tests/test_admin_attempt_metrics.py`
- Test: `tests/test_admin_user_metrics.py`

- [ ] **Step 1: 修改风险映射相关断言为新口径**

将以下断言更新为新值：

```python
assert scores == [0.0, 0.3, 0.5, 0.7, 1.0]
assert {row["doctor_malignancy_score"] for row in rows} == {"0.3", "0.7"}
assert {row["doctor_malignancy_score"] for row in detail["rows"]} == {
    0.0,
    0.3,
    0.7,
    1.0,
}
assert doctor_metrics["auc"] == 17 / 18
```

- [ ] **Step 2: 运行定向测试，确认先失败**

Run:

```bash
pytest tests/test_fna_binary_scoring.py tests/test_admin_attempt_metrics.py tests/test_admin_user_metrics.py -q
```

Expected: 因旧映射仍是 `0.5` 而出现断言失败。

### Task 2: 修改后端风险分映射

**Files:**
- Modify: `app/services/fna.py`
- Test: `tests/test_fna_binary_scoring.py`
- Test: `tests/test_admin_attempt_metrics.py`
- Test: `tests/test_admin_user_metrics.py`

- [ ] **Step 1: 更新 FNA 风险分常量表**

将映射调整为：

```python
MALIGNANCY_SCORE_BY_ANSWER = {
    ANSWER_CERTAIN_BENIGN: 0.0,
    ANSWER_LIKELY_BENIGN: 0.3,
    ANSWER_UNCERTAIN: 0.5,
    ANSWER_LIKELY_MALIGNANT: 0.7,
    ANSWER_CERTAIN_MALIGNANT: 1.0,
}
```

- [ ] **Step 2: 保持正确率逻辑不变**

不要修改：

```python
CORRECT_ANSWERS_BY_GROUND_TRUTH = {
    ANSWER_CERTAIN_BENIGN: frozenset((ANSWER_CERTAIN_BENIGN, ANSWER_LIKELY_BENIGN)),
    ANSWER_CERTAIN_MALIGNANT: frozenset(
        (ANSWER_LIKELY_MALIGNANT, ANSWER_CERTAIN_MALIGNANT)
    ),
}
```

- [ ] **Step 3: 运行定向测试，确认后端口径恢复为绿**

Run:

```bash
pytest tests/test_fna_binary_scoring.py tests/test_admin_attempt_metrics.py tests/test_admin_user_metrics.py -q
```

Expected: PASS

### Task 3: 修改管理员详情页文案

**Files:**
- Modify: `web/js/admin_attempt_detail.js`

- [ ] **Step 1: 更新表头文案**

将详情表头从：

```js
<th>结果</th><th>恶性评分</th><th>真值</th><th>来源</th><th>用时</th>
```

改为：

```js
<th>结果</th><th>AUC风险分</th><th>真值(0良/1恶)</th><th>来源</th><th>用时</th>
```

- [ ] **Step 2: 保持字段来源不变**

不要修改下面两列的数据来源：

```js
<td>${formatMetricCount(row.doctor_malignancy_score)}</td>
<td>${formatMetricCount(row.truth_binary)}</td>
```

- [ ] **Step 3: 运行前端静态检查**

Run:

```bash
node --check web/js/admin_attempt_detail.js
```

Expected: PASS

### Task 4: 做完整回归

**Files:**
- Verify only: `app/services/fna.py`
- Verify only: `web/js/admin_attempt_detail.js`
- Verify only: `tests/test_fna_binary_scoring.py`
- Verify only: `tests/test_admin_attempt_metrics.py`
- Verify only: `tests/test_admin_user_metrics.py`

- [ ] **Step 1: 运行全量测试**

Run:

```bash
pytest -q
```

Expected: PASS

- [ ] **Step 2: 运行代码检查**

Run:

```bash
ruff check app tests scripts
```

Expected: PASS

- [ ] **Step 3: 记录本次行为变化**

确认以下结论成立：

```text
1. 单题正确/错误逻辑没变
2. attempt AUC 会按新映射变化
3. 用户整体 AUC 会按新映射变化
4. 管理员详情页文案已改为 AUC风险分 / 真值(0良/1恶)
```

# ThyroPADA 与医生探索结果整合分析计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将当前病例级探索结果、生产环境医生表现与 ThyroPADA AUC 0.92+ 的同批 2,000 病例结果整合为一套口径清楚、可发表的主图与补充图 PDF。

**Architecture:** 先建立数据口径和病例匹配审计，再分别生成“同批病例直接比较”和“生产环境医生异质性”两层结果。AUC 0.92+ 的 ThyroPADA 结果只与相同病例、相同真值定义下的医生/专家结果直接比较；26 名医生的全量探索结果作为外部行为与分层分析，不与 2,000 病例直接拼成一个 pooled AUC。所有图表共享一份 manifest、数据字典和限制说明。

**Tech Stack:** Python 3.11、CSV/Polars、NumPy、Matplotlib、PyMuPDF、pytest、uv。

---

## 1. 先锁定基准口径

候选主基准：

```text
.tmp/stack_four_ai_scores.csv
  question_id, truth, ai_bal_p1, ai_m61_p1,
  s_赵华, s_霍媛媛, s_袁莉, s_范萍, SoftMean, ...

AI_bal_gbm45: n=2,000, AUC≈0.9224
SoftMean:     n=2,000, AUC≈0.9125
AI_model61:   n=2,000, AUC≈0.8874
```

需要先确认：

- `AI_bal_gbm45` 是否就是用户所说的 ThyroPADA AUC 0.92+；若不是，停止整合并改用用户指定的结果文件。
- 真值定义是否和医生五档任务一致：`truth=0/1`、恶性比例、病例筛选规则。
- 2,000 个病例是否为独立验证集；哪些病例来自已有/重评分数据。
- `OracleBest` 只能作为标签窥视上限放入补充材料，不能作为正式模型或主比较对象。
- `AI_2000_metrics_honest.json` 中 AUC≈0.887 的结果作为另一个模型/敏感性结果，不能和 0.9224 混称。

输出：`output/integrated/data_manifest.json`、`output/integrated/cohort_audit.csv`。

## 2. 建立三层分析队列

### 队列 A：同批配对比较队列

以 2,000 个 Web-2000 病例为单位，保留：

- ThyroPADA 连续预测分 `ai_bal_p1`
- AI_model61 预测分
- 四位专家评分
- SoftMean/SoftMedian/多数票等集成结果
- 病例真值、来源中心、医生平均评分、病例共识度、投票熵、图片反馈

### 队列 B：生产环境医生队列

使用 `.tmp/answers_export.csv` 去重后的 26 名医生全量回答，保留当前已有的：

- 病例级争议
- 五档评分校准
- 不确定性覆盖率—准确率
- micro/macro 和 leave-one-doctor-out
- 校正后的学习曲线
- 医生决策风格

### 队列 C：敏感性队列

- 排除图片反馈病例
- 排除来源或重评分口径不一致的病例
- 严格二分类、不含“不确定”
- 只使用四专家完整共同回答的病例

每个队列都记录病例数、阳性/阴性数、医生数、反馈病例数和缺失数。

## 3. 主图设计

### Figure 1：ThyroPADA 与医生/专家的直接比较

四个面板：

1. ThyroPADA、AI_model61、四位专家、SoftMean 的 ROC 曲线
2. AUC 点估计与 95% 配对 bootstrap 区间
3. ThyroPADA 相对每位专家及 SoftMean 的 ΔAUC
4. 主要模型的准确率、敏感度、特异度、PPV、NPV 表格

主比较只使用队列 A 的同批病例；区间按真值分层的病例级配对 bootstrap 计算。

### Figure 2：病例级互补性

四个面板：

1. AI 正确/错误 × 人类平均或专家集成正确/错误四象限
2. 同时正确、仅人类正确、仅 AI 正确、同时错误的比例
3. AI 分数与人类平均评分散点图
4. 典型分歧病例表：`question_id`、真值、AI 分数、人类分数、专家分布、来源中心、反馈标记

病例级互补关系必须同时报告四类：

```text
AI-only correct       AI 正确、医生/专家错误
Human-only correct    医生/专家正确、AI 错误
Both correct          AI 与医生均正确
Both wrong            AI 与医生均错误
```

“医生”主分析使用四位专家的 SoftMean 或人类平均恶性评分；单医生结果和多数票作为敏感性分析。不能把不同病例集合的 26 名生产医生 pooled 结果直接与 2,000 病例 AI 结果混合。

## 3A. AI+医生的辅助增益分析

这是整合分析的核心，不只比较 AI 和医生谁的 AUC 更高，而是模拟 AI 作为第二读者或辅助提示时的真实增益。

### 辅助策略

至少预先定义以下不依赖真值的策略：

1. **不确定病例辅助**：医生选择“不确定”时，使用 AI 分数替代或辅助医生判断。
2. **低置信病例辅助**：医生分数接近 0.5 时调用 AI；以 `abs(doctor_score-0.5)` 设定覆盖率。
3. **意见不一致升级**：AI 与医生方向不一致时进入二次判读/融合。
4. **固定权重融合**：`fused_score = α × AI_score + (1-α) × doctor_score`，评估 α=0.25、0.50、0.75；若需要学习最佳 α，只能在训练折中选择，并在独立折中评估。
5. **选择性 AI 路由**：只将指定比例的病例交给 AI，绘制覆盖率—准确率/风险曲线。

### 辅助效果指标

每种策略同时报告：

- human-only、AI-only、AI+human 的 AUC、准确率、敏感度、特异度、PPV、NPV
- **rescue gain**：医生原本错误、AI 正确，融合后被纠正的病例数/比例
- **harm rate**：医生原本正确、AI 错误，融合后被错误改变的病例数/比例
- **net gain**：rescue gain − harm rate
- AI 覆盖率、每辅助 100 例带来的正确数增益、必要辅助病例数
- 在易/中/难病例、医生“不确定”病例、不同经验组和不同决策风格中的增益

核心问题改写为：

> AI 是否主要帮助医生解决医生原本不确定或容易出错的病例？在多大辅助覆盖率下，整体性能获得最大净增益？

### Figure 5：AI+医生整体提升

建议新增一张主图或核心补充图：

1. 易/中/难病例中 AI-only、Human-only、Both correct、Both wrong 的堆叠比例
2. 医生不确定病例中的 AI rescue/harm 分解
3. 不同辅助策略的 Δ准确率、ΔAUC 和净增益森林图
4. AI 覆盖率—整体准确率/风险曲线

另外生成一份病例清单：

```text
question_id, difficulty, truth, doctor_score, ai_score,
doctor_correct, ai_correct, fused_correct,
rescue_or_harm, source_center, image_feedback
```

### 防止循环分析

- 病例难度优先使用 leave-one-doctor-out 的人类错误率，不能用包含当前被评估医生答案的错误率定义自己的难度。
- 不能用真值挑选“最佳 AI 策略”；如果需要选择权重或阈值，采用病例级交叉验证或预先固定阈值。
- `OracleBest` 不属于可部署的 AI+医生策略，只能作为理论上限单独展示。
- 同时报告“AI 帮助成功”和“AI 造成伤害”，不能只报告提升后的准确率。

### Figure 3：难度、校准与不确定性

把现有病例探索结果与 ThyroPADA 分数并排：

1. 易/中/难病例上的 ThyroPADA、专家、人类整体 AUC
2. 医生五档评分的实际恶性率校准图
3. 不确定性覆盖率—准确率曲线
4. AI 与人类在高分歧病例上的错误率比较

### Figure 4：医生异质性与可部署性

1. pooled/micro 与医生 macro 的差异
2. 26 名医生 AUC 森林图，并标注决策风格
3. 敏感度—特异度和过度呼叫—漏判权衡
4. 原始学习曲线与病例构成校正后的学习曲线

### Supplementary Figures

- 排除反馈病例后的敏感性比较
- 严格二分类结果
- AI_model61、AI_bal_gbm45、SoftMean、Unanimous 和 OracleBest 的完整指标表
- 不同来源/批次的病例构成和匹配缺失审计
- 所有 2,000 病例的分歧病例清单
- AI+医生辅助策略的完整 rescue/harm 明细

## 4. 统计与解释原则

- AUC 直接比较只在同一病例集合、同一真值和同一方向分数下进行。
- 2,000 个病例上的 AI 与专家比较采用病例配对 bootstrap；不把四位专家集成误写成独立的第五位医生。
- 生产环境 26 名医生的推断以医生为聚类单位；回答数只用于描述，不替代医生数。
- “ThyroPADA 优于医生”必须拆成 discrimination、operating point、calibration 和 complementarity 四种不同结论。
- AI 的阈值指标要说明阈值、阳性率和“不确定”处理方式；不能只用 AUC 推导临床收益。
- OracleBest 只表示标签窥视上限，不进入正式模型排名。
- 医院/中心小样本分层只作描述性展示，不做过度显著性解释。

## 5. 代码与产物

拟新增：

- `scripts/audit_thyropada_cohorts.py`
- `scripts/build_thyropada_integrated_figures.py`
- `scripts/analyze_ai_doctor_assistance.py`
- `scripts/merge_thyropada_integrated_pdf.py`
- `tests/test_thyropada_cohort_audit.py`
- `tests/test_thyropada_integrated_figures.py`
- `tests/test_merge_thyropada_integrated_pdf.py`

拟输出：

```text
output/integrated/
  data_manifest.json
  cohort_audit.csv
  figure1_direct_comparison.{png,pdf,svg}
  figure2_case_complementarity.{png,pdf,svg}
  figure3_difficulty_calibration.{png,pdf,svg}
  figure4_physician_heterogeneity.{png,pdf,svg}
  figure5_ai_doctor_assistance.{png,pdf,svg}
  ai_doctor_case_level_lift.csv
  supplementary_metrics.xlsx
  thyropada_integrated_figures.pdf
```

## 6. 验证顺序

- [ ] 先运行匹配审计，确认 ThyroPADA 基准和 2,000 病例口径。
- [ ] 为匹配、AUC、bootstrap、四象限分类和 PDF 页数写失败测试并确认 RED。
- [ ] 实现最小分析脚本，确认 GREEN。
- [ ] 对每个图检查样本量、阳性数、图例、阈值、CI 和中文字体。
- [ ] 对 PDF 检查目录、页数、页面顺序、文本层和矢量内容。
- [ ] 运行相关 pytest、Ruff、compileall，并保存最终 manifest。

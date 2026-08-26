# 医师分层差异论文分析设计

- 日期：2026-07-11
- 状态：已批准，进入实现
- 主题：生产环境 FNA 五档答题数据 — 执业年限 / 职称 / 医院分层的诊断性能与答题策略差异（发表用）

## 背景

已完成探索性 EDA（`scripts/prod_eda_nature.py`、Canvas、Excel、Nature 风格图），覆盖 26 名合格医师（N≥50）、34,346 题。现需升级为可发表的统计报告与主文图表。

## 核心命题

不同执业年限、职称、医院级别的医师，在甲状腺 FNA 五档答题任务中，**诊断性能**与**答题策略**是否存在系统性差异。

## 非目标

- AI 与医师对比
- 管理后台嵌入
- 自动刷新流水线
- 交叉分层（职称×年限）的推断统计（样本不足）

## 选定方案

**方案 1：主文精简 + 补充材料完整**

主文 3 张 Figure + Table 1；统计检验、敏感性、森林图、ROC 放 Supplementary。

## 预定义分层

| 维度 | 分组 | 规则 |
|------|------|------|
| 执业年限 | 初级 Y<10 / 高级 Y≥10 | `license_years` |
| 职称 | 初级 / 中级(主治) / 高级(副高+正高) | 住院、研究生、无、年限<5 → 初级；主治 → 中级；副主任/主任 → 高级 |
| 医院 | 三级-大学附属 / 地市-中心医院 / 基层·其他 | 名称关键词启发式；「其他/未注明」主文合并入敏感性 |

## 结局指标

**主要（primary endpoint）：** 每组 pooled AUC（五档评分 0/0.3/0.5/0.7/1.0）

**次要：** 准确率、敏感度、特异度、PPV、NPV、不确定率、良性过度呼叫、恶性漏判、五档分布、良/恶性均分

## 统计方法

### 分析单位
- 主分析：答题级汇总到预定义分层组（pooling）
- 补充：26 人个体 AUC 森林图（展示组内异质性）

### 推断
| 比较 | 方法 |
|------|------|
| 执业年限（2 组） | Mann-Whitney U（评分；不确定率 0/1） |
| 职称（3 组） | Kruskal-Wallis；事后 Dunn + Holm |
| 医院（3 组） | Kruskal-Wallis；事后 Dunn + Holm |

### 置信区间
- AUC：Bootstrap 2000 次，**按医师聚类重抽样**
- 率类：Wilson 区间或同法 Bootstrap

### 多重比较
- 3 组事后：Holm-Bonferroni
- 主文每维度仅 AUC 为 primary；其余标 secondary

### 敏感性（Supplementary）
1. 排除反馈图（407 题）
2. 严格二分类（去掉不确定，AUC 0/1）
3. 医院白名单精调（可选，需用户提供映射）

## 主文图表

### Table 1 — 队列特征
医师数、答题数、年限均值±SD、职称与医院分布。

### Figure 1 — 队列与答题概览
a 人口学分布；b 答题量与恶性占比；c 五档总体分布。

### Figure 2 — 诊断性能（核心）
a 执业年限；b 职称；c 医院 — 各含 AUC/准确率/敏感度/特异度 + Bootstrap 95% CI。

### Figure 3 — 答题策略
a 不确定率；b 过度呼叫 vs 漏判；c 五档分布热图；d 良/恶性均分偏移。

### Supplementary
- Fig S1：26 人 AUC 森林图
- Fig S2：分维度 pooled ROC
- Table S1：排除反馈图敏感性
- Table S2：严格二分类敏感性
- Table S3：完整 p 值与效应量

## 局限性

- 医院分级为启发式，非官方三甲标注
- 地市/基层 n=2–3，推断需谨慎，以描述为主
- 平台选题库，存在选择偏倚

## 交付物

```
app/services/stratification.py      # 分层分类（可复用）
app/services/pub_strat_stats.py     # Bootstrap CI、检验
scripts/pub_stratified_analysis.py  # 主入口：统计 + 出图
output/pub/                         # 主文 Figure 1–3、Table 1
output/pub/supplementary/           # SI
tests/test_stratification.py
tests/test_pub_strat_stats.py
```

## 依赖

- 生产数据：`.tmp/auc_curve_points.json`、`.tmp/prod_users.json`
- 排除反馈：`.tmp/auc_curve_points_no_feedback.json`
- 指标计算：`app.services.attempt_metrics`
- 出图风格：对齐 `scripts/plot_auc_nature.py`、`scripts/prod_eda_nature.py`

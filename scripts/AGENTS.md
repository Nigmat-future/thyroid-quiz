# SCRIPTS AND RESEARCH KNOWLEDGE

## 范围

`scripts/` 同时包含应用运维脚本和科研分析/绘图脚本。不要把整个目录当成一次性工具箱。

## 分类

| 类别 | 典型文件 | 主要输入 | 主要输出 |
|---|---|---|---|
| 初始化与恢复 | `init_admin.py`, `restore_data.py`, `seed_*.py` | 环境变量、备份、storage | 数据库、图片 |
| 数据维护 | `dedupe_attempts.py`, `reopen_partial_attempts.py`, `delete_task.py` | 数据库/生产导出 | 数据库变更、审计结果 |
| 医生/AI 指标 | `analyze_*`, `compare_*`, `eval_*`, `stack_*` | `data/`, `.tmp/` 导出 | xlsx/csv/json |
| 分层与 EDA | `pub_stratified_analysis.py`, `prod_eda_nature.py`, `explore_*` | 医生、题目、AI 指标 | `output/` 图表与表格 |
| 论文绘图 | `pub_plot_figures.py`, `plot_*`, `thyrfig_*` | 结构化指标 | png/svg/pdf/tiff |
| 集成交付 | `integrated/`, `merge_*`, `translate_*` | 已生成图表/PDF | 组合 PDF、翻译版和预览 |


完整清单（输入快照、是否终稿、本轮归位）见 `docs/FIGURE-CATALOG.md`。

## 主题 → 入口 → 输出

| 主题 | 入口 | 输出 |
|---|---|---|
| 医生分层主文/补材 | `pub_stratified_analysis.py`（调 `pub_plot_figures.py`）；`merge_pub_figures.py`；`pub_eda_ext_difficulty_time_learning.py` | `output/pub/`，`supplementary/`，`eda_ext/` |
| 分层审稿变体 | `plot_center_forest_polished.py`；`plot_figure2_hospital_tier3.py`；`plot_figure2_region_extended.py` | `output/pub/` 变体与 `pub/review/` |
| 专家团主文 | `thyrfig_nature_strength.py`；`thyrfig_figure5_composite.py` | `output/nature_strength/`（QA 在 `archive/`） |
| 组会修订 | `revise_group_meeting_figures.py` | `output/group_meeting_revision/`；内嵌 `pub/` 是待确认副本，不删 |
| 集成故事图 | `analyze_ai_doctor_assistance.py`；`build_expert_stack.py`；`thyrfig_*.py`；`merge_thyropada_integrated_pdf.py` | `output/integrated/` |
| 探索图集 | `explore_*.py`；`merge_exploration_figures.py` | `output/exploration/` |
| 共识可视化 | `consensus_ai_viz/run_all.py` | `output/consensus_ai_viz/` |
| AI–团队加料 | `ai_team_enriched/run_all.py` | `output/ai_team_enriched/` |
| 医生/AI 活表 | `export_physician_comparison_excels.py`；`merge_ai_doctor_comparison.py`；`eval_ai_2000_from_prod.py`；`polish_physician_metrics_cn_nature.py`；`build_physician_metrics_en_xlsx.py` | `output/physician_metrics/` |
| 生产 EDA | `prod_eda_nature.py` | `output/eda/` |
| 答题进展/名册快照 | 无脚本 | `output/snapshots/` |
| 四人叠图 | `plot_stack_four_nature.py` 等 | `output/stack_four_nature/`（当前无落盘） |


## 工作规则

- 先找同名测试；多数研究脚本在 `tests/test_<script>.py` 有布局、指标或口径约束。
- 明确输入快照与输出目录，避免默认读取“最新文件”导致不可复现。
- 不覆盖唯一生产导出；数据修复脚本先 dry-run 或生成审计文件。
- 指标口径必须区分全量、去重、排除反馈、医院/职称/年限分层。
- 图表源数据与最终图同时保留可追溯关系；最终图不能仅凭可重建假设删除。
- `.tmp/` 可能保存 Railway 快照、模型和大压缩包；逐项核验，不整目录清理。

## 定位方法

```powershell
rg -n "def |class |OUTPUT|output|read_csv|read_excel|DATABASE_URL" scripts\<name>.py
rg -n "<script_stem>|import .*<module>" tests
```

## 验证

优先运行目标脚本的同名测试。全量科研测试需要 `numpy`、`matplotlib`、表格/PDF 等额外依赖；缺依赖时报告环境缺口，不要改变分析逻辑来绕过导入错误。


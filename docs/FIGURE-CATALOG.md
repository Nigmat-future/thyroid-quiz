# ThyroPADA 图 / Excel / 绘图脚本清单

生成：2026-08-27。范围仅 `F:\甲状腺Web`。不删除 TIFF。活表与根目录出图脚本已定向到主题目录。

终稿判定：以当前合并脚本实际收入的主文 PDF 为准，不是“目录里最新的文件”。`figure1` 在 `pub/`、`nature_strength/`、`integrated/` 不是同一张图。

| 代号 | 含义 |
|---|---|
| 终稿 | 当前主文或补材合并集收入 |
| 审稿变体 | 同题备用构图，未进 `figures_combined.pdf` |
| 探索 | 叙事/可视化包，未进主文合并集 |
| 组会独有 | 组会修订包特有，待确认是否替代主文 |
| 待确认副本 | 与另一主题同名，哈希不同，禁止当垃圾删 |
| 运维活表 | 可重建的医生/AI 指标簿；脚本仍写入 `output/` 根 |
| 快照 | 无脚本、日期副本、人工核对 |
| 中间稿 | 预览、旧面板、字体试验 |
| 无落盘 | 脚本有默认路径，当前目录不存在或文件不在 |

本轮归位后的落盘见“当前落盘”。脚本常量仍指向“脚本默认写出”。

## 总表

| 主题 | 入口脚本 | 输入快照 | 脚本默认写出 | 当前落盘 | 终稿? |
|---|---|---|---|---|---|
| 医生分层主文 | `scripts/pub_stratified_analysis.py` 调 `pub_plot_figures.py`；`merge_pub_figures.py` | `.tmp/auc_curve_points.json`；`.tmp/auc_curve_points_no_feedback.json`；`.tmp/prod_users.json`；`.tmp/ai_2000_metrics_bal_gbm45.json`；`.tmp/stack_four_ai_scores.csv` | `output/pub/`；`output/pub/supplementary/`；`figures_combined.pdf` | 同左 | **终稿**：`figure1_cohort_{years,title,region}`；`figure2_performance_{years,title,region}`；`figure2_center_forest`；`figure3_strategy_{years,title,region}`；`table1_cohort.xlsx`；`main_metrics.xlsx`；`pairwise_pvalues.xlsx`；`inferential_stats.json`；`manifest.json`（2026-08-12） |
| 医生分层补材 | 同上 `build_supplementary`；`pub_eda_ext_difficulty_time_learning.py` | 同上；`.tmp/answers_export.csv` | `output/pub/supplementary/`；`output/pub/eda_ext/` | 同左 | **终稿（补材）**：`fig_s_*`、`table_s1/s2/s3.xlsx`、`eda_ext` 图和 `eda_ext_tables.xlsx` |
| 医生分层审稿变体 | `plot_center_forest_polished.py`；`plot_figure2_hospital_tier3.py`；`plot_figure2_region_extended.py`；`pub_plot_figures` 的 hospital 面板 | 分层分析内存对象 / 同上快照 | `output/pub/figure2_center_forest_{polished,auc_focus,auc_focus_v2}`；`figure2_center_bar_auc`；`figure{1,2,3}_*_hospital`；`output/pub/review/` | 同左 | **审稿变体**。forest 四个变体各约 105 MB TIFF，未进 `MAIN_FIGURES` |
| 专家团主文 | `scripts/thyrfig_nature_strength.py` → `scripts/nature_strength/` | `output/integrated/expert_stack_oof_scores.csv`；`expert_stack_strategy_metrics.csv`；`.tmp/stack_four_ai_scores.csv` | `output/nature_strength/` | 同左；QA 已进 `archive/` | **终稿**：`figure1_sensitivity_malignant_rescue`；`figure2_hard_uncertain_rescue`；`figure3_selective_assistance`；`figure4_selective_collaboration`；`figure5_panels_b_to_g`；`figure5_conditional_auc`；`figure5_expert_team_composite`；`thyropada_nature_strength_main.pdf`（及 `_fixed` 别名）；配套 csv/json |
| 专家团 Figure 5 合成 | `scripts/thyrfig_figure5_composite.py` | 同上；外置 `D:\Desktop\Figure 5.pdf` | `output/nature_strength/`；桌面副本 | 同左 | **终稿**（合成页）。桌面路径是外部依赖 |
| 专家团中间稿 | （历史手工/预览，无入口） | — | — | `output/nature_strength/archive/` | **中间稿**：`_preview_*`、`_qa_*`、`font_fixed/`、旧 `figure5_panels_b_to_f`。下次跑 Figure 5 可能在主题根再写一份 `b_to_f` |
| 组会修订 | `scripts/revise_group_meeting_figures.py` | 分层快照；`output/integrated/expert_stack_oof_scores.csv`；外置 `D:\Desktop\Figure` | `output/group_meeting_revision/`；桌面 `Final/` | 同左 | **组会独有**：`figure4_study_schematic`；`center_auc_forest_corrected`；`ai_assistance_sensitivity`；`interpretation_notes`。**待确认副本**：`group_meeting_revision/pub/` 与 `output/pub/` 重叠 40 个同名文件，抽样 TIFF 哈希不同，不删 |
| 集成故事图 | `analyze_ai_doctor_assistance.py`；`build_expert_stack.py`；`compare_thyropada_vs_expert_stack_auc.py`；`thyrfig_direct.py`；`thyrfig_team_comparison.py`；`thyrfig_story_*.py`；`thyrfig_auc_operating_point.py`；`thyrfig_physician_performance.py`；`merge_thyropada_integrated_pdf.py` | `.tmp/stack_four_ai_scores.csv`；`.tmp/ai_2000_matched_scores.csv`；`.tmp/feedback_question_ids.json` | `output/integrated/` | 同左 | **探索**。`figure_auc_operating_point` 为该目录最新图（2026-08-26） |
| 探索图集 | `explore_decision_styles.py`；`explore_human_ai_complementarity.py`；`explore_case_calibration_abstention.py`；`explore_robustness_learning.py`；`merge_exploration_figures.py` | `.tmp/answers_export.csv`；`.tmp/stack_four_ai_scores.csv`；`.tmp/ai_2000_matched_scores.csv` | `output/exploration/` | 同左 | **探索**。目录内已有 README |
| 共识可视化 | `scripts/consensus_ai_viz/run_all.py` | `.tmp/stack_four_ai_scores.csv`；`data/thyroid_quiz.db`；`storage/` | `output/consensus_ai_viz/{figures,tables,narrative}/` | 同左 | **探索** |
| AI–团队加料 | `scripts/ai_team_enriched/run_all.py` | 集成 csv；`.tmp/stack_four_ai_scores.csv`；`.tmp/answers_export.csv` | `output/ai_team_enriched/{figures,tables,narrative}/` | 同左 | **探索** |
| 四人专家叠图 | `plot_stack_four_nature.py`；`plot_expert_average_metrics.py`；`plot_expert_metric_details.py`；`plot_expert_stacking_vs_thyropada.py`；`plot_ground_truth_distribution.py` | `.tmp/stack_four_ai_scores.csv`；`.tmp/stack_four_metrics.json` | `output/stack_four_nature/` | **无落盘**（目录已不存在） | 无落盘 |
| 医师 ROC/指标图 | `plot_auc_nature.py`；`plot_metrics_table_nature.py` | `.tmp/auc_curve_points.json`；`.tmp/prod_users.json` | `output/physician_metrics/` | 同左（再跑才有图） | **运维活表** 配套图 |
| 生产 EDA | `prod_eda_nature.py` | `.tmp/auc_curve_points.json`；`.tmp/prod_users.json` | `output/eda/` | 同左（再跑才有落盘） | **探索** |
| 医生指标活表 | `export_physician_comparison_excels.py`；`merge_ai_doctor_comparison.py` | `.tmp/auc_curve_points.json`；`.tmp/auc_curve_points_no_feedback.json`；`.tmp/prod_users.json`；`.tmp/feedback_question_ids.json`；`.tmp/ai_2000_metrics.json` | `output/physician_metrics/` | 同左 | **运维活表** |
| ThyroPADA 指标簿 | `eval_ai_2000_from_prod.py`（`merge_ai_doctor_comparison.py` 会覆写同名 xlsx）；`diagnose_fujian_and_honest_auc.py`；`finalize_recalibrated_ai_metrics.py`；`boost_h2o_decontam_auc.py`；`train_h2o_12k_val_2000*.py`；`rescore_unmatched_45dim.py` | `.tmp/answers_dl.csv` 或 `answers_export.csv`；`.tmp/feedback_question_ids.json`；外置 FNA 评分 | `output/physician_metrics/AI_2000_metrics*.xlsx`；`.tmp/ai_2000_metrics*.json` | `AI_2000_metrics.xlsx` 已在该目录；变体再跑才有 | **运维活表** |
| 中英指标簿 | `polish_physician_metrics_cn_nature.py`；`build_physician_metrics_en_xlsx.py` | 上表中文活表；`.tmp/physician_metrics_en_{name,hospital}_key.csv` | `output/physician_metrics/答题情况_四表合并.xlsx`；`output/physician_metrics/physician_metrics_combined_en.xlsx` | 同左 | **运维活表**。`四表合并` 无独立生成脚本，polish 就地写 |
| 答题进展快照 | 无脚本（全库搜不到写入点） | 人工投放 | — | `output/snapshots/` | **快照**：`答题进展.xlsx` 及 0805–0826 日期副本、`_已核对`、`.inspect.ndjson` |
| 30 名医生名册/批次 | 无脚本 | 人工投放 | — | `output/snapshots/` | **快照**：`医院分级_医生职称_工作年限_30名医生.xlsx`；`医生批次金标准对照_20260715_30位/` 及 zip；说明 docx |
| 组会补表 | `group_meeting_revision_excel.py`（由 `revise_group_meeting_figures.py` 调用） | 分层 records；模板 `D:\Desktop\Figure/Supplementary Table.xlsx` | 桌面 `Final/Supplementary Table_final.xlsx` | 桌面；仓库内未见该 xlsx | 外置 |
| 中文组合 PDF | `translate_figures_combined_to_zh.py` | `output/pub/figures_combined.pdf` | 由调用方指定 | 预览曾进 `artifacts/combined_en_preview/` | 预览，非终稿 |
| UI 验收 | 非科研脚本 | 浏览器 | `artifacts/` | `artifacts/` | 不是论文图 |

## `output/pub/` 终稿文件名（与 `merge_pub_figures.MAIN_FIGURES` 一致）

`figure1_cohort_years|title|region`，`figure2_performance_years|title|region`，`figure2_center_forest`，`figure3_strategy_years|title|region`，以及 `figures_combined.pdf`。每种图保留 svg/pdf/png/tiff 四件套是出版需要，不是重复垃圾。

未进合并集：`*_hospital`、`figure2_center_forest_polished`、`figure2_center_forest_auc_focus`、`figure2_center_forest_auc_focus_v2`、`figure2_center_bar_auc`、`pub/review/`。

## 本轮归位（已做，未删 TIFF）

| 动作 | 路径 |
|---|---|
| 活表迁入 | `output/physician_metrics/` |
| 根目录快照迁入 | `output/snapshots/` |
| 专家团 QA/旧面板迁入 | `output/nature_strength/archive/` |
| 组会 `pub/` 只标记 | `output/group_meeting_revision/pub/DUPLICATE.md` |
| 空目录删除 | `output/imagegen/` |
| 脚本默认写出 | 活表/AI xlsx 与医师 ROC 图 → `physician_metrics/`；`prod_eda_nature.py` → `output/eda/` |

TIFF 计数必须仍为 50。组会内嵌 `pub/` 约 670 MB，确认哪边是 2026-08-12 组会当日稿之前不删。


## 下一步（本清单不做）

1. 确认组会 `pub/` 与 `output/pub/` 以哪边为当日稿。
2. 用户点头后再处理 REVIEW_ARCHIVE TIFF（组会副本、forest 变体、`archive/`）。
3. `group_meeting_revision_*` 收成包。

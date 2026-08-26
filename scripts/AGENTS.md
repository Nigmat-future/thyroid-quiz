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


# Stack-four 合并图设计

## 目标

将 `output/stack_four_nature/` 中的 `fig1_roc` 至 `fig6_metrics_table` 合并为一张总览图，同时保留六张原图和既有 `fig_main` 不变。

## 版式

- 采用用户选定的方案 A：3 行 × 2 列均衡网格。
- 面板按阅读顺序排列：
  - a：ROC
  - b：四项 operating metrics
  - c：AUC ranking
  - d：Sensitivity–specificity
  - e：Score concordance heatmap
  - f：Diagnostic metrics table
- 每格使用一致外边距、白色背景，并在左上角加入粗体小写面板编号 a–f。
- 各源图按比例缩放并居中，不拉伸、不裁切数据区域。

## 输出

- 新增 `fig_all_combined.png`
- 新增 `fig_all_combined.pdf`
- 新增 `fig_all_combined.svg`
- SVG/PDF 优先保留矢量内容和可编辑文本；PNG 作为高分辨率预览。

## 实现边界

- 使用现有 Python 后端完成组合和导出。
- 不修改指标数据、图中名称、颜色或数值。
- 不覆盖任何现有图文件。

## 验收

- 三种合并格式均能打开。
- 六个面板均存在且顺序正确。
- `ThyroPADA` 名称完整显示，旧称不重新出现。
- 面板无拉伸、无裁切，编号不遮挡图中标题或坐标轴。

# ThyroPADA 与医生性能比较主图设计

## 结论

在同一 Web-2000 配对队列中，ThyroPADA 的总体 AUC 高于四位医生的多数一致结果；其性能优势在困难病例中更明显。

## 图形契约

- 图形类型：定量比较主图（双栏宽度，单页）。
- 后端：Python / Matplotlib。
- 队列：Web-2000；仅使用同一病例上的 ThyroPADA、专家团和四位专家读者结果。
- 输出：可编辑 PDF/SVG，高分辨率 PNG/TIFF，以及可追溯的 JSON 摘要。
- 输出位置：独立的 `output/pub/thyropada_vs_physician_performance_zh/` 目录；禁止覆盖既有 `figures_combined.pdf` 或任何已有源图。

## 面板

- a：专家团多数一致与 ThyroPADA 的配对 ROC，以及 AUC、95% CI、DeLong P 值。
- b：四位医生、专家团与 ThyroPADA 的 AUC 点估计；ThyroPADA 用统一红色基准线直接比较。
- c：按病例难度的严格准确率（医生 0.5 分视为弃权、不计正确）；显示 ThyroPADA 与医生均值差值。
- d：固定工作点下的灵敏度–特异度散点，显示医生高特异度与 ThyroPADA 高灵敏度的不同表现。

## 审稿风险控制

- 不把生产队列的 46,751 条作答与 Web-2000 混为头对头比较。
- 所有比较明确为 Web-2000 配对队列，写明 n=2,000 与恶性数。
- AUC 显示配对自助法区间与 DeLong 双侧 P；固定工作点明确阈值和医生弃权规则。

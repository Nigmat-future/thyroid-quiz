# B 阶段清理候选清单

生成时间：2026-07-23  
范围：仅 `F:\甲状腺Web`  
状态：推荐的 B 阶段已完成；已清理确定性缓存、`node_modules` 和经用户确认的 Railway 重复副本。

## 汇总

| 风险级别 | 路径 | 文件数 | 大小（MiB） | B 阶段建议 | 恢复方式 |
|---|---:|---:|---:|---|---|
| REVIEW_ARCHIVE | `.tmp/` | 302 | 918.66 | 已删除两项经逐文件哈希确认的 Railway 重复副本；其余继续保护 | 从保留归档或原始生产导出恢复 |
| REVIEW_ARCHIVE | `output/` | 356 | 1,275.42 | 区分最终科研交付与可重建中间稿 | 按固定输入和脚本重跑；人工校对结果可能不可恢复 |
| REVIEW_REBUILD | `.venv/` | 2,524 | 91.65 | 本轮保留；科研依赖未完整声明 | `uv sync --extra dev` 后仍需补科研依赖 |
| SAFE_REBUILD | `node_modules/` | 387 | 9.08 | **已删除（2026-07-23）** | `npm ci` |
| REVIEW_REBUILD | `Git/` | 2 | 6.10 | 先确认误放工具用途 | 按来源重新下载/安装 |
| SAFE_REBUILD | 项目内 `**/__pycache__/` | 263 | 3.56 | **已删除（2026-07-23）** | Python 自动重建 |
| REVIEW_ARCHIVE | `artifacts/` | 42 | 1.81 | 先判断是否仍需视觉验收证据 | 重新运行视觉检查；人工证据可能丢失 |
| REVIEW_REBUILD | `terminals/` | 24 | 0.05 | 体积小，确认会话工具用途 | 通常不可恢复历史会话 |
| REVIEW_REBUILD | `mcps/` | 43 | 0.04 | 体积小，确认本地集成用途 | 依据原工具配置重建 |
| SAFE_REBUILD | `.pytest_cache/` | 5 | 0.02 | **已删除（2026-07-23）** | pytest 自动重建 |
| SAFE_REBUILD | `.ruff_cache/` | 13 | 0.01 | **已删除（2026-07-23）** | ruff 自动重建 |
| SAFE_REBUILD | `thyroid_quiz.egg-info/` | 5 | <0.01 | **已删除（2026-07-23）** | 重新安装项目时生成 |

确定性缓存约可直接释放 **3.59 MiB**。若同时确认并删除 `node_modules/`，约 **12.67 MiB**；若再确认 `.venv/` 可完整恢复，约 **104.32 MiB**。真正的大空间在 `.tmp/` 与 `output/`，但二者都不是自动清理对象。

本轮实际删除前统计为 **12.662 MiB / 675 个文件**。删除目标均为显式绝对路径；`.venv/`、`.tmp/`、`output/`、`data/`、`storage/` 未进入删除集合。

## Railway 重复性审计（2026-07-23）

三个对象的逐文件 SHA-256 内容完全一致：

| 对象 | 文件数 | 展开字节数 | 与展开目录比较 |
|---|---:|---:|---|
| `.tmp/railway-volume-2000/` | 1,997 | 867,178,287 | 与保留归档一致；**已按用户确认删除** |
| `.tmp/railway-2000-data.tar.gz` | 1,997 | 867,178,287 | 路径、大小、逐文件 SHA-256 全部一致 |
| `.tmp/railway-2000-upload.tar.gz` | 1,997 | 867,178,287 | 与保留归档一致；**已按用户确认删除** |

压缩包本身的 SHA-256 不同，因为封装方式和目录条目不同：

- `railway-2000-data.tar.gz`：`F98039D387544F55764521297305A86DB6D03ED638EB54ED8DE26ACC94362A2B`
- `railway-2000-upload.tar.gz`：`A13F8A9D1DCF5AF964BF48E459424861F0C9177CCD5DFEB364190E3364D8B754`

执行结果：保留 `railway-2000-data.tar.gz`，因为 `.tmp/build_tarball.py` 明确生成该文件，`.tmp/ghmon.ps1` 也引用该名称；经用户确认后删除展开目录和 `railway-2000-upload.tar.gz`，释放约 **1,644.57 MiB**。保留归档重新核验为 1,997 个文件，SHA-256 仍为 `F98039D387544F55764521297305A86DB6D03ED638EB54ED8DE26ACC94362A2B`。删除内容可通过解压该保留归档恢复。

连同此前清理的 12.662 MiB 缓存与依赖目录，本轮 B 阶段累计释放约 **1,657.23 MiB（约 1.62 GiB）**。

## `.tmp/` 高风险内容

| 路径/类型 | 已知大小或数量 | 风险原因 | 建议 |
|---|---:|---|---|
| `.tmp/railway-2000-data.tar.gz` | 约 818.20 MiB | Railway 数据归档，可能是唯一快照 | 核对外部备份与校验和后决定归档/删除 |
| `.tmp/railway-2000-upload.tar.gz` | 约 817.56 MiB | Railway 上传图片归档 | 核对 `storage/` 与远端持久卷后决定 |
| `.tmp/railway-volume-2000/` | 约 827.01 MiB / 1,997 文件 | 包含数据库和大批文件 | 不与 tar 包同时盲删；先证明内容重复 |
| `.tmp/h2o_retrain_boosted/` | 约 24.31 MiB | 训练模型 | 记录训练配置、输入和模型去向后处理 |
| `.tmp/prod_snap_before_20260715_152841/` | 约 11.10 MiB | 生产变更前快照 | 确认回滚窗口和替代备份 |
| `.tmp/rescore_45dim/` | 约 4.49 MiB | 重评分中间证据 | 确认下游结果已固化且可追溯 |
| `.tmp/*.db`, `*.csv`, `*.json` | 多项 | 生产数据库、答题导出、指标输入 | 按消费者脚本逐项追踪 |

备注：上述目录大小存在嵌套，不能把各行简单相加当作可释放空间。

## `output/` 高风险内容

- `output/pub/` 约 884.43 MiB，包含 TIFF、PDF、PNG、SVG、表格、manifest 与组合交付。
- `output/nature_strength/` 与 `output/nature_strength_zh/` 合计约 313 MiB，包含中英文论文图。
- `output/exploration/`、`output/integrated/`、`output/stack_four_nature/` 包含探索图、合并 PDF 和阶段交付。
- 同一图的 PNG/SVG/PDF/TIFF 不能仅按“重复扩展名”处理；出版、编辑和预览分别需要不同格式。

B 阶段若要处理 `output/`，先建立“最终保留清单”和脚本—输入—输出映射，再让用户确认具体文件，不执行整目录删除。

## PROTECTED：不是清理候选

| 路径 | 当前规模 | 原因 |
|---|---:|---|
| `storage/` | 约 10,182.69 MB / 15,107 文件 | 业务题图；默认不可重建 |
| `data/` | 约 133.61 MB / 346 文件 | SQLite、备份、生产反馈和导出 |
| `.git/` | 约 3,372.97 MB | 版本历史、对象、索引与工作树元数据 |
| `app/`, `web/`, `scripts/`, `tests/`, `docs/`, `alembic/` | 混有大量未提交文件 | 当前开发与科研成果，`??` 不代表垃圾 |
| 最终论文图、组合 PDF、人工校对文件 | 分布于 `output/`、`artifacts/` | 可能包含不可重建的人工作业 |

## B 阶段建议顺序

1. 删除 `SAFE_REBUILD` 缓存并重新统计，预计先释放约 3.59 MiB。
2. 检查运行进程和恢复命令后，选择是否删除 `node_modules/`、`.venv/`。
3. 对两个 Railway tar、`railway-volume-2000/` 做文件清单/哈希重复性审计；这是主要潜在释放点。
4. 最后审计 `output/`，仅处理已确认可重建且不是最终交付的中间稿。
5. 每次删除使用解析后的绝对路径，确认目标仍位于 `F:\甲状腺Web`，并在同一 PowerShell 流程内执行。

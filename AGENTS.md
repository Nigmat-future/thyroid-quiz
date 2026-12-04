# PROJECT KNOWLEDGE BASE

**项目：** ThyroPADA（甲状腺超声图像判读、数据标注与科研分析）  
**范围：** 本文件只约束 `F:\甲状腺Web`。

## 开始工作前

1. 先读本文件，再按任务读取对应子目录的 `AGENTS.md`。
2. 用 `git status --short` 区分用户现有改动；未跟踪不等于可删除。
3. 涉及目录整理时再读 `docs/FILE-GOVERNANCE.md`；跨模块定位时读 `docs/PROJECT-MAP.md`。
4. 不要移动、覆盖或删除 `storage/`、`data/`、数据库快照、模型文件和最终科研产物。

## 项目主线

```text
app/                 FastAPI、SQLAlchemy、鉴权、API 与业务服务
web/                 原生 HTML/CSS/ES Modules；无前端构建步骤
alembic/             数据库迁移
tests/               Web 业务、统计、科研脚本与图表回归测试
scripts/             运维脚本 + 医生/AI 科研分析和论文绘图
docs/                规格、设计、项目图谱、文件治理和实施记录
data/                SQLite、生产导出与反馈数据（受保护）
storage/             业务图片（受保护，约 10 GB）
output/, artifacts/  科研输出、最终图表和视觉验收产物
.tmp/                中间工作区；可能含快照、模型、大压缩包，不可整目录盲删
```

## 在哪里找

| 任务 | 首读 | 继续查看 | 关联测试 |
|---|---|---|---|
| 应用入口、页面路由 | `app/main.py` | `app/config.py` | `tests/test_health.py` |
| 登录、注册、角色 | `app/auth.py`, `app/routers/auth.py` | `app/security.py`, `app/models.py` | `tests/test_auth.py` |
| 任务、题目、图片 | `app/routers/tasks.py` | `app/services/storage.py` | `tests/test_tasks.py`, `tests/test_storage.py` |
| 答题、自动保存、提交 | `app/routers/attempts.py` | `app/services/scoring.py` | `tests/test_attempts.py`, `tests/test_attempt_submission.py` |
| 后台与统计导出 | `app/routers/admin.py` | `app/services/csv_export.py`, `app/services/pub_strat_stats.py` | `tests/test_admin*.py`, `tests/test_pub_strat_stats.py` |
| 前端首页/答题/结果 | `web/index.html`, `web/quiz.html`, `web/result.html` | 对应 `web/js/*.js`, `web/styles.css` | `tests/test_ux_improvements.py`, `tests/test_quiz_image_preload.py` |
| 数据库结构变化 | `app/models.py` | `alembic/versions/` | 受影响业务测试 |
| 医生与 AI 对比 | `scripts/` 相应 `analyze_*`, `compare_*`, `thyrfig_*` | `data/`, `.tmp/`, `output/` | 同名 `tests/test_*.py` |
| 论文图表与分层分析 | `docs/FIGURE-CATALOG.md` | `scripts/pub_*.py`, `scripts/plot_*.py`, `output/pub/` | `tests/test_pub_*.py`, `tests/test_*figure*.py` |
| 部署与恢复 | `DEPLOY.md`, `Dockerfile` | `scripts/restore_data.py`, `railway.json`, `fly.toml` | `tests/test_restore_data.py` |

## 局部知识

- 后端：`app/AGENTS.md`
- 前端：`web/AGENTS.md`
- 脚本与科研工作流：`scripts/AGENTS.md`
- 测试：`tests/AGENTS.md`
- 总体图谱：`docs/PROJECT-MAP.md`
- 文件治理：`docs/FILE-GOVERNANCE.md`
- 图/Excel/脚本清单：`docs/FIGURE-CATALOG.md`
- AI 教学评估站（`SITE_PROFILE=teaching`，独立数据库）：`docs/TEACHING-SITE.md`

## 项目约定

- Python 3.11+；FastAPI + SQLAlchemy 2；配置由 `app/config.py` 从根 `.env` 读取。
- 前端直接由 FastAPI 提供静态文件，不引入前端框架或打包链。
- 生产环境不得使用默认 `SECRET_KEY`。
- 测试环境变量必须在导入 `app.*` 前设置；测试用临时 SQLite 和临时 storage。
- 图像以 sha256 命名去重；问题软删除用于保护历史 attempt。
- 已提交 attempt 的计分与题目快照属于研究数据，改动必须有回归测试。
- 医疗科研 UI 遵循 `docs/DESIGN.md`：浅色、低饱和青绿、明确边框、表格化信息；禁用蓝紫渐变、光晕与玻璃拟态。

## 常用命令

```powershell
uv sync --extra dev
uv run alembic upgrade head
uv run uvicorn app.main:app --reload
uv run ruff check app tests scripts
uv run pytest -q
```

当前 `.venv` 可能缺少 `numpy`、`matplotlib` 等科研可选依赖；全量 pytest 若在收集阶段失败，先区分依赖缺失与业务断言失败，不要据此改业务代码。

## 禁止事项

- 不因“未跟踪”“在 `.tmp`”“在 `output`”而判定文件可删。
- 不对 `storage/`、`data/` 执行递归删除、移动或批量改名。
- 不把科研分析脚本误当作 Web 运行入口。
- 不覆盖用户当前未提交改动，不使用 `git reset --hard` 或 `git checkout --` 清理工作树。
- 未经用户确认，不删除大型压缩包、数据库快照、模型、生产导出或最终论文图。


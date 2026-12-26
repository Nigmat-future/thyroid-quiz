# BACKEND KNOWLEDGE

## 范围

`app/` 是 Web 应用主代码。跨模块关系先看根 `AGENTS.md` 与 `docs/PROJECT-MAP.md`。

## 入口与职责

| 位置 | 职责 |
|---|---|
| `main.py` | `create_app()`、中间件、API 注册、静态资源和页面路由 |
| `config.py` | `.env`、数据库、storage、session、上传限制与生产安全门槛 |
| `db.py` | SQLAlchemy engine、Session 与 `get_db()` |
| `models.py` | 用户、任务、题目、attempt、answer 与提交事件模型 |
| `auth.py` | 当前用户、角色守卫、资料完整性守卫 |
| `schemas.py`, `schemas_admin.py` | API 输入输出边界 |
| `routers/` | HTTP 权限、校验与业务编排 |
| `services/` | 计分、存储、导出、去重、分层统计等可复用逻辑 |

## 修改路线

- 新增/修改 API：先定位 `routers/*.py`，再判断逻辑应留在路由还是进入单一职责 service。
- 改数据字段：同步检查 `models.py`、schemas、Alembic 迁移、CSV/统计消费者和测试 fixture。
- 改角色权限：同时检查 `auth.py`、相关路由依赖和 doctor/author/admin 三类测试。
- 改提交/计分：保护 submitted 锁定、题目总数快照、答案正确性回填和隐私约束。
- 改图片路径：保持相对 storage 根目录与 sha256 去重约定。

## 关键不变量

- 教学站只在首次有效同意和基线提交时分组，入口为 `routers/teach.py` 和 `services/trial_allocation.py`。
  修改时同时检查分组记录、历史学员、并发名额与导出，详见 `docs/TEACHING-SITE.md`。

- 生产环境默认 `SECRET_KEY` 必须拒绝启动。
- doctor 在提交前不能获得 ground truth。
- 已提交 attempt 不可通过普通答题接口继续修改。
- 软删除题目不得破坏历史答卷解释能力。
- 数据清洗、去重和重开 attempt 必须可审计，不能偷偷写入路由副作用。

## 验证

```powershell
uv run ruff check app tests
uv run pytest -q tests/test_auth.py tests/test_tasks.py tests/test_attempts.py tests/test_attempt_submission.py tests/test_admin.py
```

若只改 service，优先跑同名或直接消费者测试，再跑相关路由测试。科研依赖缺失造成的 collection error 与 Web 回归分开报告。


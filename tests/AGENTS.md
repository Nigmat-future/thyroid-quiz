# TEST KNOWLEDGE

## 测试环境

`conftest.py` 在导入 `app.*` 前设置临时 `DATABASE_URL`、`SECRET_KEY`、`STORAGE_DIR` 和 `APP_ENV`。测试直接用 `Base.metadata.create_all()` 建临时 SQLite，不通过 Alembic。

不要在测试模块顶层提前导入会冻结生产配置的对象；新增 fixture 时保持数据库与 storage 隔离。

## 测试路由

| 变更 | 首选测试 |
|---|---|
| 登录、角色、资料完整性 | `test_auth.py` |
| 教学站分层随机、并发入组、历史名额与基线导出 | `test_trial_allocation.py`、`test_teach.py` |
| 任务、题目、FNA 计分 | `test_tasks.py`, `test_fna_binary_scoring.py` |
| 答题、提交、隐私 | `test_attempts.py`, `test_attempt_submission.py`, `test_doctor_result_privacy.py` |
| 后台、用户与 attempt 指标 | `test_admin.py`, `test_admin_user_metrics.py`, `test_admin_attempt_metrics.py` |
| 图片存储/压缩 | `test_storage.py`, `test_image_compression.py` |
| 数据恢复/初始化 | `test_restore_data.py`, `test_seed_fna_task.py` |
| 科研统计 | 对应 `test_pub_*.py`, `test_explore_*.py`, `test_expert_*.py` |
| 图表与 PDF | 对应 `test_*figure*.py`, `test_merge_*.py`, `test_thyrfig_*.py` |
| 科研输出目录 | `test_research_output_paths.py` |
| 前端行为 | `test_ux_improvements.py`, `test_quiz_image_preload.py` |

## 编写约定

- 一个测试锁定一个可观察行为；修 bug 先写能复现的失败测试。
- Web 测试使用真实 FastAPI TestClient 与临时数据库，除非外部系统确实不可用，不要过度 mock。
- 时间、文件路径和数据顺序必须确定；使用 `tmp_path` 和固定 fixture。
- 统计测试明确 cohort、去重、缺失值与分母，避免只断言文件存在。
- 图表测试优先断言数据、面板、标签和布局约束，不绑定无意义的像素细节。

## 运行

```powershell
uv run pytest -q tests\test_auth.py
uv run pytest -q tests\test_attempt_submission.py
uv run pytest -q
```

当前环境全量收集可能因缺少 `numpy`、`matplotlib` 等科研依赖失败。先运行受影响的最小集合；将 collection error、断言失败和警告分别报告。


# ThyroPADA 项目图谱

本图谱是 `F:\甲状腺Web` 的快速导航层。先读根 `AGENTS.md`；进入后端、前端、脚本或测试目录时，再读对应局部 `AGENTS.md`。

## 应用组件

```mermaid
flowchart LR
    Browser["浏览器：web 页面与 JS"] --> Main["app/main.py：页面与静态挂载"]
    Browser --> Routers["app/routers：/api 接口"]
    Routers --> Auth["app/auth.py：用户、角色、资料门槛"]
    Routers --> Services["app/services：计分、存储、统计、导出"]
    Routers --> Models["app/models.py：ORM"]
    Services --> Models
    Models --> DB["data/：SQLite 或 DATABASE_URL"]
    Services --> Images["storage/：sha256 图片"]
    Migrations["alembic/versions：迁移"] --> DB
    Tests["tests：临时 DB/storage 回归"] --> Routers
    Tests --> Services
```

## 页面、脚本与 API

```mermaid
flowchart TB
    Login["login/register.html"] --> AuthJS["js/auth.js"]
    Home["index.html"] --> HomeJS["js/home.js"]
    Baseline["teach_baseline.html"] --> Guide["/teach/guide · teach_guide.js"]
    Baseline --> Enroll["POST /api/teach/baseline · 同意与基线"]
    Enroll --> Allocation["services/trial_allocation.py · 分层置换区组"]
    Allocation --> AllocationDB["trial_allocations · 私有序列及已用位置"]
    TeachQuiz["teach_quiz.html · quiz.js"] --> Guide
    Guide --> GuideData["teach_guide_data.js · 图例分组及配对"]
    Guide --> TeachAPI["routers/teach.py · 教学图"]
    Quiz["quiz.html"] --> QuizJS["js/quiz.js"]
    Result["result.html"] --> ResultJS["js/result.js"]
    Author["author*.html"] --> AuthorJS["js/author.js"]
    Admin["admin.html"] --> AdminJS["js/admin.js"]
    AuthJS --> AuthAPI["routers/auth.py"]
    HomeJS --> TasksAPI["routers/tasks.py"]
    QuizJS --> AttemptsAPI["routers/attempts.py"]
    ResultJS --> AttemptsAPI
    AuthorJS --> TasksAPI
    AdminJS --> AdminAPI["routers/admin.py"]
    Common["js/api.js：fetch/session"] --> AuthJS
    Common --> HomeJS
    Common --> QuizJS
    Common --> ResultJS
    Common --> AuthorJS
    Common --> AdminJS
```

## 科研数据流

```mermaid
flowchart LR
    Prod["生产数据库/导出"] --> Data["data/：受保护快照与反馈"]
    Prod --> Temp[".tmp/：中间快照、模型、压缩包"]
    Storage["storage/：业务图片"] --> Research["scripts：清洗、指标、分层、绘图"]
    Data --> Research
    Temp --> Research
    Research --> Tables["output：CSV/XLSX/JSON"]
    Research --> Figures["output：PNG/SVG/PDF/TIFF"]
    Figures --> Integrated["scripts/integrated + merge_*：组合交付"]
    Integrated --> Final["output/pub 等最终科研产物"]
    ResearchTests["tests/test_pub_* / test_thyrfig_* / test_explore_*"] --> Research
```

## 任务路由

| 要做什么 | 首读文件 | 关联实现 | 优先测试 | 产物/数据 |
|---|---|---|---|---|
| 登录、注册、权限 | `app/auth.py`, `app/routers/auth.py` | `app/security.py`, `app/models.py` | `tests/test_auth.py` | `data/thyroid_quiz.db` |
| 任务与题库 | `app/routers/tasks.py` | `app/schemas.py`, `app/services/storage.py` | `tests/test_tasks.py`, `tests/test_storage.py` | `storage/images/` |
| 答题与自动保存 | `app/routers/attempts.py` | `web/js/quiz.js`, `app/models.py` | `tests/test_attempts.py` | attempts/answers 表 |
| 提交与计分 | `app/routers/attempts.py` | `app/services/scoring.py` | `tests/test_attempt_submission.py`, `tests/test_fna_binary_scoring.py` | attempt 快照 |
| 结果隐私 | `app/routers/attempts.py` | `web/js/result.js` | `tests/test_doctor_result_privacy.py` | 提交后结果 |
| 后台用户与 attempt | `app/routers/admin.py` | `web/js/admin.js`, `app/schemas_admin.py` | `tests/test_admin.py`, `tests/test_admin_user_metrics.py` | 管理 API |
| CSV 导出 | `app/services/csv_export.py` | `app/routers/admin.py` | `tests/test_admin.py` | 下载 CSV |
| 数据库结构变化 | `app/models.py` | `alembic/versions/` | 相关 Web 测试 | SQLite/PostgreSQL |
| 首页/答题/结果 UI | 对应 `web/*.html` | 对应 `web/js/*.js`, `web/styles.css` | `tests/test_ux_improvements.py` | `artifacts/` 视觉证据 |
| 医生与 AI 比较 | `scripts/analyze_ai_doctor_assistance.py` | `scripts/compare_*`, `scripts/stack_*` | `tests/test_ai_doctor_assistance.py`, `tests/test_expert_stack*.py` | `output/` 表与图 |
| 医生分层分析 | `scripts/pub_stratified_analysis.py` | `app/services/pub_strat_stats.py` | `tests/test_pub_stratified_analysis.py`, `tests/test_pub_strat_stats.py` | `output/pub/` |
| EDA 与学习曲线 | `scripts/prod_eda_nature.py` | `scripts/pub_eda_ext_*.py`, `scripts/explore_*.py` | `tests/test_pub_eda_ext_figure_layout.py`, `tests/test_explore_*.py` | `output/exploration/` |
| 论文主图 | `scripts/pub_plot_figures.py` | `scripts/plot_*.py`, `scripts/thyrfig_*.py` | `tests/test_pub_plot_figures.py`, `tests/test_thyrfig_*.py` | `output/pub/`, `output/nature_strength*/` |
| 图、Excel、画图脚本 | `docs/FIGURE-CATALOG.md` | `scripts/AGENTS.md` | 对应 `tests/test_pub_*`、`test_thyrfig_*` | `output/<主题>/` |
| 合并与翻译 PDF | `scripts/merge_*.py` | `scripts/integrated/`, `scripts/translate_*.py` | `tests/test_merge_*.py`, `tests/test_figure_pdf_translation.py` | 组合 PDF/预览 |
| Railway/Fly 部署 | `DEPLOY.md`, `Dockerfile` | `railway.json`, `fly.toml`, `scripts/restore_data.py` | `tests/test_restore_data.py` | 持久卷 data/storage |
| 本地清理 | `docs/FILE-GOVERNANCE.md` | `.gitignore`, 清理候选清单 | 路径/体积/Git 状态检查 | 不直接删除受保护内容 |

## 阅读顺序

1. 根 `AGENTS.md`：确定范围、安全边界和任务入口。
2. `docs/FIGURE-CATALOG.md`：图/Excel/脚本对应与终稿判定。
3. 对应目录 `AGENTS.md`：读取局部约定。
4. 本图谱的任务路由行：打开实现与测试。
5. 修改前检查 `git status --short`；修改后运行最小相关测试，再扩大验证。


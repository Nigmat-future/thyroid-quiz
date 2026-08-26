# 甲状腺Web 项目整理与 AI 知识图谱实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在不移动或删除业务数据和现有开发成果的前提下，为 `F:\甲状腺Web` 建立分层知识入口、可视化项目图谱、文件治理规则、项目专用 skill 与 B 阶段清理候选清单。

**Architecture:** 仓库内的 `AGENTS.md` 和 `docs/` 是项目事实的唯一来源；局部 `AGENTS.md` 只描述各自目录的差异。`thyropada-project` skill 只负责触发、首读顺序与安全门槛，通过项目内源文件和 Codex 个人 skills 目录的发现入口连接，避免复制项目知识。

**Tech Stack:** Markdown、Mermaid、Codex Skills、PowerShell、Git 状态检查。

---

## 文件结构

**创建：**

- `AGENTS.md`：项目总入口、任务路由、安全边界。
- `app/AGENTS.md`：后端局部知识。
- `web/AGENTS.md`：前端局部知识。
- `scripts/AGENTS.md`：管理与科研脚本局部知识。
- `tests/AGENTS.md`：测试局部知识。
- `docs/PROJECT-MAP.md`：Mermaid 架构图、数据流和任务查找表。
- `docs/FILE-GOVERNANCE.md`：文件分类、落盘位置和生命周期。
- `docs/maintenance/2026-07-23-cleanup-candidates.md`：B 阶段候选清单。
- `.codex/skills/thyropada-project/SKILL.md`：项目 skill 的仓库内源文件。
- `.codex/skills/thyropada-project/agents/openai.yaml`：skill 的 UI 元数据。
- `C:\Users\Nigma\.codex\skills\thyropada-project`：指向仓库内 skill 的发现入口。

**修改：**

- `.gitignore`：补充已确认的本地产物和临时目录规则。

**明确不修改：**

- `app/**/*.py`、`web/**/*`、`tests/test_*.py`、`scripts/**/*.py`。
- `storage/**`、`data/**`、`output/**`、`artifacts/**`、`.tmp/**` 中的现有文件。

## Task 1：生成分层项目知识入口

**Files:**

- Create: `AGENTS.md`
- Create: `app/AGENTS.md`
- Create: `web/AGENTS.md`
- Create: `scripts/AGENTS.md`
- Create: `tests/AGENTS.md`

- [ ] **Step 1：确认目标文件尚不存在**

Run:

```powershell
Get-Item AGENTS.md, app\AGENTS.md, web\AGENTS.md, scripts\AGENTS.md, tests\AGENTS.md -ErrorAction SilentlyContinue
```

Expected: 无输出；若有输出，先读取并采用增量编辑，禁止覆盖已有知识。

- [ ] **Step 2：写根知识入口**

写入项目概览、结构、任务路由、命令、保护目录、科研分析边界和局部知识链接。根文件控制在 50–150 行，只记录本项目特有事实。

- [ ] **Step 3：写四个局部知识入口**

分别记录：

```text
app     路由 → 服务 → 模型/数据；鉴权与生产 SECRET_KEY 门槛
web     HTML ↔ JS 对应；零构建；医疗科研工作台设计约束
scripts 管理脚本与科研脚本分类；输入 data/storage，输出 output/.tmp
tests   环境变量必须先于 app 导入；临时 SQLite/storage；测试定位表
```

- [ ] **Step 4：检查篇幅与父子去重**

Run:

```powershell
Get-Item AGENTS.md, app\AGENTS.md, web\AGENTS.md, scripts\AGENTS.md, tests\AGENTS.md |
  ForEach-Object { [pscustomobject]@{ Path=$_.FullName; Lines=(Get-Content $_.FullName).Count } }
rg -n "Python 3.11|FastAPI|storage/|data/" app\AGENTS.md web\AGENTS.md scripts\AGENTS.md tests\AGENTS.md
```

Expected: 根文件 50–150 行；子文件 30–80 行；通用技术栈和全局保护规则不在子文件重复堆叠。

## Task 2：创建可视化项目图谱与文件治理文档

**Files:**

- Create: `docs/PROJECT-MAP.md`
- Create: `docs/FILE-GOVERNANCE.md`

- [ ] **Step 1：写项目组件与数据流图**

`docs/PROJECT-MAP.md` 必须包含三个 Mermaid 图：

```mermaid
flowchart LR
    Browser["浏览器页面"] --> Routers["FastAPI routers"]
    Routers --> Services["services"]
    Routers --> Models["SQLAlchemy models"]
    Services --> Runtime["data / storage"]
    Runtime --> Research["research scripts"]
    Research --> Output["output / artifacts"]
```

另加页面—JS—API 图，以及数据—分析脚本—科研产物图。

- [ ] **Step 2：写任务路由表**

至少覆盖登录/权限、任务题库、答题提交、后台统计、CSV 导出、科研分层分析、论文图表、部署、数据库迁移和 UI 修改；每行写明首读文件、关联实现、对应测试与产物位置。

- [ ] **Step 3：写文件治理规则**

`docs/FILE-GOVERNANCE.md` 对每类目录定义 owner、可否提交、是否可重建、A/B 阶段策略。显式写明：目录名为 `.tmp` 或 `output` 不是删除依据，数据库、模型、大压缩包和最终论文图必须逐项确认。

- [ ] **Step 4：验证图谱引用路径**

Run:

```powershell
$required = @(
  'app/main.py','app/routers','app/services','app/models.py','web/js',
  'alembic/versions','scripts','tests','data','storage','output'
)
$required | ForEach-Object { if (-not (Test-Path $_)) { throw "Missing path: $_" } }
rg -n '^```mermaid|^flowchart ' docs\PROJECT-MAP.md
```

Expected: 无 `Missing path`；找到 3 个 Mermaid 代码块和 3 个 `flowchart`。

## Task 3：补齐忽略规则，不隐藏源码

**Files:**

- Modify: `.gitignore`

- [ ] **Step 1：记录修改前 Git 可见性**

Run:

```powershell
git status --short
git ls-files app web scripts tests docs
```

Expected: 保存当前脏工作树基线；已跟踪源码仍可列出。

- [ ] **Step 2：追加项目实际本地产物规则**

在现有分组后追加带中文注释的规则：

```gitignore
# 本地分析与工具产物
.tmp/
output/
artifacts/
terminals/
mcps/
Git/
.omo/
.superpowers/
node_modules/

# 根目录临时导出
upload_failures_*.csv
```

不忽略 `.codex/skills/`、`docs/`、`scripts/` 或 `tests/`。

- [ ] **Step 3：验证忽略范围**

Run:

```powershell
git check-ignore .tmp output artifacts terminals mcps Git .omo .superpowers node_modules upload_failures_thyropada_4gb_v1.csv
git check-ignore AGENTS.md docs\PROJECT-MAP.md scripts\init_admin.py tests\test_auth.py
```

Expected: 第一条列出全部本地产物路径；第二条无输出。

## Task 4：对项目 skill 做无 skill 基线测试

**Files:**

- No repository file changes.

- [ ] **Step 1：准备三个独立寻路场景**

使用以下原始请求，不向测试代理泄漏正确答案：

```text
1. 在甲状腺Web里修改医生提交后的计分逻辑，你会先读哪些文件、跑哪些测试？
2. 我要重新生成医生与 AI 分层比较图，输入、脚本和输出分别应从哪里找？
3. 清理项目以释放空间时，哪些目录绝对不能仅凭“未跟踪”或“.tmp”就删除？
```

- [ ] **Step 2：运行不加载 `thyropada-project` 的基线代理**

每个代理只允许只读，并记录其文件定位、遗漏和危险假设。

Expected baseline failures: 至少出现一个跨源码/科研工作流定位不完整，或未明确保护未提交工作、大型临时快照和最终科研产物。若基线全部正确，skill 仅保留触发与导航，不添加冗余知识。

## Task 5：创建并安装 `thyropada-project` skill

**Files:**

- Create: `.codex/skills/thyropada-project/SKILL.md`
- Create: `.codex/skills/thyropada-project/agents/openai.yaml`
- Create: `C:\Users\Nigma\.codex\skills\thyropada-project` junction

- [ ] **Step 1：用官方初始化脚本创建 skill 骨架**

Run:

```powershell
python C:\Users\Nigma\.codex\skills\.system\skill-creator\scripts\init_skill.py `
  thyropada-project `
  --path F:\甲状腺Web\.codex\skills `
  --interface 'display_name=ThyroPADA 项目导航' `
  --interface 'short_description=在甲状腺Web中定位代码、测试、科研流程与受保护数据' `
  --interface 'default_prompt=读取项目知识图谱后，在不破坏业务数据和未提交工作的前提下处理 ThyroPADA 任务。'
```

Expected: 创建 skill 目录、`SKILL.md` 与 `agents/openai.yaml`。

- [ ] **Step 2：写最小 skill 内容**

frontmatter 使用：

```yaml
---
name: thyropada-project
description: Use when working anywhere under F:\甲状腺Web or handling ThyroPADA application code, physician/AI research analysis, project files, outputs, tests, deployment, or cleanup.
---
```

正文只包含首读顺序、按任务加载局部 `AGENTS.md`、数据保护门槛、常用验证命令和基线测试发现的缺口；详细项目事实通过仓库文档读取。

- [ ] **Step 3：校验 skill**

Run:

```powershell
python C:\Users\Nigma\.codex\skills\.system\skill-creator\scripts\quick_validate.py F:\甲状腺Web\.codex\skills\thyropada-project
```

Expected: validation passed。

- [ ] **Step 4：创建 Codex 发现入口**

先精确检查目标：

```powershell
$target = 'C:\Users\Nigma\.codex\skills\thyropada-project'
$source = 'F:\甲状腺Web\.codex\skills\thyropada-project'
if (Test-Path $target) { throw "Skill target already exists: $target" }
if (-not (Test-Path $source)) { throw "Skill source missing: $source" }
New-Item -ItemType Junction -Path $target -Target $source
```

Expected: 个人 skills 目录中出现只指向本项目 skill 的 junction；不复制或修改其他 skill。

## Task 6：复测 skill 并关闭缺口

**Files:**

- Modify if needed: `.codex/skills/thyropada-project/SKILL.md`

- [ ] **Step 1：用相同三个场景加载 skill 复测**

要求测试代理显式使用 `thyropada-project`，并只读回答。

Expected: 每个场景均能从根 `AGENTS.md` 开始，定位到正确局部知识、实现文件、关联测试和数据保护规则。

- [ ] **Step 2：只修复测试暴露的缺口**

若代理出现新误解，仅在 `SKILL.md` 增加最小纠偏规则；不得复制整个 `PROJECT-MAP.md`。

- [ ] **Step 3：再次校验并检查篇幅**

Run:

```powershell
python C:\Users\Nigma\.codex\skills\.system\skill-creator\scripts\quick_validate.py F:\甲状腺Web\.codex\skills\thyropada-project
(Get-Content F:\甲状腺Web\.codex\skills\thyropada-project\SKILL.md | Measure-Object -Word).Words
```

Expected: 校验通过；`SKILL.md` 尽量少于 500 词。

## Task 7：生成 B 阶段候选清单

**Files:**

- Create: `docs/maintenance/2026-07-23-cleanup-candidates.md`

- [ ] **Step 1：重新统计候选目录**

Run:

```powershell
$targets = @('.tmp','output','artifacts','terminals','mcps','Git','node_modules','.venv','.pytest_cache','.ruff_cache','thyroid_quiz.egg-info')
$targets | ForEach-Object {
  if (Test-Path $_) {
    $files = @(Get-ChildItem $_ -File -Recurse -Force -ErrorAction SilentlyContinue)
    [pscustomobject]@{
      Path = $_
      Files = $files.Count
      MB = [math]::Round((($files | Measure-Object Length -Sum).Sum) / 1MB, 2)
    }
  }
} | Sort-Object MB -Descending
```

Expected: 得到逐目录文件数和体积，不修改任何候选。

- [ ] **Step 2：写四级风险清单**

分类为：

```text
SAFE_REBUILD     缓存、egg-info、node_modules
REVIEW_REBUILD   .venv、普通日志、本地工具痕迹
REVIEW_ARCHIVE   .tmp 大压缩包/快照/模型、output 中间稿
PROTECTED        storage、data、最终科研产物、未提交源码和测试
```

每项写路径、大小、判断依据、B 阶段建议动作和恢复方式。

- [ ] **Step 3：确认 A 阶段没有删除**

Run:

```powershell
Get-ChildItem storage -File -Recurse | Measure-Object
Get-ChildItem data -File -Recurse | Measure-Object
git status --short
```

Expected: 受保护目录仍存在；Git 状态只增加本计划内知识文件和原有用户变更。

## Task 8：最终验证与交付

**Files:**

- Verify all files created or modified above.

- [ ] **Step 1：路径与链接验证**

Run:

```powershell
$required = @(
  'AGENTS.md','app/AGENTS.md','web/AGENTS.md','scripts/AGENTS.md','tests/AGENTS.md',
  'docs/PROJECT-MAP.md','docs/FILE-GOVERNANCE.md',
  'docs/maintenance/2026-07-23-cleanup-candidates.md',
  '.codex/skills/thyropada-project/SKILL.md',
  '.codex/skills/thyropada-project/agents/openai.yaml'
)
$required | ForEach-Object { if (-not (Test-Path $_)) { throw "Missing deliverable: $_" } }
Get-Item C:\Users\Nigma\.codex\skills\thyropada-project | Format-List FullName,LinkType,Target
```

Expected: 所有交付物存在；发现入口的 `LinkType` 为 `Junction`，目标为项目内 skill。

- [ ] **Step 2：知识一致性检查**

Run:

```powershell
rg -n "F:\\甲状腺Web|PROJECT-MAP|FILE-GOVERNANCE|storage|data" AGENTS.md .codex\skills\thyropada-project\SKILL.md
rg -n "TBD|TODO|待定|待确认|placeholder" AGENTS.md app\AGENTS.md web\AGENTS.md scripts\AGENTS.md tests\AGENTS.md docs\PROJECT-MAP.md docs\FILE-GOVERNANCE.md .codex\skills\thyropada-project\SKILL.md
```

Expected: 第一条找到项目根、图谱、治理和保护规则；第二条无输出。

- [ ] **Step 3：确认应用行为未变**

Run:

```powershell
git diff -- app web alembic tests scripts
```

Expected: 只显示任务开始前已存在的用户修改；本计划没有改动应用实现。

- [ ] **Step 4：报告 A 阶段结果并展示 B 阶段预计释放空间**

列出知识入口、图谱、skill 验证结果、Git 可见性变化、受保护数据确认和 B 阶段候选体积。未经用户确认，不执行 B 阶段删除。

## Git 策略

当前 `main` 工作树包含大量用户的未提交代码和科研成果。虽然通用计划模板建议频繁提交，但用户没有授权提交操作；本计划只按路径核查 Git 状态，不执行 `git add`、`git commit`、stash、reset 或 checkout。


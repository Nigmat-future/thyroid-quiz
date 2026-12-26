# AI 教学评估站

与判读研究站共用一套代码，靠 `SITE_PROFILE=teaching` 切换。教学站必须配独立的
`DATABASE_URL` 与 `STORAGE_DIR`：研究站的统计与导出默认所有 attempt 都是独立作答，
两边数据不能混在一个库里。非 teaching 部署下 `/api/teach/*` 整体返回 404。

## 部署

教学站须先在服务私有环境中设置 `TRIAL_BLOCK_SIZES`，值为 JSON 正整数数组。
至少包含两个不同的区组长度，均须为四的倍数。由独立维护随机化的人员保存实际值。
正式研究参数、分配序列与数据库均不得提交到仓库。配置缺失或不合法时教学站拒绝启动。

```powershell
$env:SITE_PROFILE = "teaching"
$env:DATABASE_URL = "sqlite:///./data/teach.db"
$env:STORAGE_DIR = "./storage_teach"
uv run alembic upgrade head
uv run uvicorn app.main:app --port 8001
```

任务、题目、用户、登录沿用原有后台（`/author`、`/admin`）。

## 阅片教学

基线提交成功后进入 `/teach/guide`，可随时进入工作台。已有学员从首页「阅片教学」进入。
测试一、测试二的所有组都可在原作答页打开同一套图例。复习时暂停单题及 AI 前后计时，
保留首答和待确认终答，教学图放大不写入题图放大计数。不新增完成门槛或学习记录。

`web/js/teach_guide_data.js` 按材料编号区分良性（01–02）和恶性（03–10，甲状腺乳头状癌示例）。
单图页的对照入口按 `reference` 选取另一类图，对照页可独立切换两栏，返回单图时保留原来的阅读位置。
点击图像可放大所选区域，点「适应窗口」查看整图。手机可横滑切图或从「选图」目录直达。
新增或更换图例时同步核对文件编号、类别、图注和配对，并运行 `tests/test_teach_guide.py`。

图片与数据库及题图分开维护。将最终版 Word 中 `word/media/` 的十个文件按原名
放入 `STORAGE_DIR` 的同级目录 `reading-guide-v1/`（生产为 `/data/reading-guide-v1/`）。
第 9 张为 `image9.png`，其余为 `image1.jpeg` 至 `image10.jpeg` 中的对应编号。
只保留图片，不上传 Word、描述属性或病例来源信息。迁移或恢复教学站时单独核对持久卷中这十个文件。
图片由 `/api/teach/guide/images/{number}` 下发，学员需登录并完成基线方可访问。
新版本教学图上线前核对与测试题的重合情况，分析时考虑学员可能已在教学中见过同图。

## 研究设计（2026-11-28 起）

- **题库 v2**：Web-2000 全部恶性图（470 张唯一图，来自 472 道题）+ 从 W1000 的 652 张良性图中
  按医师正确率三分位分层随机抽 530 张，共 1,000 张、恶良约 1:1。`scripts/build_teach_bank_v2.py`
  生成 `output/teach_bank_v2/manifest_v2.csv`，`scripts/seed_teach_bank_v2.py --replace-all` 导入（会清空教学库的任务与作答，保留账号）。
- **批次**：10 批 × 100 题，按“良恶性 × 难度”6 格连续蛇形分配，每批 47 道恶性、各批医师基准正确率 66.0%–66.2%。
  第 1–5 批 = 训练（`settings.teach_training_batches`），第 6–10 批 = 测试。学员必须按顺序完成，上一批提交后下一批才解锁。
- **四组**（`app/models.py` 的 `TRIAL_ARM_*` / `TRIAL_ARM_AI_BATCHES`）：AI 按整批分配。第一组全程无 AI；
  第二组第 1 批（100 题）全部有 AI；第三组第 1–3 批（300 题）；第四组第 1–5 批（500 题）。其余训练批和测试批 6–10 都独立作答。
  （`select_ai_question_ids` 的分层抽题仍保留，供批内按比例分配时使用，目前不会触发。）
- **分配时点**：仅学员首次提交全部知情同意与有效基线时随机一次。注册、任务列表和开题均不分配。
  同一份基线重试返回原记录，不能覆盖基线或改组。普通判读站的建卷入口不可用于教学学员。
- **分层**：病理学已修完与未修完（未修读或在修），交叉入组前自报甲状腺 FNA 细胞学涂片图像
  阅片量零张与至少一张。问卷保留三档，不做客观阅片前测。各层独立抽取区组长度，四臂等量随机排列。
- **记录**：迁移 `0015` 仅新增 `trial_allocations`。基线、所取位置、分层依据和分组在同一事务保存。
  基线 CSV 的 `allocation_method` 为 `stratified_block_v1` 时可使用 `trial_stratum`、`allocated_arm`、
  `allocated_at`（UTC）复核。无新序列记录的已有组别标为 `legacy`，保留原组，不推算随机时点和分层。
  旧版 `thyroid_slides_viewed`（组织切片）与新版 `thyroid_fna_slides_viewed`（FNA）分列，不互填。
  导出不含区组大小、序号或待分配位置。
- **名额**：`TRIAL_ARM_CAPACITY` 按组限制，计入已分组的历史学员和停用学员。已满组的位置标记
  `skipped_full` 并按原序顺延，末期存在容量限制。全部满员时拒绝新入组且不写入基线。管理员可查看
  当前配置（`GET /api/teach/arm-capacity`），可停用账号，不能改组、清组、删除已分组学员或变更其学员身份。
- **题序**：同一批题目人人相同，顺序按 用户×批次 种子打乱，写入 `attempts.question_order_json`；学员接口只给本人题序位置，
  不给全局题号和来源备注（来源路径会泄露良恶性）。导出里的 `display_position` 是该学员看到的位置。
- **精简注册与知情同意/基线表**：教学站 `/register`（`web/teach_register.html`）精简为「用户名 + 密码 + 确认密码」，注册后直接进入 `/teach/baseline`（`user_baselines` 表 + `users.baseline_completed_at`），基线表中的真实姓名与就读院校会自动回写到账号信息。管理员可从 `/api/teach/baseline/export.csv` 导出原始条目与自动计算的量表维度分，并在 `/admin` 用户列表直接查看「基线表 / 后测」完成状态。
- **阶段一后测问卷（500 题后）**：完成阶段一「读片训练」（前 500 题）后、解锁阶段二「病理小测」（后 500 题）前，系统自动引导填写 1–2 分钟的 `/teach/post-training`（`user_post_surveys` 表），包含同口径 10 题 AI 信任与依赖量表、疲劳感（0–10 NRS / 眼疲劳 / 专注度 / 疲劳变化）与主观收获；其中全程无 AI 对照组（`g1_ai0`）自动隐藏 AI 信任与依赖 10 题以及「AI 给出的特征提示与解析」选项，只填写疲劳感与主观收获。`/api/teach/post-training/export.csv` 自动附带与基线表配对的 Δ 差值列（`g1_ai0` 对应列留空）。
- **行为遥测与质控汇总**：每题同步记录 AI 前/AI 后分段耗时（`pre_ai_time_seconds`、`post_ai_time_seconds`）、灯箱放大次数（`zoom_count`、`pre_ai_zoom_count`、`post_ai_zoom_count`）以及无感切屏/离焦指标（`blur_count`、`away_seconds`）；注册/登录/访问无感记录匿名设备标识与 IP（`user_device_logs` 表，绝不拦截登录）。`/api/teach/qc-summary.csv` 按人导出秒答率（`< 2s`）、中位分段耗时、放大率、看 AI 后回看放大率、按实际展示题序计算的最长连续同选项连串（straight-lining）、全程与「病理小测」阶段的切屏/离焦统计，以及同设备多号（`shared_device_with_users`）、同账号多设备（`distinct_devices`）与基线同姓名院校（`duplicate_baseline_name_users`）核查标记。病理涂片禁用右键另存、拖拽与手机长按保存（不影响点击放大与双指缩放）。
- **两阶段入口与顺序防跳题**：底层仍按 10 批 × 100 题推进、同批题目人人相同且按用户×批次独立随机打乱，但首页只向学员呈现两个阶段入口——阶段一「读片训练」（前 500 题）与阶段二「病理小测」（后 500 题，完成后解锁）；批内只能按顺序逐题作答，不可跳到未解锁的后续题号。
- **首答锁定与终答可回改记录**：每题选好后点底部主按钮（或 Enter）锁定首答，`answers.first_locked_at` / `answers.pre_ai_answer_text` 写入后首答永不可改。无 AI 的题走 `POST .../questions/{qid}/lock`；有 AI 的题“锁定首答 · 查看 AI”即锁定首答，再在同一排五档选项中选终答并确认。交卷前允许返回已做过的含 AI 题目修改终答，改选后须再次点击确认才会写入数据库；每次确认按序号记入 `answer_final_revisions` 表，支持通过 `/api/teach/final-revisions.csv` 与 `teach_answers.csv` 分析犹豫程度。
- **图片加载加固**：`/storage/{image_path}` 同时支持 `GET` 与 `HEAD`；前端主图预加载后续 5 题，支持 12s 超时检测、指数退避自动重连（最多 4 次）、`HEAD` 401 登录过期探测与重登后自动复原，以及断网恢复/切回前台自动重试。教学站已移除「图片不清晰」与「图片有误」标记按钮。
- **AI 解释文字**：标签与五档概率来自校准模型，文字原为 LLM 原话，356 条与标签矛盾。138 条按每图 16 项描述改写
  （`output/teach_bank_v2/ai_text_audit/`，prompt_version 后缀 `+textfix20261128`）；其余 218 条由 antigravity
  智能体（gemini-4-hydrogen，8 个子智能体）看原图重写（`output/teach_bank_v2/hydrogen_reaudit/`，后缀再加 `+gemini_reaudit20261128`），
  其中 163 条图像形态与标签相矛盾，需人工复核。`seed_teach_bank_v2.py --update-text-in-place` 可在不清空作答的情况下重写文字。

## 作答模式

模式由服务端按分组与批次决定（训练批次按组为 `ai_review` 或 `independent`，测试批次一律 `independent`），
写在 `attempts.mode`，批次内不能切换。`ai_assist` 仍保留在代码里，但教学站不再分配。

| 模式 | AI 建议何时可见 | 额外记录 |
|---|---|---|
| `independent` 独立作答 | 始终不可见 | 无 |
| `ai_assist` AI 辅助 | 打开题目即显示 | 首次查看时间 |
| `ai_review` AI 后复核 | 保存首答之后，由判读者点开 | 首答快照、查看时间、最终判读及确认时间 |

放行由服务端判定（`POST /api/teach/attempts/{id}/questions/{qid}/ai`），前端拿不到未放行的建议。

### AI 后复核的两次作答

1. 学生先独立判读。点“锁定判读并查看 AI 建议”后，这次判读写入 `answers.pre_ai_answer_text`，此后普通保存不能再改判读。
2. 显示 AI 的建议与解析，学生必须再选一次：维持首答，或改成别的等级（`POST .../questions/{qid}/final`）。
   结果写入 `answers.answer_text`，确认时间写入 `answers.ai_final_at`，每题只能确认一次。
3. 所有题都确认最终判读后才能提交，服务端同样会校验。

首答、AI 建议、终答三者都有了，就能判断每道题上 AI 的影响，导出里的 `ai_effect` 列即是：
`wrong_to_right`（带对）、`right_to_wrong`（带错）、`stayed_right`、`stayed_wrong`。
是否跟了 AI 看 `final_agrees_with_ai`，是否改判看 `changed_after_ai`。

## 导入 AI 建议

AI 建议离线生成后一次性导入，所有判读者看到同一份内容。某题的建议一旦被任何人查看过就不再允许覆盖（返回在 `locked` 里）。

`PUT /api/teach/tasks/{code}/ai-suggestions`（author / admin）：

```json
{
  "model_name": "模型名称与版本",
  "source_kind": "llm",
  "prompt_version": "v1",
  "items": [
    {
      "image_sha256": "题目图片的 sha256（或用 question_id）",
      "suggested_label": "倾向不是癌",
      "confidence_level": "medium",
      "features": ["细胞排列较疏松", "未见明显核沟"],
      "rationale": "一两句说明。"
    }
  ]
}
```

- `suggested_label` 必须是任务的判读选项之一。
- `confidence_level` 取 `high` / `medium` / `low` 或留空，界面标注为“模型自述把握”，不当作概率。
- `probabilities`（各选项概率）只有 `source_kind` 为 `classifier` 时才接受；大语言模型自报的百分比会被拒绝。
- 一个批次全部题目都有建议后，该批次才能以 AI 模式开始。

## 导出

`GET /api/teach/export.csv`（admin）：每行一条作答，含 `mode`、`pre_ai_answer`、`final_answer`、
`ai_label`、`ai_revealed_at`、`ai_final_at`、`changed_after_ai`、`final_agrees_with_ai`、
`pre_ai_correct`、`final_correct`、`ai_correct`、`ai_effect`、`ai_disagree_reason`、`ground_truth`。
对错判定沿用提交计分的规则（FNA 任务按良恶性方向判对）。

## 代码位置

| 内容 | 位置 |
|---|---|
| 接口 | `app/routers/teach.py`, `app/schemas_teach.py` |
| 数据结构 | `app/models.py`（`Attempt.mode`、`Answer.pre_ai_*`、`AiSuggestion`），迁移 `0009` |
| 页面 | `web/teach_home.html`, `web/teach_quiz.html`, `web/teach.css` |
| 脚本 | `web/js/teach_home.js`, `web/js/ai_panel.js`, `web/js/teach_sheet.js`（单列布局的题目抽屉）；作答逻辑复用 `web/js/quiz.js` |
| 测试 | `tests/test_teach.py` |

## 单列布局（手机、窄屏）

宽度不超过 1000px 时作答页换成单列，交互也跟着变，不只是重排：

- 底部固定一条操作条，中间的主按钮始终是“下一步”（`#flow-btn`，文字与动作由 `quiz.js` 的 `syncFlow()`
  和 `ai_panel.js` 的 `pendingStep()` 决定），上方一行说明当前是第几步。
- AI 栏里的“锁定”“确认”按钮在单列下不显示，由主按钮承担，同一件事只有一个入口。
- 进度、题号、立即保存、提交收进底部抽屉，从标题条的“题目 n / m”打开。
- AI 辅助模式把 AI 的结论放在选项正上方（`#ai-inline`），不用先滚到下面看完再滚回来。
- 教学站（`lock_first_answer`）：电脑端主按钮同样显示在底部操作条；终答在主选项区选（选项上标出“首答”“AI”），
  AI 栏只展示建议和首答/AI/终答对照，不再需要在栏内往下滑。宽度 ≤1180px 时 AI 卡片放在选项正上方。
  “不采纳 AI 的理由”输入框已去掉（接口仍接受旧数据）。

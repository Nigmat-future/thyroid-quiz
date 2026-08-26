# ThyroPADA 用户体验改进 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax.

**Goal:** 改进医生进度感知、自动保存信任、提交结束态和管理员后台信息分层。

**Architecture:** 后端只扩展批次进度响应字段；医生端通过原生 JS 管理保存状态和结果 CTA；管理员端用前端视图切换隐藏次要字段，不改变现有 API 和权限。每个行为先添加回归测试，再实现最小改动。

**Tech Stack:** FastAPI、SQLAlchemy、pytest、原生 HTML/CSS/ES Module JavaScript。

---

### Task 1: 批次进度接口

**Files:**
- Modify: `app/routers/tasks.py`
- Test: `tests/test_tasks.py`

- [ ] 添加测试：创建含两个批次的任务，完成一个批次的一部分答案，断言 `/api/tasks/{code}/batches` 返回 `answered` 和 `progress_percent`。
- [ ] 运行该测试，确认当前响应缺少新增字段或数值不匹配。
- [ ] 在批次响应中计算非空答案数和百分比；已提交批次按实际答案数返回，未开始返回 0。
- [ ] 运行批次相关测试，确认通过。

### Task 2: 医生首页整体进度

**Files:**
- Modify: `web/js/home.js`
- Modify: `web/styles.css`
- Test: `tests/test_quiz_image_preload.py` 或新增静态行为测试

- [ ] 添加前端行为断言，锁定任务卡必须包含整体进度、当前进行中批次和下一步动作文案。
- [ ] 运行测试确认当前页面不满足断言。
- [ ] 在任务卡顶部加入进度摘要，按批次状态选择“继续判读”或“开始下一批”。
- [ ] 增加小型进度条和移动端可读布局。
- [ ] 运行前端静态测试和页面冒烟检查。

### Task 3: 自动保存状态和断网恢复

**Files:**
- Modify: `web/quiz.html`
- Modify: `web/js/quiz.js`
- Modify: `web/styles.css`
- Test: 新增前端静态行为测试

- [ ] 添加测试断言：页面存在最后保存状态节点，脚本包含离线提示、联网恢复和脏答案重试路径。
- [ ] 运行测试确认当前实现缺少这些路径。
- [ ] 增加最后保存时间、待同步题数、离线提示和联网恢复自动同步。
- [ ] 保持切题前保存、提交前全量保存和现有错误文案。
- [ ] 运行测试并检查保存状态在桌面/移动布局中的可见性。

### Task 4: 结果页结束态和下一步动作

**Files:**
- Modify: `web/result.html`
- Modify: `web/js/result.js`
- Modify: `web/styles.css`
- Test: 新增前端静态行为测试

- [ ] 添加测试断言：结果页包含提交成功文案、隐私说明和任务总览入口。
- [ ] 运行测试确认当前页面不满足断言。
- [ ] 加入成功状态区和明确的返回任务总览 CTA。
- [ ] 加载任务批次，存在下一批时提供下一批入口；不改变结果数据隐私。
- [ ] 运行结果页相关测试和页面冒烟检查。

### Task 5: 管理后台信息分层

**Files:**
- Modify: `web/admin.html`
- Modify: `web/js/admin.js`
- Modify: `web/styles.css`
- Test: 新增前端静态行为测试

- [ ] 添加测试断言：后台有管理视图/研究视图切换，并且默认视图不直接展开全部研究字段。
- [ ] 运行测试确认当前后台没有该分层。
- [ ] 给用户表和判读记录表增加独立的视图切换，默认显示管理字段，研究视图显示详细指标和埋点。
- [ ] 保持详情按钮、筛选器、导出入口和数据 API 不变。
- [ ] 运行静态测试和视觉 QA。

### Task 6: 全量验证

**Files:**
- Verify: `app/routers/tasks.py`, `web/js/home.js`, `web/js/quiz.js`, `web/js/result.js`, `web/js/admin.js`, `web/styles.css`

- [ ] 运行目标测试。
- [ ] 运行完整 pytest，记录现有基线失败与本次改动失败的区别。
- [ ] 运行 `ruff check app tests`，记录未解决的既有格式问题。
- [ ] 使用桌面和移动视口检查首页、答题页、结果页和管理后台。

# FRONTEND KNOWLEDGE

## 范围

`web/` 是由 FastAPI 直接提供的原生静态前端；没有 React/Vue，也没有打包步骤。

## 页面与脚本

| 页面 | 主要脚本 | 用途 |
|---|---|---|
| `login.html`, `register.html` | `js/auth.js` | 登录、注册、资料流程 |
| `index.html` | `js/home.js` | 任务列表和继续答题入口 |
| `quiz.html` | `js/quiz.js` | 图像判读、导航、自动保存和提交 |
| `result.html` | `js/result.js` | 分数、逐题结果和历史解释 |
| `author.html`, `author_task.html` | `js/author.js` | 题库和图片维护 |
| `admin.html` | `js/admin.js` | 用户、attempt、统计与导出 |
| `teach_guide.html` | `js/teach_guide.js`、`js/teach_guide_data.js`、`teach_guide.css` | 基线后与答题中共用单图和良恶对照，图片部署见 `docs/TEACHING-SITE.md` |
| `teach_home.html`, `teach_quiz.html` | `js/teach_home.js`, `js/ai_panel.js`, `js/teach_sheet.js`, `teach.css` | AI 教学评估站首页与作答页；作答逻辑复用 `js/quiz.js`，DOM id 必须与 `quiz.html` 保持一致 |
| 全站 | `js/api.js`, `styles.css` | fetch/session 处理和统一视觉系统 |

## 修改规则

- 教学站基线表使用 `thyroid_fna_slides_viewed` 表示既往 FNA 阅片量，不沿用旧组织切片题的答案。
  分组由服务器在基线提交时完成，后台只读。详见 `docs/TEACHING-SITE.md`。

- HTML、对应 JS、API 响应和相关测试必须一起核对；不要只改 DOM 名称的一侧。
- `api.js` 是网络与未登录处理的公共入口，不在各页面重复 fetch 包装。
- 保存状态必须表达保存中、成功、失败；答题备注和答案变化都不能静默丢失。
- 题号状态不能只依赖颜色；保持键盘 focus-visible 与足够触摸目标。
- 新增资源使用相对路径，确保 FastAPI 静态挂载和页面直接打开路径一致。

## 视觉基线

以 `docs/DESIGN.md` 为准：临床科研工作台、浅色底、低饱和青绿、明确边框、紧凑表格。禁止蓝紫渐变、光晕、玻璃拟态、营销式 hero 和装饰性英文 eyebrow。

桌面端优先判读效率，移动端必须自然堆叠；主图区域可以保留深色背景以适配超声图边缘。尊重 `prefers-reduced-motion`。

## 验证

```powershell
uv run pytest -q tests/test_ux_improvements.py tests/test_quiz_image_preload.py tests/test_doctor_result_privacy.py
```

涉及真实页面交互时，补做桌面与移动视口视觉检查；不要用截图替代行为测试。


// 教学评估站首页：四组随机对照。前 5 批为训练（按组提供 AI），后 5 批为测试（全部独立判读），按顺序解锁。
import { apiGet, apiPost, fetchMe } from "./api.js";
import { ensureProfileComplete, isProfileIncomplete } from "./profile.js";

const $ = (id) => document.getElementById(id);
const UNIFIED_MODE = "ai_review";
const TRIAL_ARM_META = {
  g1_ai0: {
    label: "第一组",
    chipClass: "chip-muted",
    desc: "你被随机分到第一组：全部 1,000 题均独立判读，不显示 AI 建议。",
  },
  g2_ai100: {
    label: "第二组",
    chipClass: "chip-ai",
    desc: "你被随机分到第二组：第 1 批 100 题提供 AI 建议；第 2–10 批共 900 题独立判读。",
  },
  g3_ai300: {
    label: "第三组",
    chipClass: "chip-ai",
    desc: "你被随机分到第三组：第 1–3 批共 300 题提供 AI 建议；第 4–10 批共 700 题独立判读。",
  },
  g4_ai500: {
    label: "第四组",
    chipClass: "chip-ai",
    desc: "你被随机分到第四组：第 1–5 批共 500 题提供 AI 建议；第 6–10 批共 500 题独立判读。",
  },
};
const PHASE_LABEL = { training: "训练", test: "测试" };
const taskFilters = new Map(); // task.code -> "all" | "todo" | "in_progress" | "submitted"
let cachedTasks = [];

function activeModeOf(batch) {
  return batch?.effective_mode || UNIFIED_MODE;
}

function isBatchPlayable(batch) {
  const modeOk = activeModeOf(batch) === "independent" || Boolean(batch?.ai_ready);
  return modeOk && batch?.unlocked !== false;
}

function batchAiNote(batch) {
  return batch.ai_count ? "本批全部含 AI" : "全部独立判读";
}

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

function batchProgressCount(state) {
  if (!state) return 0;
  return Number.isFinite(Number(state.completed)) ? Number(state.completed) : Number(state.answered || 0);
}

function summarizeTasks(tasks) {
  let totalBatches = 0;
  let submittedBatches = 0;
  let totalQuestions = 0;
  let completedQuestions = 0;
  let resumeTarget = null;
  let nextFreshTarget = null;

  for (const task of tasks) {
    for (const batch of task.batches || []) {
      const mode = activeModeOf(batch);
      totalBatches += 1;
      totalQuestions += Number(batch.total || 0);
      const state = batch.modes?.[mode] || { status: "not_started", answered: 0, completed: 0 };
      const done = state.status === "submitted" ? Number(batch.total || 0) : batchProgressCount(state);
      completedQuestions += done;
      if (state.status === "submitted") {
        submittedBatches += 1;
      } else if (state.status === "in_progress" && isBatchPlayable(batch) && !resumeTarget) {
        resumeTarget = { task, batch, state, done, mode };
      } else if (state.status === "not_started" && isBatchPlayable(batch) && !nextFreshTarget) {
        nextFreshTarget = { task, batch, state, done: 0, mode };
      }
    }
  }

  const pct = totalQuestions > 0 ? Math.min(100, Math.round((completedQuestions / totalQuestions) * 100)) : 0;
  return {
    totalBatches,
    submittedBatches,
    totalQuestions,
    completedQuestions,
    pct,
    primaryTarget: resumeTarget || nextFreshTarget,
    isResuming: Boolean(resumeTarget),
  };
}

function renderResumeBanner(tasks) {
  const banner = $("resume-banner");
  if (!banner) return;
  if (!tasks.length) {
    banner.classList.add("hidden");
    return;
  }
  const summary = summarizeTasks(tasks);
  banner.classList.remove("hidden");

  // 窄屏且已有作答进度时自动折叠三步说明，让批次入口直接出现在首屏。
  const details = $("protocol-details");
  if (details && summary.completedQuestions > 0 && window.matchMedia?.("(max-width: 760px)").matches) {
    details.open = false;
  }

  const target = summary.primaryTarget;
  const ctaHtml = target
    ? `<button type="button" class="btn btn-primary resume-cta"
        data-code="${escapeHtml(target.task.code)}"
        data-batch="${target.batch.batch_index}"
        data-mode="${escapeHtml(target.mode)}">
        ${summary.isResuming
          ? `继续第 ${target.batch.batch_index + 1} 批（已完成 ${target.done}/${target.batch.total}）`
          : `开始第 ${target.batch.batch_index + 1} 批（共 ${target.batch.total} 题）`}
      </button>`
    : `<span class="chip chip-success">全部可用批次已提交</span>`;

  const armKey = tasks.find((t) => t.trial_arm)?.trial_arm || "";
  const armMeta = TRIAL_ARM_META[armKey];
  const full = tasks.some((t) => t.enrollment_full);
  const armStrip = armMeta
    ? `<p class="resume-arm-note"><span class="chip ${armMeta.chipClass}">${escapeHtml(armMeta.label)}</span> ${escapeHtml(armMeta.desc)}</p>`
    : full
      ? `<p class="resume-arm-note"><span class="chip chip-muted">名额已满</span> 本研究四个组的名额均已满，暂不能开始作答。</p>`
      : "";

  const subtitle = target
    ? `${escapeHtml(target.task.name)} · 自动保存已开启，支持电脑与手机无缝续答`
    : "你已完成当前开放的所有训练批次，可在下方查看各批提交记录。";

  banner.innerHTML = `
    <div class="resume-banner-main">
      <div class="resume-stats">
        <div class="resume-stat-primary">
          <span class="resume-eyebrow">整体训练进度</span>
          <strong>${summary.completedQuestions} <small>/ ${summary.totalQuestions} 例</small></strong>
        </div>
        <div class="resume-stat-meta">
          <span>已完成批次 <strong>${summary.submittedBatches} / ${summary.totalBatches}</strong></span>
          <span>完成度 <strong>${summary.pct}%</strong></span>
        </div>
      </div>
      <div class="progress-bar resume-progress-bar" role="progressbar" aria-valuenow="${summary.pct}" aria-valuemin="0" aria-valuemax="100">
        <div class="progress-fill" style="width:${summary.pct}%"></div>
      </div>
      <p class="resume-subtitle">${subtitle}</p>
      ${armStrip}
    </div>
    <div class="resume-banner-action">
      ${ctaHtml}
    </div>`;

  banner.querySelector("button[data-mode]")?.addEventListener("click", (e) => start(e.currentTarget));
}

function modeCell(task, batch, mode) {
  const state = batch.modes[mode];
  const done = batchProgressCount(state);
  if (state.status === "submitted") {
    return `
      <div class="batch-action-cell">
        <span class="batch-state-badge is-done">已提交 · ${batch.total}/${batch.total}</span>
        <a class="btn" href="/result/${state.attempt_id}">查看记录</a>
      </div>`;
  }
  if (batch.unlocked === false) {
    return `
      <div class="batch-action-cell">
        <span class="mode-unavailable">完成上一批后解锁</span>
      </div>`;
  }
  if (!isBatchPlayable(batch)) {
    return `
      <div class="batch-action-cell">
        <span class="mode-unavailable">AI 建议待导入</span>
      </div>`;
  }
  const inProg = state.status === "in_progress";
  const pct = batch.total ? Math.min(100, Math.round((done / batch.total) * 100)) : 0;
  const label = inProg ? `继续作答（${done}/${batch.total}）` : "开始作答";
  return `
    <div class="batch-action-cell">
      <div class="batch-mini-progress">
        <span class="batch-state-badge ${inProg ? "is-active" : ""}">${inProg ? `进行中 · 已完成 ${done}/${batch.total}` : `未开始 · 共 ${batch.total} 题`}</span>
        ${inProg ? `<div class="batch-mini-bar"><div style="width:${pct}%"></div></div>` : ""}
      </div>
      <button type="button" class="btn ${inProg ? "btn-primary" : "btn-outline-ink"}"
        data-code="${escapeHtml(task.code)}" data-batch="${batch.batch_index}" data-mode="${mode}">${label}</button>
    </div>`;
}

function filterBatches(batches, filter) {
  if (filter === "todo") {
    return batches.filter((b) => b.modes?.[activeModeOf(b)]?.status !== "submitted");
  }
  if (filter === "in_progress") {
    return batches.filter((b) => b.modes?.[activeModeOf(b)]?.status === "in_progress");
  }
  if (filter === "submitted") {
    return batches.filter((b) => b.modes?.[activeModeOf(b)]?.status === "submitted");
  }
  return batches;
}

function taskCard(task) {
  const armMeta = TRIAL_ARM_META[task.trial_arm || ""];
  const flowLabel = "作答";
  const activeFilter = taskFilters.get(task.code) || "all";
  const allBatches = task.batches || [];
  const submittedCount = allBatches.filter((b) => b.modes?.[activeModeOf(b)]?.status === "submitted").length;
  const inProgressCount = allBatches.filter((b) => b.modes?.[activeModeOf(b)]?.status === "in_progress").length;
  const todoCount = allBatches.length - submittedCount;
  const visibleBatches = filterBatches(allBatches, activeFilter);

  const filterBar = allBatches.length > 3 ? `
    <div class="batch-filter-bar" role="tablist" aria-label="批次状态筛选">
      <button type="button" class="filter-pill ${activeFilter === "all" ? "active" : ""}" data-task="${escapeHtml(task.code)}" data-filter="all">全部 (${allBatches.length})</button>
      <button type="button" class="filter-pill ${activeFilter === "todo" ? "active" : ""}" data-task="${escapeHtml(task.code)}" data-filter="todo">待完成 (${todoCount})</button>
      ${inProgressCount ? `<button type="button" class="filter-pill ${activeFilter === "in_progress" ? "active" : ""}" data-task="${escapeHtml(task.code)}" data-filter="in_progress">进行中 (${inProgressCount})</button>` : ""}
      <button type="button" class="filter-pill ${activeFilter === "submitted" ? "active" : ""}" data-task="${escapeHtml(task.code)}" data-filter="submitted">已提交 (${submittedCount})</button>
    </div>` : "";

  const rows = visibleBatches.length
    ? visibleBatches.map((batch) => {
      const batchMode = activeModeOf(batch);
      const state = batch.modes?.[batchMode];
      const rowClass = state?.status === "in_progress"
        ? "is-row-active"
        : state?.status === "submitted"
          ? "is-row-done"
          : "";
      return `
        <tr class="${rowClass}">
          <th scope="row">
            <span class="batch-name">第 ${batch.batch_index + 1} 批 · ${escapeHtml(PHASE_LABEL[batch.phase] || "")}</span>
            <span class="history-subtext">${batch.total} 题 · ${escapeHtml(batchAiNote(batch))}</span>
          </th>
          <td data-label="${escapeHtml(flowLabel)}">${modeCell(task, batch, batchMode)}</td>
        </tr>`;
    }).join("")
    : `<tr><td colspan="2" class="batch-empty-cell">当前筛选下暂无批次。</td></tr>`;

  const armChip = armMeta
    ? `<span class="chip ${armMeta.chipClass}">${escapeHtml(armMeta.label)}</span>`
    : "";

  return `
    <article class="task-card">
      <div class="task-card-head">
        <div>
          <div class="task-title-row">
            <h3>${escapeHtml(task.name)}</h3>
            ${armChip}
          </div>
        </div>
        <span class="task-batch-summary">已完成 <strong>${submittedCount}</strong> / ${allBatches.length} 批</span>
      </div>
      ${filterBar}
      <div class="table-scroll">
        <table class="history-table mode-table">
          <thead><tr><th>批次（1–5 训练 · 6–10 测试）</th><th>作答（每题提交后不可修改；含 AI 的题：首答 → 查看 AI → 终答）</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
    </article>`;
}

async function start(button) {
  const prevText = button.textContent;
  button.disabled = true;
  button.textContent = "正在进入…";
  try {
    const attempt = await apiPost("/api/teach/attempts", {
      task_code: button.dataset.code,
      batch_index: Number(button.dataset.batch),
      mode: button.dataset.mode,
    });
    window.location.href = `/teach/quiz/${attempt.id}`;
  } catch (e) {
    button.disabled = false;
    button.textContent = prevText;
    alert(e.message || "无法开始作答");
  }
}

function paintTaskList() {
  const root = $("tasks-root");
  if (!cachedTasks.length) {
    root.innerHTML = `
      <div class="empty-state-box">
        <h3>暂无开放的作答任务</h3>
        <p class="brand-copy">请等待管理员发布教学任务并导入 AI 辅助数据后再进入。</p>
      </div>`;
    return;
  }
  root.innerHTML = cachedTasks.map(taskCard).join("");
  root.querySelectorAll("button[data-mode]").forEach((button) => {
    button.addEventListener("click", () => start(button));
  });
  root.querySelectorAll("button[data-filter]").forEach((pill) => {
    pill.addEventListener("click", () => {
      taskFilters.set(pill.dataset.task, pill.dataset.filter);
      paintTaskList();
    });
  });
}

async function renderTasks() {
  const root = $("tasks-root");
  try {
    cachedTasks = await apiGet("/api/teach/tasks");
    renderResumeBanner(cachedTasks);
    paintTaskList();
  } catch (e) {
    root.innerHTML = `<p class="feedback" data-kind="error">加载失败：${escapeHtml(e.message)}</p>`;
  }
}

async function render() {
  let me = await fetchMe();
  if (!me) {
    $("auth-state").classList.remove("hidden");
    $("auth-state").innerHTML = `
      <div class="unauth-hero">
        <p class="home-kicker">ThyroMentor · 细胞学人机协同教学平台</p>
        <h2>登录后开始甲状腺 FNA 读片训练</h2>
        <p class="brand-copy">平台支持电脑与手机同步作答，实时保存每道涂片的首答、ThyroMentor 五档校准解析与复核定稿。</p>
        <div class="actions">
          <a href="/login" class="btn btn-primary">登录账号</a>
          <a href="/register" class="btn">注册学员/医师账号</a>
        </div>
      </div>`;
    return;
  }
  if (isProfileIncomplete(me)) me = await ensureProfileComplete(me);
  $("body-after-auth").classList.remove("hidden");
  await renderTasks();
}

render().catch((e) => {
  $("auth-state").classList.remove("hidden");
  $("auth-state").textContent = "加载失败：" + (e?.message || e);
});

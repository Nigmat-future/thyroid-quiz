// 教学评估站首页：两阶段顺序入口（阶段一「读片训练」前 500 题 → 阶段二「病理小测」后 500 题）。
// 底层仍按 100 题/批顺序推进、每人独立随机题序，受试者端不平铺展示全部批次。
import { apiGet, apiPost, fetchMe } from "./api.js";
import { ensureProfileComplete, isProfileIncomplete } from "./profile.js";

const $ = (id) => document.getElementById(id);
const UNIFIED_MODE = "ai_review";

const STAGE_META = {
  training: {
    stepTag: "阶段一",
    title: "读片训练",
    desc: "前 500 例甲状腺病理图像判读训练。系统按顺序逐例呈现，支持随时中断并自动保存进度。",
    startLabel: "开始读片训练",
    continueLabel: "继续读片训练",
  },
  test: {
    stepTag: "阶段二",
    title: "病理小测",
    desc: "后 500 例独立判读测评。完成「读片训练」全部题目后自动解锁，全程独立判读。",
    startLabel: "开始病理小测",
    continueLabel: "继续病理小测",
  },
};

let cachedTasks = [];
let currentMe = null;

function activeModeOf(batch) {
  return batch?.effective_mode || UNIFIED_MODE;
}

function isBatchPlayable(batch) {
  const modeOk = activeModeOf(batch) === "independent" || Boolean(batch?.ai_ready);
  return modeOk && batch?.unlocked !== false;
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

function summarizeStage(task, batches, phaseKey) {
  const list = batches.filter((b) => (b.phase || "training") === phaseKey);
  let totalQuestions = 0;
  let completedQuestions = 0;
  let submittedBatches = 0;
  let activeBatch = null;
  let activeState = null;
  let activeDone = 0;
  let activeMode = UNIFIED_MODE;
  let hasUnlocked = false;
  const submittedRecords = [];

  for (const batch of list) {
    const mode = activeModeOf(batch);
    const state = batch.modes?.[mode] || { status: "not_started", answered: 0, completed: 0 };
    const total = Number(batch.total || 0);
    const done = state.status === "submitted" ? total : batchProgressCount(state);
    totalQuestions += total;
    completedQuestions += done;
    if (batch.unlocked !== false) hasUnlocked = true;

    if (state.status === "submitted") {
      submittedBatches += 1;
      if (state.attempt_id) {
        submittedRecords.push({
          batchIndex: batch.batch_index,
          attemptId: state.attempt_id,
          total,
          phaseKey,
        });
      }
    } else if (!activeBatch && isBatchPlayable(batch)) {
      activeBatch = batch;
      activeState = state;
      activeDone = done;
      activeMode = mode;
    }
  }

  const allDone = list.length > 0 && submittedBatches === list.length;
  const locked = list.length > 0 && !allDone && !hasUnlocked;
  const inProgress = Boolean(
    !allDone && (completedQuestions > 0 || activeState?.status === "in_progress"),
  );
  const pct = totalQuestions > 0 ? Math.min(100, Math.round((completedQuestions / totalQuestions) * 100)) : 0;

  return {
    phaseKey,
    task,
    batches: list,
    totalBatches: list.length,
    submittedBatches,
    totalQuestions,
    completedQuestions,
    pct,
    allDone,
    locked,
    inProgress,
    activeBatch,
    activeState,
    activeDone,
    activeMode,
    submittedRecords,
  };
}

function needsPostTrainingSurvey(task, trainingStage) {
  return Boolean(
    currentMe?.role === "doctor"
    && trainingStage?.allDone
    && !task?.post_training_completed,
  );
}

function summarizeAll(tasks) {
  let totalQuestions = 0;
  let completedQuestions = 0;
  let primaryStage = null;
  let pendingPostSurvey = false;

  for (const task of tasks) {
    const batches = task.batches || [];
    const training = summarizeStage(task, batches, "training");
    const test = summarizeStage(task, batches, "test");
    totalQuestions += training.totalQuestions + test.totalQuestions;
    completedQuestions += training.completedQuestions + test.completedQuestions;
    if (needsPostTrainingSurvey(task, training)) {
      pendingPostSurvey = true;
    }
    if (!primaryStage) {
      if (training.activeBatch) primaryStage = training;
      else if (test.activeBatch) primaryStage = test;
    }
  }

  const pct = totalQuestions > 0 ? Math.min(100, Math.round((completedQuestions / totalQuestions) * 100)) : 0;
  return { totalQuestions, completedQuestions, pct, primaryStage, pendingPostSurvey };
}

function renderResumeBanner(tasks) {
  const banner = $("resume-banner");
  if (!banner) return;
  if (!tasks.length) {
    banner.classList.add("hidden");
    return;
  }
  const summary = summarizeAll(tasks);
  banner.classList.remove("hidden");

  const full = tasks.some((t) => t.enrollment_full);
  const stage = summary.primaryStage;
  const meta = stage ? STAGE_META[stage.phaseKey] : null;

  let ctaHtml;
  if (full) {
    ctaHtml = `<span class="chip chip-muted">名额已满</span>`;
  } else if (summary.pendingPostSurvey) {
    ctaHtml = `<a class="btn btn-primary resume-cta" href="/teach/post-training">填写 1 分钟阶段问卷，解锁「病理小测」→</a>`;
  } else if (stage && stage.activeBatch && meta) {
    const label = stage.inProgress
      ? `${meta.continueLabel}（${stage.completedQuestions} / ${stage.totalQuestions}）`
      : meta.startLabel;
    ctaHtml = `
      <button type="button" class="btn btn-primary resume-cta"
        data-code="${escapeHtml(stage.task.code)}"
        data-batch="${stage.activeBatch.batch_index}"
        data-mode="${escapeHtml(stage.activeMode)}">${escapeHtml(label)}</button>`;
  } else {
    ctaHtml = `<span class="chip chip-success">全部题目已完成</span>`;
  }

  const subtitle = full
    ? "本研究分组名额已满，暂不能开始作答，请联系研究者。"
    : summary.pendingPostSurvey
      ? "恭喜完成「读片训练」全部 500 例！完成一份简短阶段问卷后即可解锁「病理小测」。"
      : stage && meta
        ? `当前阶段：${meta.stepTag} · ${meta.title}（系统按顺序自动推进，实时保存防丢）`
        : "恭喜，你已完成「读片训练」与「病理小测」全部题目。";

  banner.innerHTML = `
    <div class="resume-banner-main">
      <div class="resume-stats">
        <div class="resume-stat-primary">
          <span class="resume-eyebrow">整体进度</span>
          <strong>${summary.completedQuestions} <small>/ ${summary.totalQuestions} 例</small></strong>
        </div>
        <div class="resume-stat-meta">
          <span>总完成度 <strong>${summary.pct}%</strong></span>
        </div>
      </div>
      <div class="progress-bar resume-progress-bar" role="progressbar" aria-valuenow="${summary.pct}" aria-valuemin="0" aria-valuemax="100">
        <div class="progress-fill" style="width:${summary.pct}%"></div>
      </div>
      <p class="resume-subtitle">${escapeHtml(subtitle)}</p>
    </div>
    <div class="resume-banner-action">
      ${ctaHtml}
    </div>`;

  banner.querySelector("button[data-mode]")?.addEventListener("click", (e) => start(e.currentTarget));
}

function stageCardHtml(stage, enrollmentFull, { gatedByPostSurvey = false } = {}) {
  if (!stage.totalBatches) return "";
  const meta = STAGE_META[stage.phaseKey];
  let badgeClass = "chip-muted";
  let badgeText = "未开始";
  if (stage.allDone) {
    badgeClass = "chip-success";
    badgeText = "已完成";
  } else if (gatedByPostSurvey) {
    badgeClass = "chip-ai";
    badgeText = "待填阶段问卷";
  } else if (stage.locked) {
    badgeClass = "chip-muted";
    badgeText = "待解锁";
  } else if (stage.inProgress) {
    badgeClass = "chip-ai";
    badgeText = "进行中";
  }

  let unitNote = "";
  if (stage.allDone) {
    unitNote = `全部 ${stage.totalQuestions} 例已提交归档`;
  } else if (gatedByPostSurvey) {
    unitNote = "已完成「读片训练」！填完 1 分钟阶段问卷即可立即解锁";
  } else if (stage.locked) {
    unitNote = "需先完成「读片训练」全部题目后自动解锁";
  } else if (stage.activeBatch) {
    const posInStage = stage.batches.findIndex((b) => b.batch_index === stage.activeBatch.batch_index) + 1;
    unitNote = `当前单元：第 ${posInStage} / ${stage.totalBatches} 部分（本部分 ${stage.activeDone}/${stage.activeBatch.total} 例）`;
  } else {
    unitNote = "当前部分尚未就绪，请稍候";
  }

  let actionHtml;
  if (enrollmentFull) {
    actionHtml = `<button type="button" class="btn stage-cta" disabled>研究名额已满</button>`;
  } else if (stage.allDone) {
    actionHtml = `<span class="stage-done-note">已完成全部 ${stage.totalQuestions} 例</span>`;
  } else if (gatedByPostSurvey) {
    actionHtml = `<a href="/teach/post-training" class="btn btn-primary stage-cta">填写阶段问卷，解锁「病理小测」→</a>`;
  } else if (stage.locked) {
    actionHtml = `<button type="button" class="btn stage-cta" disabled>完成「读片训练」后解锁</button>`;
  } else if (stage.activeBatch) {
    const label = stage.inProgress
      ? `${meta.continueLabel}（${stage.completedQuestions}/${stage.totalQuestions}）`
      : meta.startLabel;
    actionHtml = `
      <button type="button" class="btn ${stage.inProgress || stage.phaseKey === "training" ? "btn-primary" : "btn-outline-ink"} stage-cta"
        data-code="${escapeHtml(stage.task.code)}"
        data-batch="${stage.activeBatch.batch_index}"
        data-mode="${escapeHtml(stage.activeMode)}">${escapeHtml(label)}</button>`;
  } else {
    actionHtml = `<button type="button" class="btn stage-cta" disabled>等待题目就绪</button>`;
  }

  const cardStateClass = stage.allDone
    ? "is-stage-done"
    : gatedByPostSurvey
      ? "is-stage-active"
      : stage.locked
        ? "is-stage-locked"
        : stage.inProgress
          ? "is-stage-active"
          : "";

  return `
    <article class="stage-card ${cardStateClass}" data-stage="${escapeHtml(stage.phaseKey)}">
      <div class="stage-card-top">
        <span class="stage-step-tag">${escapeHtml(meta.stepTag)}</span>
        <span class="chip ${badgeClass}">${escapeHtml(badgeText)}</span>
      </div>
      <h3 class="stage-card-title">${escapeHtml(meta.title)}</h3>
      <p class="stage-card-desc">${escapeHtml(meta.desc)}</p>
      <div class="stage-progress-box">
        <div class="stage-progress-meta">
          <strong>${stage.completedQuestions} <small>/ ${stage.totalQuestions} 例</small></strong>
          <span>${stage.pct}%</span>
        </div>
        <div class="progress-bar">
          <div class="progress-fill" style="width:${stage.pct}%"></div>
        </div>
        <p class="stage-unit-note">${escapeHtml(unitNote)}</p>
      </div>
      <div class="stage-card-foot">
        ${actionHtml}
      </div>
    </article>`;
}

function submittedRecordsHtml(training, test) {
  const all = [...training.submittedRecords, ...test.submittedRecords];
  if (!all.length) return "";
  const items = all.map((rec) => {
    const meta = STAGE_META[rec.phaseKey] || { title: "" };
    const localIdx = rec.phaseKey === "training"
      ? training.batches.findIndex((b) => b.batch_index === rec.batchIndex) + 1
      : test.batches.findIndex((b) => b.batch_index === rec.batchIndex) + 1;
    return `
      <li>
        <span>${escapeHtml(meta.title)} · 第 ${localIdx} 部分（${rec.total} 例）</span>
        <a class="btn" href="/result/${rec.attemptId}">查看记录</a>
      </li>`;
  }).join("");
  return `
    <details class="submitted-records-card">
      <summary>已提交记录（${all.length} 份）</summary>
      <ul class="submitted-records-list">${items}</ul>
    </details>`;
}

function adminBatchPreviewHtml(task) {
  if (!currentMe || currentMe.role === "doctor") return "";
  const rows = (task.batches || []).map((batch) => {
    const mode = activeModeOf(batch);
    const state = batch.modes?.[mode] || { status: "not_started", completed: 0 };
    const phaseText = batch.phase === "test" ? "病理小测" : "读片训练";
    const aiText = batch.ai_count ? "含 AI" : "独立";
    const statusText = state.status === "submitted"
      ? `已提交`
      : state.status === "in_progress"
        ? `进行中 (${batchProgressCount(state)}/${batch.total})`
        : "未开始";
    const action = state.status === "submitted"
      ? `<a class="btn" href="/result/${state.attempt_id}">查看记录</a>`
      : `<button type="button" class="btn btn-outline-ink" data-code="${escapeHtml(task.code)}" data-batch="${batch.batch_index}" data-mode="${escapeHtml(mode)}">进入</button>`;
    return `<tr><td>第 ${batch.batch_index + 1} 批 · ${phaseText}</td><td>${batch.total} 题 · ${aiText}</td><td>${statusText}</td><td>${action}</td></tr>`;
  }).join("");
  return `
    <details class="submitted-records-card admin-batch-preview">
      <summary>管理员预览：按底层批次进入（仅管理员 / 作者可见）</summary>
      <div class="table-scroll">
        <table class="history-table mode-table">
          <thead><tr><th>批次</th><th>配置</th><th>状态</th><th>操作</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
    </details>`;
}

function taskCard(task) {
  const batches = task.batches || [];
  const training = summarizeStage(task, batches, "training");
  const test = summarizeStage(task, batches, "test");
  const gatedByPostSurvey = needsPostTrainingSurvey(task, training);

  return `
    <section class="task-stage-section">
      <div class="task-stage-head">
        <h2>${escapeHtml(task.name)}</h2>
        <span class="task-batch-summary">共 ${task.n_questions} 例 · 分两个阶段顺序完成</span>
      </div>
      <div class="stage-grid">
        ${stageCardHtml(training, task.enrollment_full)}
        ${stageCardHtml(test, task.enrollment_full, { gatedByPostSurvey })}
      </div>
      ${submittedRecordsHtml(training, test)}
      ${adminBatchPreviewHtml(task)}
    </section>`;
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

function hasAnyAiBatch(tasks) {
  return (tasks || []).some((t) =>
    (t.batches || []).some((b) => activeModeOf(b) !== "independent" && Number(b.ai_count || 0) > 0),
  );
}

function renderProtocol(tasks) {
  const list = $("protocol-steps");
  if (!list) return;
  if (hasAnyAiBatch(tasks)) {
    list.innerHTML = `
      <li>
        <h2>一、顺序作答，不可跳题</h2>
        <p>先完成「读片训练」（前 500 例），全部提交后自动解锁「病理小测」（后 500 例）。每题须按顺序完成后才可进入下一题。</p>
      </li>
      <li class="is-ai-step">
        <h2>二、首答锁定与 AI 辅助</h2>
        <p>含 AI 辅助的病例需先独立完成首答并锁定，随后查看 AI 概率与细胞学依据。首答一经锁定不可修改。</p>
      </li>
      <li>
        <h2>三、终答确认与回改记录</h2>
        <p>参考 AI 后给出终答并点击确认。当前单元交卷前可返回修改终答，改选后须再次点击确认方可记录入库。</p>
      </li>`;
  } else {
    list.innerHTML = `
      <li>
        <h2>一、顺序作答，不可跳题</h2>
        <p>先完成「读片训练」（前 500 例），全部提交后自动解锁「病理小测」（后 500 例）。每题须按顺序完成后才可进入下一题。</p>
      </li>
      <li>
        <h2>二、独立判读与锁定</h2>
        <p>每题请根据涂片镜下特征独立选择判读等级并点击确认锁定，提交后自动进入下一例。</p>
      </li>
      <li>
        <h2>三、实时保存，随时续做</h2>
        <p>系统实时保存每例判读结果并支持多端续做，当前单元全部完成后统一交卷归档。</p>
      </li>`;
  }
}

function paintTaskList() {
  const root = $("tasks-root");
  if (!cachedTasks.length) {
    root.innerHTML = `
      <div class="empty-state-box">
        <h3>暂无开放的作答任务</h3>
        <p class="brand-copy">请等待管理员发布教学任务后再进入。</p>
      </div>`;
    return;
  }
  root.innerHTML = cachedTasks.map(taskCard).join("");
  root.querySelectorAll("button[data-mode]").forEach((button) => {
    button.addEventListener("click", () => start(button));
  });
}

async function renderTasks() {
  const root = $("tasks-root");
  try {
    cachedTasks = await apiGet("/api/teach/tasks");
    renderProtocol(cachedTasks);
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
        <h2>登录后开始甲状腺病理图像读片任务</h2>
        <p class="brand-copy">平台支持电脑与手机同步作答，实时保存每道涂片的判读记录，顺序完成「读片训练」与「病理小测」。</p>
        <div class="actions">
          <a href="/login" class="btn btn-primary">登录账号</a>
          <a href="/register" class="btn">注册学员账号</a>
        </div>
      </div>`;
    return;
  }
  if (isProfileIncomplete(me)) me = await ensureProfileComplete(me);
  currentMe = me;
  if (me.role === "doctor" && !me.baseline_completed) {
    window.location.href = "/teach/baseline";
    return;
  }
  $("body-after-auth").classList.remove("hidden");
  await renderTasks();
}

render().catch((e) => {
  $("auth-state").classList.remove("hidden");
  $("auth-state").textContent = "加载失败：" + (e?.message || e);
});

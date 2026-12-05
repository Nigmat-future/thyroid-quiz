import { apiGet, apiPost } from "./api.js";
import { MODE_LABELS } from "./ai_panel.js?v=20261127a";
import { createLightbox } from "./lightbox.js?v=20260901a";
import { requireLoggedInWithProfile } from "./profile.js";
import { applyTeachingSiteChrome } from "./site_brand.js";

const $ = (id) => document.getElementById(id);
const attemptId = Number(location.pathname.split("/").filter(Boolean).pop() || 0);
let lightbox = null;
let currentFilter = "all";

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

function fmt(d) {
  if (!d) return "-";
  return new Date(d).toLocaleString("zh-CN", { hour12: false });
}

function formatSeconds(seconds) {
  const s = Math.max(0, Math.floor(seconds || 0));
  const m = Math.floor(s / 60);
  const rest = s % 60;
  return m ? `${m}分${String(rest).padStart(2, "0")}秒` : `${rest}秒`;
}

function rowLabel(r, i) {
  return Number.isFinite(r.batch_position) ? r.batch_position + 1 : i + 1;
}

function imageFeedbackLabel(value) {
  if (value === "unclear") return "图片不清晰";
  if (value === "incorrect") return "图片有误";
  return "";
}

async function setupTeachNextBatch(result) {
  const button = $("next-batch-btn");
  if (!button) return;
  try {
    const tasks = await apiGet("/api/teach/tasks");
    const task = (Array.isArray(tasks) ? tasks : []).find((t) => t.code === result.task_code);
    if (!task) return;
    const batches = task.batches || [];
    const batchModeOf = (b) => b.effective_mode || result.mode || "independent";
    const batchStatusOf = (b) => b.modes?.[batchModeOf(b)]?.status || "not_started";
    const remaining = batches.filter((b) => batchStatusOf(b) !== "submitted").length;
    const remainingEl = $("remaining-batches");
    if (remainingEl) {
      remainingEl.textContent = remaining
        ? `你还有 ${remaining} 个部分待完成，系统已自动为你解锁下一部分。`
        : "恭喜，你已完成「读片训练」与「病理小测」全部内容。";
    }
    const next = batches.find((b) => {
      const m = batchModeOf(b);
      return Number(b.batch_index) > Number(result.batch_index || 0)
        && batchStatusOf(b) !== "submitted"
        && b.unlocked !== false
        && (m === "independent" || b.ai_ready);
    }) || batches.find((b) => {
      const m = batchModeOf(b);
      return batchStatusOf(b) !== "submitted"
        && b.unlocked !== false
        && (m === "independent" || b.ai_ready);
    });
    if (!next) return;
    const nextMode = batchModeOf(next);
    const curBatch = batches.find((b) => Number(b.batch_index) === Number(result.batch_index || 0));
    const curPhase = curBatch?.phase || "training";
    const nextPhase = next.phase || "training";
    const needPostSurvey = curPhase === "training" && nextPhase === "test" && !task.post_training_completed;
    if (needPostSurvey) {
      button.textContent = "「读片训练」已完成 · 填写 1 分钟阶段问卷解锁「病理小测」";
      button.classList.remove("hidden");
      button.addEventListener("click", () => {
        window.location.href = "/teach/post-training";
      });
      return;
    }
    if (curPhase === "training" && nextPhase === "test") {
      button.textContent = "「读片训练」已全部完成 · 开始「病理小测」";
    } else if (nextPhase === "test") {
      button.textContent = "继续下一批「病理小测」";
    } else {
      button.textContent = "继续下一批「读片训练」";
    }
    button.classList.remove("hidden");
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        const attempt = await apiPost("/api/teach/attempts", {
          task_code: result.task_code,
          batch_index: Number(next.batch_index),
          mode: nextMode,
        });
        window.location.href = `/teach/quiz/${attempt.id}`;
      } catch (error) {
        $("next-batch-feedback").textContent = error.message || "无法开始下一批";
        $("next-batch-feedback").dataset.kind = "error";
        button.disabled = false;
      }
    });
  } catch {
    // 非教学站或查询失败时静默退回
  }
}

async function setupNextBatch(result, isTeaching) {
  if (isTeaching || (result.mode && result.mode !== "independent")) {
    return setupTeachNextBatch(result);
  }
  const button = $("next-batch-btn");
  if (!button) return;
  try {
    const batches = await apiGet(`/api/tasks/${encodeURIComponent(result.task_code)}/batches`);
    const list = Array.isArray(batches) ? batches : [];
    const remaining = list.filter((batch) => batch.status !== "submitted").length;
    const remainingEl = $("remaining-batches");
    if (remainingEl) {
      remainingEl.textContent = remaining
        ? `本任务还有 ${remaining} 批未完成。`
        : "本任务全部批次已完成。";
    }
    const next = list.find((batch) => {
      return Number(batch.batch_index) > Number(result.batch_index || 0)
        && batch.status !== "submitted";
    });
    if (!next) return;
    button.textContent = next.status === "in_progress" ? "继续下一批" : "开始下一批";
    button.classList.remove("hidden");
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        const attempt = await apiPost("/api/attempts", {
          task_code: result.task_code,
          batch_index: Number(next.batch_index),
        });
        window.location.href = `/quiz/${attempt.id}`;
      } catch (error) {
        $("next-batch-feedback").textContent = error.message || "无法开始下一批";
        $("next-batch-feedback").dataset.kind = "error";
        button.disabled = false;
      }
    });
  } catch {
    // 下一批入口不是结果页的核心内容；批次查询失败时保留返回总览入口。
  }
}

function renderTeachBehaviorSummary(res, rows) {
  const box = $("teach-result-summary");
  if (!box || !res.mode || res.mode === "independent") return;
  const withPre = rows.filter((r) => Boolean(r.pre_ai_answer_text));
  const changed = withPre.filter((r) => r.answer_text && r.answer_text !== r.pre_ai_answer_text).length;
  const kept = withPre.length - changed;
  const agreedAi = rows.filter((r) => r.ai_suggested_label && r.answer_text === r.ai_suggested_label).length;
  box.classList.remove("hidden");
  box.innerHTML = `
    <div class="teach-behavior-strip">
      <div class="summary-card"><span>评估流程</span><strong>${escapeHtml(MODE_LABELS[res.mode] || res.mode)}</strong></div>
      ${res.mode === "ai_review" ? `
        <div class="summary-card"><span>维持首答</span><strong>${kept} 题</strong></div>
        <div class="summary-card"><span>看 AI 后调整</span><strong>${changed} 题</strong></div>
      ` : ""}
      <div class="summary-card"><span>定稿与 AI 一致</span><strong>${agreedAi} 题</strong></div>
    </div>`;
}

function renderRows(res, rows, isTeaching) {
  const root = $("rows-root");
  if (!rows.length) {
    root.innerHTML = `<p class="brand-copy">暂无图像</p>`;
    return;
  }

  const filterBar = $("result-filter-bar");
  const isAiMode = Boolean(res.mode && res.mode !== "independent");
  if (filterBar && (isAiMode || rows.length > 6)) {
    const changedCount = rows.filter((r) => r.pre_ai_answer_text && r.answer_text !== r.pre_ai_answer_text).length;
    const disagreeCount = rows.filter((r) => r.ai_suggested_label && r.answer_text !== r.ai_suggested_label).length;
    const reviewCount = rows.filter((r) => r.review_flag).length;
    filterBar.classList.remove("hidden");
    filterBar.innerHTML = `
      <button type="button" class="filter-pill ${currentFilter === "all" ? "active" : ""}" data-rf="all">全部 (${rows.length})</button>
      ${res.mode === "ai_review" ? `<button type="button" class="filter-pill ${currentFilter === "changed" ? "active" : ""}" data-rf="changed">已修改判读 (${changedCount})</button>` : ""}
      ${isAiMode ? `<button type="button" class="filter-pill ${currentFilter === "disagree" ? "active" : ""}" data-rf="disagree">与 AI 不一致 (${disagreeCount})</button>` : ""}
      ${reviewCount ? `<button type="button" class="filter-pill ${currentFilter === "review" ? "active" : ""}" data-rf="review">标记复查 (${reviewCount})</button>` : ""}`;
    filterBar.querySelectorAll("[data-rf]").forEach((btn) => {
      btn.addEventListener("click", () => {
        currentFilter = btn.dataset.rf;
        renderRows(res, rows, isTeaching);
      });
    });
  }

  const indexed = rows.map((r, i) => [r, i]).filter(([r]) => {
    if (currentFilter === "changed") return Boolean(r.pre_ai_answer_text && r.answer_text !== r.pre_ai_answer_text);
    if (currentFilter === "disagree") return Boolean(r.ai_suggested_label && r.answer_text !== r.ai_suggested_label);
    if (currentFilter === "review") return Boolean(r.review_flag);
    return true;
  });

  if (!indexed.length) {
    root.innerHTML = `<p class="brand-copy">当前筛选条件下暂无记录。</p>`;
    return;
  }

  const imgAlt = isTeaching ? "FNA 细胞学图像" : "超声图像";
  root.innerHTML = indexed.map(([r, i]) => {
    const changed = Boolean(r.pre_ai_answer_text && r.answer_text && r.answer_text !== r.pre_ai_answer_text);
    const agreesAi = Boolean(r.ai_suggested_label && r.answer_text === r.ai_suggested_label);
    return `
      <article class="result-row">
        <button class="result-img" data-img="${escapeHtml(r.image_url)}" data-caption="第 ${i + 1} 题 · 定稿：${escapeHtml(r.answer_text || '-')}">
          <img src="${escapeHtml(r.image_url)}" loading="lazy" alt="${imgAlt}">
        </button>
        <div class="result-row-body">
          <div class="result-row-head">
            <p class="eyebrow">第 ${i + 1} 张图像 · 批内 ${rowLabel(r, i)}</p>
            <div class="result-row-chips">
              ${changed ? `<span class="chip chip-muted">已修改判读</span>` : ""}
              ${r.ai_suggested_label ? `<span class="chip ${agreesAi ? "chip-ai" : ""}">${agreesAi ? "与 AI 一致" : "未采纳 AI"}</span>` : ""}
              ${r.review_flag ? `<span class="chip chip-warning">已标记需复核</span>` : ""}
              ${imageFeedbackLabel(r.image_feedback) ? `<span class="chip">${escapeHtml(imageFeedbackLabel(r.image_feedback))}</span>` : ""}
            </div>
          </div>
          ${r.pre_ai_answer_text ? `<p class="row-line"><span>AI 前首答</span><strong>${escapeHtml(r.pre_ai_answer_text)}</strong></p>` : ""}
          ${r.ai_suggested_label ? `<p class="row-line row-line-ai"><span>AI 建议</span><strong>${escapeHtml(r.ai_suggested_label)}</strong></p>` : ""}
          <p class="row-line"><span>${r.pre_ai_answer_text ? "AI 后定稿" : "我的判读"}</span><strong>${escapeHtml(r.answer_text || "(未判读)")}</strong></p>
          <p class="row-line"><span>用时</span><strong>${formatSeconds(r.time_spent_seconds || 0)}</strong></p>
          ${r.ai_disagree_reason ? `<p class="row-note"><span>不采纳理由</span> ${escapeHtml(r.ai_disagree_reason)}</p>` : ""}
          ${r.note ? `<p class="row-note"><span>备注</span> ${escapeHtml(r.note)}</p>` : ""}
        </div>
      </article>`;
  }).join("");

  root.querySelectorAll("button.result-img").forEach((btn) => {
    btn.addEventListener("click", () => lightbox.open(btn.dataset.img, { caption: btn.dataset.caption || "" }));
    btn.addEventListener("contextmenu", (event) => event.preventDefault());
    const img = btn.querySelector("img");
    if (img) {
      img.draggable = false;
      img.addEventListener("dragstart", (event) => event.preventDefault());
      img.addEventListener("contextmenu", (event) => event.preventDefault());
    }
  });
}

async function load() {
  const isTeaching = await applyTeachingSiteChrome({ page: "result" });
  const me = await requireLoggedInWithProfile();
  if (!me) return;

  let res;
  try {
    res = await apiGet(`/api/attempts/${attemptId}/result`);
  } catch (e) {
    document.querySelector("main").innerHTML = `<section class="panel"><h2>无法加载结果</h2><p class="brand-copy">${escapeHtml(e.message)}</p></section>`;
    return;
  }

  const rows = res.rows || [];
  const answered = Number.isFinite(Number(res.answered))
    ? Number(res.answered)
    : rows.filter((r) => r.answer_text).length;
  const review = rows.filter((r) => r.review_flag).length;
  const unclear = rows.filter((r) => r.image_feedback === "unclear").length;
  const incorrect = rows.filter((r) => r.image_feedback === "incorrect").length;
  const total = Number.isFinite(Number(res.total)) ? Number(res.total) : rows.length;
  const totalSeconds = rows.reduce((sum, row) => sum + Math.max(0, Number(row.time_spent_seconds) || 0), 0);

  if ($("task-name")) $("task-name").textContent = res.task_name;
  if ($("task-meta")) {
    const modeSuffix = res.mode && res.mode !== "independent" ? ` · ${MODE_LABELS[res.mode] || res.mode}` : "";
    $("task-meta").textContent = `任务编码 ${res.task_code} · 批次 ${(res.batch_index || 0) + 1}${modeSuffix} · 提交于 ${fmt(res.submitted_at)}`;
  }
  $("total-time").textContent = formatSeconds(totalSeconds);
  $("answered-num").textContent = answered;
  $("total-num").textContent = total;
  $("review-num").textContent = review;
  $("unclear-num").textContent = unclear;
  $("incorrect-num").textContent = incorrect;
  if (isTeaching) {
    $("unclear-num")?.closest(".summary-card")?.classList.add("hidden");
    $("incorrect-num")?.closest(".summary-card")?.classList.add("hidden");
  }
  $("submitted-at").textContent = fmt(res.submitted_at);
  renderTeachBehaviorSummary(res, rows);
  await setupNextBatch(res, isTeaching);

  if (!lightbox) {
    lightbox = createLightbox({
      overlay: $("lightbox"),
      stage: $("lightbox-stage"),
      image: $("lightbox-image"),
      closeBtn: $("lightbox-close"),
      fitBtn: $("fit-btn"),
      actualBtn: $("actual-btn"),
      zoomInBtn: $("zoom-in-btn"),
      zoomOutBtn: $("zoom-out-btn"),
      scaleLabel: $("lightbox-scale"),
      captionEl: $("lightbox-caption"),
    });
  }
  renderRows(res, rows, isTeaching);
}

load();

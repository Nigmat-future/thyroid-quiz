// 答题主逻辑：load attempt -> 渲染图像 -> 自动保存 -> 提交。
import { apiGet, apiPost, apiPut, apiKeepalive } from "./api.js";
import {
  clearAttemptStore,
  hasSeenQuizIntro,
  loadAttemptStore,
  markQuizIntroSeen,
  saveAttemptStore,
} from "./attempt_store.js";
import { preloadNextQuestionImage } from "./image_preload.js";
import { createSaveQueue } from "./save_queue.js";
import { requireLoggedInWithProfile } from "./profile.js";

const $ = (id) => document.getElementById(id);
const attemptId = Number(location.pathname.split("/").filter(Boolean).pop() || 0);

let attempt = null;
let currentUser = null;
let optionsForDisplay = [];
let answersMap = new Map(); // q_id -> { answer_text, note, review_flag, time_spent_seconds, dirty }
let currentIdx = 0;
let saveQueue = null;
let autoAdvanceTimer = null;
let heartbeatTimer = null;
let questionEnterAt = Date.now();
let lastInputAt = Date.now();
let timeTicker = null;
let isSubmitting = false;
let imagePreloadToken = 0;
let highlightUnanswered = false;
let lastSavedAt = null;
let isOffline = typeof navigator !== "undefined" && navigator.onLine === false;
let timePaused = false;
let sessionModalOpen = false;
let resolvingSession = false;
let ignoreOptionClicksUntil = 0;
let queueState = "idle";
let queueRetryMs = 0;

const SAVE_DEBOUNCE_MS = 600;
const AUTO_ADVANCE_MS = 420;
const HEARTBEAT_MS = 15000;
const IDLE_PAUSE_MS = 120000;
const MAX_QUESTION_SECONDS = 1800;
const MAX_INCREMENT_SECONDS = 180;
const IMAGE_FEEDBACK = {
  unclear: "unclear",
  incorrect: "incorrect",
};

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

function shuffleCopy(arr) {
  const a = [...arr];
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}

function prefersReducedMotion() {
  return Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches);
}

function ensureAnswer(questionId) {
  if (!answersMap.has(questionId)) {
    answersMap.set(questionId, {
      answer_text: "",
      note: "",
      image_feedback: "",
      review_flag: false,
      time_spent_seconds: 0,
      dirty: false,
      rev: 0,
    });
  }
  return answersMap.get(questionId);
}

// 每次本地修改都推进 rev。保存回执只清掉 rev 未变的那些，
// 否则「请求在途时用户又改了这题」会被回执误标为已保存而丢掉。
function markDirty(ans) {
  ans.rev = (ans.rev || 0) + 1;
  ans.dirty = true;
  return ans;
}

function currentQuestion() {
  return attempt.questions[currentIdx];
}

function formatSeconds(seconds) {
  const s = Math.max(0, Math.floor(seconds || 0));
  const m = Math.floor(s / 60);
  const rest = s % 60;
  return m ? `${m}分${String(rest).padStart(2, "0")}秒` : `${rest}秒`;
}

function elapsedOnCurrent() {
  if (!attempt || timePaused || (typeof document !== "undefined" && document.hidden)) return 0;
  const raw = Math.max(0, Math.floor((Date.now() - questionEnterAt) / 1000));
  return Math.min(MAX_INCREMENT_SECONDS, raw);
}

function accrueCurrentTime() {
  if (!attempt || !attempt.questions.length) return;
  const q = currentQuestion();
  const cur = ensureAnswer(q.id);
  const elapsed = elapsedOnCurrent();
  if (elapsed > 0) {
    const next = Math.min(MAX_QUESTION_SECONDS, Math.max(0, cur.time_spent_seconds || 0) + elapsed);
    if (next !== cur.time_spent_seconds) {
      cur.time_spent_seconds = next;
      markDirty(cur);
    }
    questionEnterAt = Date.now();
  }
  updateTimeLabel();
}

function updateTimeLabel() {
  if (!attempt || !$("meta-time")) return;
  const q = currentQuestion();
  const cur = ensureAnswer(q.id);
  $("meta-time").textContent = formatSeconds((cur.time_spent_seconds || 0) + elapsedOnCurrent());
}

function setSaveState(label, kind = "muted") {
  $("save-state").textContent = label;
  $("save-state").className = "chip " + (kind === "success" ? "chip-success" : kind === "error" ? "chip-danger" : "chip-muted");
  $("meta-save").textContent = label;
  updateSaveDetails();
}

function formatSavedTime(date) {
  if (!date) return "尚未在本页保存";
  return `已保存于 ${date.toLocaleTimeString("zh-CN", { hour12: false })}`;
}

function dirtyAnswerCount() {
  if (!attempt) return 0;
  return attempt.questions.reduce((count, question) => {
    return count + (ensureAnswer(question.id).dirty ? 1 : 0);
  }, 0);
}

function updateSaveDetails() {
  const savedEl = $("save-last-saved");
  const pendingEl = $("save-pending-count");
  if (savedEl) savedEl.textContent = formatSavedTime(lastSavedAt);
  if (pendingEl) pendingEl.textContent = `待同步 ${dirtyAnswerCount()} 题`;
}

function persistLocal() {
  if (!attempt) return false;
  const answers = {};
  for (const q of attempt.questions) {
    const cur = ensureAnswer(q.id);
    answers[String(q.id)] = {
      answer_text: cur.answer_text || "",
      note: cur.note || "",
      image_feedback: cur.image_feedback || "",
      review_flag: Boolean(cur.review_flag),
      time_spent_seconds: Math.max(0, cur.time_spent_seconds || 0),
      dirty: Boolean(cur.dirty),
    };
  }
  return saveAttemptStore(attempt.id, { currentIdx, answers });
}

function mergeLocalBackup() {
  const store = loadAttemptStore(attempt.id);
  if (!store?.answers) return store;
  for (const q of attempt.questions) {
    const local = store.answers[String(q.id)];
    if (!local || !local.dirty) continue;
    const cur = ensureAnswer(q.id);
    cur.answer_text = local.answer_text || "";
    cur.note = local.note || "";
    cur.image_feedback = local.image_feedback || "";
    cur.review_flag = Boolean(local.review_flag);
    cur.time_spent_seconds = Math.max(cur.time_spent_seconds || 0, local.time_spent_seconds || 0);
    markDirty(cur);
  }
  return store;
}

function resumeIndex(store) {
  const stored = Number(store?.currentIdx);
  if (Number.isInteger(stored) && stored >= 0 && stored < attempt.questions.length) {
    return stored;
  }
  const firstUnanswered = attempt.questions.findIndex((q) => !ensureAnswer(q.id).answer_text);
  return firstUnanswered >= 0 ? firstUnanswered : 0;
}

function setNetworkState(offline) {
  isOffline = offline;
  const state = $("network-state");
  if (!state) return;
  state.classList.toggle("hidden", !offline);
  state.textContent = offline
    ? "当前处于离线状态，答案已保存在本机，联网后自动重试同步。"
    : "";
  if (offline) setSaveState("离线待同步", "error");
}

function answerHasSavedContent(ans) {
  return Boolean(ans.answer_text || ans.note || ans.review_flag || ans.image_feedback);
}

function questionLabel(q, idx) {
  const pos = Number.isFinite(q.batch_position) ? q.batch_position + 1 : idx + 1;
  return String(pos);
}

function showIntroIfNeeded() {
  const modal = $("intro-modal");
  if (!modal || hasSeenQuizIntro(currentUser?.id)) return;
  const count = attempt.questions.length;
  const minutes = Math.max(8, Math.round(count * 0.4));
  $("intro-batch-copy").textContent =
    `本批共 ${count} 张图像，大约需要 ${minutes} 分钟。可随时离开，进度会自动保存，下次从上次位置继续。`;
  $("intro-options-copy").textContent =
    `五档量表：${(optionsForDisplay.length ? optionsForDisplay : attempt.answer_options).join("、")}。请按图像特征选择最接近的一档，不要空着不答。`;
  modal.classList.remove("hidden");
}

function closeIntro() {
  markQuizIntroSeen(currentUser?.id);
  $("intro-modal")?.classList.add("hidden");
}

async function load() {
  const me = await requireLoggedInWithProfile();
  if (!me) return;
  currentUser = me;
  try {
    attempt = await apiGet(`/api/attempts/${attemptId}`);
  } catch (e) {
    if (e.status === 409) {
      window.location.href = `/result/${attemptId}`;
      return;
    }
    document.querySelector("main")?.replaceWith(Object.assign(document.createElement("div"), {
      className: "panel",
      innerHTML: `<h2>无法加载判读任务</h2><p class="brand-copy">${escapeHtml(e.message)}</p>`,
    }));
    return;
  }

  if (!attempt.questions.length) {
    document.querySelector("main").innerHTML = `<section class="panel"><h2>该任务暂无图像</h2><a class="btn" href="/">返回首页</a></section>`;
    return;
  }

  try {
    const task = await apiGet(`/api/tasks/${encodeURIComponent(attempt.task_code)}`);
    optionsForDisplay = task.randomize_options ? shuffleCopy(attempt.answer_options) : attempt.answer_options;
  } catch {
    optionsForDisplay = attempt.answer_options;
  }

  for (const a of attempt.answers) {
    answersMap.set(a.question_id, {
      answer_text: a.answer_text || "",
      note: a.note || "",
      image_feedback: a.image_feedback || "",
      review_flag: Boolean(a.review_flag),
      time_spent_seconds: Math.max(0, a.time_spent_seconds || 0),
      dirty: false,
      rev: 0,
    });
  }

  saveQueue = createQuizSaveQueue();
  const store = mergeLocalBackup();
  $("task-name").textContent = attempt.task_name;
  $("task-eyebrow").textContent = `图像判读中 · ${attempt.task_code}`;
  $("total-count").textContent = String(attempt.questions.length);
  $("batch-label").textContent = `${(attempt.batch_index || 0) + 1} / ${attempt.batch_total || 1}`;
  $("quiz-shell").hidden = false;

  bindControls();
  bindLightbox();
  setNetworkState(isOffline);
  updateSaveDetails();
  renderNav();
  renderQuestion(resumeIndex(store));
  showIntroIfNeeded();
  if (dirtyAnswerCount() > 0 && !isOffline) {
    flushAllDirty().catch(() => {});
  }
}

function answeredCount() {
  let n = 0;
  for (const q of attempt.questions) {
    if (ensureAnswer(q.id).answer_text) n++;
  }
  return n;
}

function reviewCount() {
  let n = 0;
  for (const q of attempt.questions) {
    if (ensureAnswer(q.id).review_flag) n++;
  }
  return n;
}

function setQuizFeedback(message, kind = "error") {
  const el = $("quiz-feedback");
  if (!el) return;
  el.textContent = message || "";
  el.dataset.kind = message ? kind : "";
}

function setUnansweredHighlight(on) {
  highlightUnanswered = Boolean(on);
  renderNav();
}

function navButton(q, i) {
  const a = ensureAnswer(q.id);
  const cls = ["nav-pill"];
  if (i === currentIdx) cls.push("active");
  if (a.answer_text) cls.push("answered");
  else if (highlightUnanswered) cls.push("unanswered-alert");
  if (a.review_flag) cls.push("reviewed");
  return `<button class="${cls.join(" ")}" data-idx="${i}" title="第 ${questionLabel(q, i)} 题">${questionLabel(q, i)}</button>`;
}

function renderNav() {
  const nav = $("question-nav");
  const review = [];
  const todo = [];
  const done = [];

  attempt.questions.forEach((q, i) => {
    const a = ensureAnswer(q.id);
    if (a.review_flag) review.push([q, i]);
    else if (a.answer_text) done.push([q, i]);
    else todo.push([q, i]);
  });

  const groups = [
    ["待作答", todo],
    ["已作答", done],
    ["复查", review],
  ];

  nav.innerHTML = groups.map(([name, rows]) => `
    <section class="nav-group">
      <div class="nav-group-title"><span>${name}</span><strong>${rows.length}</strong></div>
      <div class="nav-group-grid">
        ${rows.length ? rows.map(([q, i]) => navButton(q, i)).join("") : `<span class="nav-empty">无</span>`}
      </div>
    </section>
  `).join("");

  nav.querySelectorAll("button[data-idx]").forEach((b) => {
    b.addEventListener("click", () => goTo(Number(b.dataset.idx)));
  });

  const total = attempt.questions.length;
  const ans = answeredCount();
  const rev = reviewCount();
  $("answered-count").textContent = String(ans);
  $("review-count").textContent = String(rev);
  $("progress-label").textContent = `${ans} / ${total}`;
  $("progress-caption").textContent = `已评估 ${ans} / ${total}`;
  $("progress-fill").style.width = total ? `${(ans / total) * 100}%` : "0%";
}

function setImageError(on) {
  $("image-error")?.classList.toggle("hidden", !on);
}

function renderQuestion(idx) {
  currentIdx = idx;
  questionEnterAt = Date.now();
  lastInputAt = Date.now();
  timePaused = Boolean(document.hidden);
  persistLocal();
  const q = currentQuestion();
  const cur = ensureAnswer(q.id);

  $("question-counter").textContent = `第 ${idx + 1} / ${attempt.questions.length} 题`;
  $("question-title").textContent = `题号 #${q.order_index + 1}`;
  $("meta-order").textContent = String(q.order_index + 1);
  $("meta-batch-pos").textContent = `${questionLabel(q, idx)} / ${attempt.questions.length}`;
  setImageError(false);
  $("question-image").src = q.image_url;
  preloadNextWhenCurrentImageReady(idx);
  $("note-input").value = cur.note || "";
  $("review-toggle").classList.toggle("is-on", Boolean(cur.review_flag));
  $("review-toggle").setAttribute("aria-pressed", cur.review_flag ? "true" : "false");
  $("review-toggle").textContent = cur.review_flag ? "已标记复查" : "标记复查";
  renderImageFeedback(cur.image_feedback || "");
  refreshSaveState();

  const optsEl = $("answer-options");
  optsEl.innerHTML = optionsForDisplay.map((opt, i) => `
    <label class="option-pill scale-option ${cur.answer_text === opt ? "selected" : ""}">
      <input type="radio" name="answer" value="${escapeHtml(opt)}" ${cur.answer_text === opt ? "checked" : ""}>
      <span class="option-key">${i + 1}</span>
      <span>${escapeHtml(opt)}</span>
    </label>`).join("");
  optsEl.querySelectorAll("input[name=answer]").forEach((inp) => {
    inp.addEventListener("change", (e) => chooseAnswer(e.target.value));
  });

  $("note-input").oninput = () => {
    cancelAutoAdvance();
    const ans = ensureAnswer(q.id);
    ans.note = $("note-input").value;
    markDirty(ans);
    persistLocal();
    scheduleSave();
  };

  $("prev-btn").disabled = idx === 0;
  $("next-btn").disabled = idx === attempt.questions.length - 1;
  renderNav();
  updateTimeLabel();
  if (timeTicker) clearInterval(timeTicker);
  timeTicker = setInterval(updateTimeLabel, 1000);
}

function preloadNextWhenCurrentImageReady(idx) {
  const token = ++imagePreloadToken;
  const img = $("question-image");
  const preload = () => {
    if (token === imagePreloadToken) preloadNextQuestionImage(attempt.questions, idx);
  };
  if (img.complete && img.naturalWidth) {
    preload();
  } else {
    img.addEventListener("load", preload, { once: true });
  }
}

function cancelAutoAdvance() {
  if (autoAdvanceTimer) {
    clearTimeout(autoAdvanceTimer);
    autoAdvanceTimer = null;
  }
}

function scheduleAutoAdvance() {
  cancelAutoAdvance();
  if (currentIdx >= attempt.questions.length - 1) return;
  if (ensureAnswer(currentQuestion().id).review_flag) return;
  const delay = prefersReducedMotion() ? 0 : AUTO_ADVANCE_MS;
  autoAdvanceTimer = setTimeout(() => {
    autoAdvanceTimer = null;
    if (document.activeElement === $("note-input")) return;
    if (!$("submit-modal").classList.contains("hidden")) return;
    if (!$("lightbox").classList.contains("hidden")) return;
    ignoreOptionClicksUntil = Date.now() + 450;
    goTo(currentIdx + 1);
  }, delay);
}

function chooseAnswer(value) {
  if (Date.now() < ignoreOptionClicksUntil) return;
  const q = currentQuestion();
  const ans = ensureAnswer(q.id);
  const firstAnswer = !ans.answer_text;
  ans.answer_text = value;
  markDirty(ans);
  answersMap.set(q.id, ans);
  persistLocal();

  const optsEl = $("answer-options");
  optsEl.querySelectorAll(".option-pill").forEach((p) => {
    const inp = p.querySelector("input[name=answer]");
    const selected = inp.value === value;
    inp.checked = selected;
    p.classList.toggle("selected", selected);
  });
  scheduleSave();   // 状态由队列统一驱动；这里还没开始发请求
  if (highlightUnanswered && answeredCount() === attempt.questions.length) {
    setUnansweredHighlight(false);
    setQuizFeedback("");
  }
  renderNav();
  if (firstAnswer) scheduleAutoAdvance();
}

function chooseAnswerByIndex(idx) {
  if (idx < 0 || idx >= optionsForDisplay.length) return;
  chooseAnswer(optionsForDisplay[idx]);
}

function toggleReview() {
  cancelAutoAdvance();
  const q = currentQuestion();
  const ans = ensureAnswer(q.id);
  ans.review_flag = !ans.review_flag;
  markDirty(ans);
  persistLocal();
  $("review-toggle").classList.toggle("is-on", ans.review_flag);
  $("review-toggle").setAttribute("aria-pressed", ans.review_flag ? "true" : "false");
  $("review-toggle").textContent = ans.review_flag ? "已标记复查" : "标记复查";
  scheduleSave();   // 状态由队列统一驱动；这里还没开始发请求
  renderNav();
}

function renderImageFeedback(value) {
  ["unclear", "incorrect"].forEach((key) => {
    const btn = $(`feedback-${key}`);
    if (!btn) return;
    const active = value === IMAGE_FEEDBACK[key];
    btn.classList.toggle("is-on", active);
    btn.setAttribute("aria-pressed", active ? "true" : "false");
  });
}

function toggleImageFeedback(value) {
  const q = currentQuestion();
  const ans = ensureAnswer(q.id);
  ans.image_feedback = ans.image_feedback === value ? "" : value;
  markDirty(ans);
  persistLocal();
  renderImageFeedback(ans.image_feedback);
  scheduleSave();   // 状态由队列统一驱动；这里还没开始发请求
}

function collectDirtyBatch() {
  const items = [];
  const revs = new Map();
  if (!attempt || !attempt.questions.length) return { items, revs };
  for (const q of attempt.questions) {
    const cur = ensureAnswer(q.id);
    if (!cur.dirty) continue;
    revs.set(q.id, cur.rev || 0);
    items.push({
      question_id: q.id,
      answer_text: cur.answer_text || "",
      note: cur.note || "",
      image_feedback: cur.image_feedback || "",
      review_flag: Boolean(cur.review_flag),
      time_spent_seconds: Math.max(0, Math.min(MAX_QUESTION_SECONDS, cur.time_spent_seconds || 0)),
    });
  }
  return { items, revs };
}

function applySavedSnapshots(snapshots, batch) {
  for (const saved of snapshots || []) {
    const cur = ensureAnswer(saved.question_id);
    // 本地在请求在途期间又改过这题 → 保留本地值，继续排队重发。
    if (batch && (cur.rev || 0) !== batch.revs.get(saved.question_id)) continue;
    cur.answer_text = saved.answer_text || "";
    cur.note = saved.note || "";
    cur.image_feedback = saved.image_feedback || "";
    cur.review_flag = Boolean(saved.review_flag);
    cur.time_spent_seconds = Math.max(cur.time_spent_seconds || 0, saved.time_spent_seconds || 0);
    cur.dirty = false;
  }
}

/**
 * 同步状态只有一个展示位，队列状态和「当前题是否已答」都想写它。
 * 规则：只要还有没同步的东西（离线 / 重试 / 待同步），全局状态优先 ——
 * 否则断网时切到一道已答的题会显示「已保存」，把没同步的事实盖掉。
 */
function refreshSaveState() {
  if (!attempt || !attempt.questions.length) return;
  const pending = dirtyAnswerCount();
  if (isOffline) {
    setSaveState("离线待同步", "error");
    return;
  }
  if (queueState === "retrying") {
    setSaveState(`同步失败，${Math.round(queueRetryMs / 1000)} 秒后重试`, "error");
    return;
  }
  if (queueState === "saving") {
    setSaveState("保存中...", "muted");
    return;
  }
  if (pending > 0) {
    setSaveState(`待同步 ${pending} 题`, "muted");
    return;
  }
  const cur = ensureAnswer(currentQuestion().id);
  const saved = answerHasSavedContent(cur);
  setSaveState(saved ? "已保存" : "未保存", saved ? "success" : "muted");
}

function renderSaveQueueState(state, detail) {
  queueState = state;
  if (state === "retrying") queueRetryMs = detail || 0;
  if (state === "saved") {
    lastSavedAt = new Date();
    updateTimeLabel();
    persistLocal();
    renderNav();
  }
  refreshSaveState();
  updateSaveDetails();
}

function handleSaveError(error) {
  // 不重试的错误：把队列状态落回 idle，免得之后的 refreshSaveState
  // 一直显示「保存中...」——那时候其实没有任何请求在跑。
  if (error?.status === 401) {
    // 交给重新登录流程；登录成功后会主动 flush，这里不要再退避重试。
    queueState = "idle";
    openSessionModal();
    setSaveState("登录已过期", "error");
    return false;
  }
  if (error?.status === 409) {
    queueState = "idle";
    setQuizFeedback("该批次已提交，无法再修改。", "error");
    setSaveState("已提交", "muted");
    return false;
  }
  return true;
}

function createQuizSaveQueue() {
  return createSaveQueue({
    debounceMs: SAVE_DEBOUNCE_MS,
    collect: () => {
      persistLocal();
      return collectDirtyBatch();
    },
    send: (items) => apiPut(`/api/attempts/${attempt.id}/answers`, { answers: items }),
    commit: (response, batch) => applySavedSnapshots(response?.answers, batch),
    isOffline: () => isOffline,
    onState: renderSaveQueueState,
    onError: handleSaveError,
  });
}

// 翻页不再等待网络。渲染立刻发生，保存进队列后台跑 —— 这是「卡」的主因修复点。
function goTo(idx) {
  if (idx < 0 || idx >= attempt.questions.length || idx === currentIdx) return false;
  cancelAutoAdvance();
  accrueCurrentTime();
  persistLocal();
  if (isOffline) {
    setSaveState("离线待同步", "error");
  } else {
    saveQueue?.flushNow().catch(() => {});
  }
  setQuizFeedback("");
  renderQuestion(idx);
  return true;
}

function scheduleSave() {
  persistLocal();
  updateSaveDetails();
  saveQueue?.schedule();
}

/**
 * 阻塞式排空；只在提交前和会话恢复后用。
 *
 * flushNow 在有请求在途时会复用那一个 promise，而它可能不包含最新的改动，
 * 所以这里要循环到真的没有脏数据为止 —— 提交前必须确定全部落库。
 */
async function flushAllDirty() {
  if (!attempt || !attempt.questions.length) return true;
  accrueCurrentTime();
  if (!saveQueue) return true;
  for (let round = 0; round < 3; round += 1) {
    let ok;
    try {
      ok = await saveQueue.flushNow();
    } catch {
      return false;
    }
    if (!ok) return false;
    if (dirtyAnswerCount() === 0) return true;
  }
  return dirtyAnswerCount() === 0;
}

async function flushSave({ includeTime = false } = {}) {
  if (includeTime) accrueCurrentTime();
  return flushAllDirty();
}

function persistOnLeave() {
  if (!attempt) return;
  accrueCurrentTime();
  persistLocal();
  const { items } = collectDirtyBatch();
  if (!items.length || isOffline) return;
  apiKeepalive("PUT", `/api/attempts/${attempt.id}/answers`, { answers: items });
}

function pauseTimer() {
  accrueCurrentTime();
  timePaused = true;
}

function resumeTimer() {
  timePaused = false;
  questionEnterAt = Date.now();
  lastInputAt = Date.now();
  updateTimeLabel();
}

function markUserActivity() {
  lastInputAt = Date.now();
  if (timePaused && !document.hidden) resumeTimer();
}

function isEditableTarget(target) {
  const tag = target?.tagName?.toLowerCase();
  return tag === "input" || tag === "textarea" || tag === "select" || target?.isContentEditable;
}

function openSessionModal() {
  if (sessionModalOpen) return;
  sessionModalOpen = true;
  persistLocal();
  if (currentUser?.username && $("session-username") && !$("session-username").value) {
    $("session-username").value = currentUser.username;
  }
  $("session-modal")?.classList.remove("hidden");
  $("session-feedback").textContent = "";
  $("session-password")?.focus();
}

function closeSessionModal() {
  sessionModalOpen = false;
  $("session-modal")?.classList.add("hidden");
}

async function resolveSession(event) {
  event?.preventDefault();
  if (resolvingSession) return;
  resolvingSession = true;
  const username = $("session-username").value.trim();
  const password = $("session-password").value;
  const feedback = $("session-feedback");
  feedback.textContent = "";
  $("session-submit-btn").disabled = true;
  try {
    await apiPost("/api/auth/login", { username, password });
    closeSessionModal();
    setSaveState("恢复登录，正在同步...", "muted");
    const saved = await flushAllDirty();
    if (!saved) setQuizFeedback("登录已恢复，但答案尚未同步成功，请点击“立即保存”。", "error");
    else setQuizFeedback("");
  } catch (e) {
    feedback.textContent = e.message || "登录失败";
    feedback.dataset.kind = "error";
    sessionModalOpen = true;
    $("session-modal")?.classList.remove("hidden");
  } finally {
    resolvingSession = false;
    $("session-submit-btn").disabled = false;
  }
}

function retryCurrentImage() {
  const q = currentQuestion();
  if (!q) return;
  const img = $("question-image");
  const glue = q.image_url.includes("?") ? "&" : "?";
  setImageError(false);
  img.src = `${q.image_url}${glue}retry=${Date.now()}`;
}

function bindControls() {
  $("prev-btn").addEventListener("click", () => { goTo(currentIdx - 1); });
  $("next-btn").addEventListener("click", () => { goTo(currentIdx + 1); });
  $("save-btn").addEventListener("click", async () => {
    const saved = await flushSave({ includeTime: true });
    if (!saved) setQuizFeedback("保存失败，请检查网络后重试。");
    else setQuizFeedback("");
  });
  $("review-toggle").addEventListener("click", toggleReview);
  $("feedback-unclear")?.addEventListener("click", () => toggleImageFeedback(IMAGE_FEEDBACK.unclear));
  $("feedback-incorrect")?.addEventListener("click", () => toggleImageFeedback(IMAGE_FEEDBACK.incorrect));
  $("submit-btn").addEventListener("click", openSubmitReview);
  $("submit-cancel-btn").addEventListener("click", closeSubmitReview);
  $("submit-confirm-btn").addEventListener("click", doSubmit);
  $("submit-modal").addEventListener("click", (e) => {
    if (e.target.id === "submit-modal") closeSubmitReview();
  });
  $("intro-continue-btn")?.addEventListener("click", closeIntro);
  $("session-form")?.addEventListener("submit", resolveSession);
  $("image-retry-btn")?.addEventListener("click", (e) => {
    e.preventDefault();
    e.stopPropagation();
    retryCurrentImage();
  });
  $("image-mark-unclear-btn")?.addEventListener("click", (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (ensureAnswer(currentQuestion().id).image_feedback !== IMAGE_FEEDBACK.unclear) {
      toggleImageFeedback(IMAGE_FEEDBACK.unclear);
    }
  });
  $("question-image").addEventListener("error", () => setImageError(true));
  $("question-image").addEventListener("load", () => setImageError(false));
  $("note-input").addEventListener("focus", cancelAutoAdvance);

  window.addEventListener("pagehide", persistOnLeave);
  window.addEventListener("beforeunload", persistOnLeave);
  window.addEventListener("offline", () => {
    persistLocal();
    setNetworkState(true);
  });
  window.addEventListener("online", async () => {
    setNetworkState(false);
    if (!attempt || dirtyAnswerCount() === 0) return;
    setSaveState("恢复联网，正在重试...", "muted");
    const saved = await flushAllDirty();
    if (!saved) {
      setQuizFeedback("自动重试失败，请点击“立即保存”再次尝试。", "error");
    } else {
      setQuizFeedback("");
    }
  });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      pauseTimer();
      persistOnLeave();
    } else {
      resumeTimer();
    }
  });
  window.addEventListener("session:expired", () => {
    if (attempt) openSessionModal();
  });
  ["pointerdown", "keydown", "mousemove"].forEach((type) => {
    document.addEventListener(type, markUserActivity, { passive: true });
  });
  if (heartbeatTimer) clearInterval(heartbeatTimer);
  heartbeatTimer = setInterval(() => {
    if (!attempt) return;
    if (Date.now() - lastInputAt > IDLE_PAUSE_MS && !timePaused) pauseTimer();
    if (timePaused || document.hidden) return;
    accrueCurrentTime();
    persistLocal();
    if (dirtyAnswerCount() > 0 && !isOffline) {
      saveQueue?.flushNow().catch(() => {});
    }
  }, HEARTBEAT_MS);

  document.addEventListener("keydown", (e) => {
    if (isEditableTarget(e.target) || e.altKey || e.ctrlKey || e.metaKey) return;
    if (!$("lightbox").classList.contains("hidden")) {
      if (e.key === "Escape") closeLightbox();
      return;
    }
    if (!$("submit-modal").classList.contains("hidden")) {
      if (e.key === "Escape") closeSubmitReview();
      return;
    }
    if (!$("intro-modal")?.classList.contains("hidden")) {
      if (e.key === "Escape" || e.key === "Enter") closeIntro();
      return;
    }
    if (!$("session-modal")?.classList.contains("hidden")) return;
    if (/^[1-5]$/.test(e.key)) {
      e.preventDefault();
      chooseAnswerByIndex(Number(e.key) - 1);
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      goTo(currentIdx - 1);
    } else if (e.key === "ArrowRight") {
      e.preventDefault();
      goTo(currentIdx + 1);
    }
  });
}

function submitStats() {
  const total = attempt.questions.length;
  const unanswered = [];
  const review = [];
  let answered = 0;
  let totalSeconds = 0;

  attempt.questions.forEach((q, i) => {
    const a = ensureAnswer(q.id);
    if (a.answer_text) answered++;
    else unanswered.push([q, i]);
    if (a.review_flag) review.push([q, i]);
    totalSeconds += Math.max(0, a.time_spent_seconds || 0);
  });

  return { total, answered, unanswered, review, totalSeconds };
}

function reportSubmitEvent(stage, outcome, stats, detail) {
  const unansweredCount = Array.isArray(stats?.unanswered)
    ? stats.unanswered.length
    : (stats?.unanswered ?? null);
  const payload = {
    stage,
    outcome,
    answered: stats?.answered ?? null,
    unanswered: unansweredCount,
    total: stats?.total ?? null,
  };
  if (detail) payload.detail = String(detail).slice(0, 255);
  return apiPost(`/api/attempts/${attempt.id}/submit-events`, payload).catch(() => null);
}

function openSubmitReview() {
  cancelAutoAdvance();
  accrueCurrentTime();
  persistLocal();
  flushSave({ includeTime: true }).then((saved) => {
    if (!saved) {
      setQuizFeedback("当前题保存失败，请检查网络后重试。");
      reportSubmitEvent("review", "save_failed", submitStats(), "flushSave failed");
      return;
    }
    const stats = submitStats();
    if (stats.unanswered.length > 0) {
      reportSubmitEvent("review", "blocked_unanswered", stats);
      setUnansweredHighlight(true);
      setQuizFeedback(
        `还有 ${stats.unanswered.length} 题未作答，请完成全部 ${stats.total} 题后再提交。`,
        "error",
      );
      const firstIdx = stats.unanswered[0][1];
      if (firstIdx !== currentIdx) goTo(firstIdx);
      return;
    }
    reportSubmitEvent("review", "modal_opened", stats);
    setUnansweredHighlight(false);
    setQuizFeedback("");
    renderSubmitModal(stats);
  }).catch((e) => {
    setQuizFeedback("保存失败：" + (e.message || "请检查网络"), "error");
    reportSubmitEvent("review", "save_failed", submitStats(), e.message || "save error");
  });
}

function renderSubmitModal(stats) {
  $("submit-review-grid").innerHTML = `
    <div class="summary-card"><span>已评估</span><strong>${stats.answered}</strong></div>
    <div class="summary-card"><span>未答</span><strong>${stats.unanswered.length}</strong></div>
    <div class="summary-card"><span>复查</span><strong>${stats.review.length}</strong></div>
    <div class="summary-card"><span>累计用时</span><strong>${formatSeconds(stats.totalSeconds)}</strong></div>
  `;

  const makeList = (title, rows, empty) => `
    <div class="submit-review-section">
      <h3>${title}</h3>
      ${rows.length ? `<div class="submit-review-pills">${rows.map(([q, i]) => `<button type="button" class="nav-pill ${ensureAnswer(q.id).review_flag ? "reviewed" : ""}" data-jump="${i}">${questionLabel(q, i)}</button>`).join("")}</div>` : `<p class="brand-copy">${empty}</p>`}
    </div>
  `;
  $("submit-review-list").innerHTML = makeList("已标记复查", stats.review, "无复查标记。");

  $("submit-review-list").querySelectorAll("button[data-jump]").forEach((btn) => {
    btn.addEventListener("click", () => {
      closeSubmitReview();
      goTo(Number(btn.dataset.jump));
    });
  });
  $("submit-confirm-btn").disabled = false;
  $("submit-modal").classList.remove("hidden");
}

function closeSubmitReview() {
  $("submit-modal").classList.add("hidden");
}

async function doSubmit() {
  if (isSubmitting) return;
  isSubmitting = true;
  $("submit-confirm-btn").disabled = true;
  $("submit-btn").disabled = true;

  const preStats = submitStats();
  reportSubmitEvent("confirm", "confirm_clicked", preStats);

  const saved = await flushAllDirty();
  if (!saved) {
    reportSubmitEvent("confirm", "save_failed", preStats, "flushAllDirty failed");
    setQuizFeedback("保存失败，请检查网络后重试再提交。");
    $("submit-confirm-btn").disabled = false;
    $("submit-btn").disabled = false;
    isSubmitting = false;
    return;
  }

  const stats = submitStats();
  if (stats.unanswered.length > 0) {
    reportSubmitEvent("confirm", "blocked_unanswered", stats);
    closeSubmitReview();
    setUnansweredHighlight(true);
    setQuizFeedback(
      `还有 ${stats.unanswered.length} 题未作答，请完成全部 ${stats.total} 题后再提交。`,
      "error",
    );
    const firstIdx = stats.unanswered[0][1];
    if (firstIdx !== currentIdx) await goTo(firstIdx);
    $("submit-confirm-btn").disabled = false;
    $("submit-btn").disabled = false;
    isSubmitting = false;
    return;
  }

  try {
    await apiPost(`/api/attempts/${attempt.id}/submit`);
    saveQueue?.stop();
    clearAttemptStore(attempt.id);
    window.location.href = `/result/${attempt.id}`;
  } catch (e) {
    reportSubmitEvent("confirm", "api_error", stats, e.message || "submit failed");
    setQuizFeedback("提交失败：" + e.message, "error");
    $("submit-confirm-btn").disabled = false;
    $("submit-btn").disabled = false;
    isSubmitting = false;
  }
}

let lightboxScale = 1;
let lightboxFitScale = 1;
let lightboxOffset = { x: 0, y: 0 };
let lightboxDragging = false;
let lightboxDragStart = { x: 0, y: 0 };

function applyLightboxTransform() {
  const img = $("lightbox-image");
  img.style.transform = `translate(${lightboxOffset.x}px, ${lightboxOffset.y}px) scale(${lightboxScale})`;
  $("lightbox-stage").classList.toggle("is-draggable", lightboxScale > lightboxFitScale + 0.02);
}

function fitLightbox() {
  const img = $("lightbox-image");
  if (!img.naturalWidth || !img.naturalHeight) return;
  const maxW = window.innerWidth * 0.92;
  const maxH = window.innerHeight * 0.82;
  lightboxFitScale = Math.min(maxW / img.naturalWidth, maxH / img.naturalHeight, 1);
  lightboxScale = lightboxFitScale;
  lightboxOffset = { x: 0, y: 0 };
  img.style.width = `${img.naturalWidth}px`;
  img.style.height = `${img.naturalHeight}px`;
  applyLightboxTransform();
}

function setActualSize() {
  lightboxScale = 1;
  lightboxOffset = { x: 0, y: 0 };
  applyLightboxTransform();
}

function zoomLightbox(delta) {
  const next = Math.min(6, Math.max(0.1, lightboxScale + delta));
  lightboxScale = next;
  applyLightboxTransform();
}

function openLightbox(url) {
  const img = $("lightbox-image");
  img.src = url;
  $("lightbox").classList.remove("hidden");
  $("lightbox").setAttribute("aria-hidden", "false");
  if (img.complete) fitLightbox();
}

function closeLightbox() {
  $("lightbox").classList.add("hidden");
  $("lightbox").setAttribute("aria-hidden", "true");
}

function bindLightbox() {
  $("image-tile").addEventListener("click", () => {
    if (!$("image-error")?.classList.contains("hidden")) return;
    openLightbox($("question-image").src);
  });
  $("lightbox-image").addEventListener("load", fitLightbox);
  $("lightbox-close").addEventListener("click", closeLightbox);
  $("fit-btn").addEventListener("click", fitLightbox);
  $("actual-btn").addEventListener("click", setActualSize);
  $("zoom-in-btn").addEventListener("click", () => zoomLightbox(0.2));
  $("zoom-out-btn").addEventListener("click", () => zoomLightbox(-0.2));
  $("lightbox").addEventListener("click", (e) => {
    if (e.target.id === "lightbox") closeLightbox();
  });
  $("lightbox-stage").addEventListener("wheel", (e) => {
    e.preventDefault();
    zoomLightbox(e.deltaY > 0 ? -0.16 : 0.16);
  }, { passive: false });
  $("lightbox-stage").addEventListener("pointerdown", (e) => {
    lightboxDragging = true;
    lightboxDragStart = { x: e.clientX - lightboxOffset.x, y: e.clientY - lightboxDragStart.y };
    $("lightbox-stage").setPointerCapture(e.pointerId);
  });
  $("lightbox-stage").addEventListener("pointermove", (e) => {
    if (!lightboxDragging) return;
    lightboxOffset = { x: e.clientX - lightboxDragStart.x, y: e.clientY - lightboxDragStart.y };
    applyLightboxTransform();
  });
  $("lightbox-stage").addEventListener("pointerup", (e) => {
    lightboxDragging = false;
    $("lightbox-stage").releasePointerCapture(e.pointerId);
  });
  window.addEventListener("resize", () => {
    if (!$("lightbox").classList.contains("hidden")) fitLightbox();
  });
}

load();

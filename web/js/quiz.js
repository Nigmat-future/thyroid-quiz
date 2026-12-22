// 答题主逻辑：load attempt -> 渲染图像 -> 自动保存 -> 提交。
import { apiGet, apiPost, apiPut, apiKeepalive } from "./api.js";
import {
  clearAttemptStore,
  downloadAttemptBackup,
  hasSeenQuizIntro,
  loadAiSuggestionCache,
  loadAttemptStore,
  markQuizIntroSeen,
  saveAiSuggestionCache,
  saveAttemptStore,
} from "./attempt_store.js";
import {
  invalidatePreloadedImage,
  preloadUpcomingQuestionImages,
} from "./image_preload.js?v=20261204a";
import { createLightbox } from "./lightbox.js?v=20261222b";
import { createAiPanel, MODE_LABELS } from "./ai_panel.js?v=20261222a";
import { createSaveQueue } from "./save_queue.js";
import { requireLoggedInWithProfile } from "./profile.js";

const $ = (id) => document.getElementById(id);
const guideDialog = $("guide-dialog");
const attemptId = Number(location.pathname.split("/").filter(Boolean).pop() || 0);

let attempt = null;
let currentUser = null;
let optionsForDisplay = [];
let answersMap = new Map();
let currentIdx = 0;
let saveQueue = null;
let autoAdvanceTimer = null;
let heartbeatTimer = null;
let questionEnterAt = Date.now();
let lastInputAt = Date.now();
let timeTicker = null;
let isSubmitting = false;
let imageLoadToken = 0;
let imageCurrentBaseUrl = "";
let imageRetryCount = 0;
let imageRetryTimer = null;
let imageTimeoutTimer = null;
let imageHasError = false;
let lightbox = null;
let highlightUnanswered = false;
let lastSavedAt = null;
let isOffline = typeof navigator !== "undefined" && navigator.onLine === false;
let timePaused = false;
let awayStartMs = null;
let sessionModalOpen = false;
let resolvingSession = false;
let ignoreOptionClicksUntil = 0;
let queueState = "idle";
let queueRetryMs = 0;
let aiPanel = null;
let flowAction = null;
let navFilter = "all"; // all | todo | awaiting | review
// 教学站：每题首答“提交”后锁定（服务端下发 lock_first_answer）；研究站保持原行为
let LOCK_MODE = false;
let locking = false;

const SAVE_DEBOUNCE_MS = 600;
const AUTO_ADVANCE_MS = 420;
const HEARTBEAT_MS = 15000;
const IDLE_PAUSE_MS = 120000;
const MAX_QUESTION_SECONDS = 1800;
const MAX_INCREMENT_SECONDS = 180;
const KEEPALIVE_BYTE_BUDGET = 49152; // 48 KiB，低于浏览器 fetch keepalive 64 KiB 上限
const IMAGE_RETRY_DELAYS_MS = [600, 1400, 2600, 4200];
const IMAGE_LOAD_TIMEOUT_MS = 12000;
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
      pre_ai_time_seconds: 0,
      post_ai_time_seconds: 0,
      zoom_count: 0,
      pre_ai_zoom_count: 0,
      post_ai_zoom_count: 0,
      blur_count: 0,
      away_seconds: 0,
      ai_disagree_reason: "",
      pre_ai_answer_text: null,
      ai_revealed: false,
      ai_final_confirmed: false,
      first_locked: false,
      final_confirm_count: 0,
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
      if (cur.ai_revealed) {
        cur.post_ai_time_seconds = Math.min(
          MAX_QUESTION_SECONDS,
          Math.max(0, cur.post_ai_time_seconds || 0) + elapsed,
        );
      } else {
        cur.pre_ai_time_seconds = Math.min(
          MAX_QUESTION_SECONDS,
          Math.max(0, cur.pre_ai_time_seconds || 0) + elapsed,
        );
      }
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
  if (!date) return "已启用本机防丢";
  return `云端同步于 ${date.toLocaleTimeString("zh-CN", { hour12: false })}`;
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
      pre_ai_time_seconds: Math.max(0, cur.pre_ai_time_seconds || 0),
      post_ai_time_seconds: Math.max(0, cur.post_ai_time_seconds || 0),
      zoom_count: Math.max(0, cur.zoom_count || 0),
      pre_ai_zoom_count: Math.max(0, cur.pre_ai_zoom_count || 0),
      post_ai_zoom_count: Math.max(0, cur.post_ai_zoom_count || 0),
      blur_count: Math.max(0, cur.blur_count || 0),
      away_seconds: Math.max(0, cur.away_seconds || 0),
      ai_disagree_reason: cur.ai_disagree_reason || "",
      dirty: Boolean(cur.dirty),
    };
  }
  const pendingFinal = aiPanel ? aiPanel.exportPendingFinals() : {};
  return saveAttemptStore(attempt.id, { currentIdx, answers, pendingFinal });
}

function mergeLocalBackup(store) {
  if (!store?.answers) return store;
  for (const q of attempt.questions) {
    const local = store.answers[String(q.id)];
    if (!local || !local.dirty) continue;
    const cur = ensureAnswer(q.id);
    // 如果服务端已锁定首答，不再覆盖 answer_text，但保留本地备注/复查标记
    if (!cur.ai_revealed && !cur.first_locked) {
      cur.answer_text = local.answer_text || cur.answer_text || "";
    }
    cur.note = local.note ?? cur.note ?? "";
    cur.image_feedback = local.image_feedback ?? cur.image_feedback ?? "";
    cur.review_flag = Boolean(local.review_flag);
    cur.time_spent_seconds = Math.max(cur.time_spent_seconds || 0, local.time_spent_seconds || 0);
    cur.pre_ai_time_seconds = Math.max(cur.pre_ai_time_seconds || 0, local.pre_ai_time_seconds || 0);
    cur.post_ai_time_seconds = Math.max(cur.post_ai_time_seconds || 0, local.post_ai_time_seconds || 0);
    cur.zoom_count = Math.max(cur.zoom_count || 0, local.zoom_count || 0);
    cur.pre_ai_zoom_count = Math.max(cur.pre_ai_zoom_count || 0, local.pre_ai_zoom_count || 0);
    cur.post_ai_zoom_count = Math.max(cur.post_ai_zoom_count || 0, local.post_ai_zoom_count || 0);
    cur.blur_count = Math.max(cur.blur_count || 0, local.blur_count || 0);
    cur.away_seconds = Math.max(cur.away_seconds || 0, local.away_seconds || 0);
    cur.ai_disagree_reason = local.ai_disagree_reason || cur.ai_disagree_reason || "";
    markDirty(cur);
  }
  return store;
}

function maxReachableIndex() {
  if (!attempt?.questions?.length) return 0;
  if (!LOCK_MODE) return attempt.questions.length - 1;
  const firstIncomplete = attempt.questions.findIndex((q) => !isQuestionComplete(q));
  return firstIncomplete >= 0 ? firstIncomplete : attempt.questions.length - 1;
}

function resumeIndex(store) {
  const maxIdx = maxReachableIndex();
  const stored = Number(store?.currentIdx);
  if (Number.isInteger(stored) && stored >= 0 && stored < attempt.questions.length) {
    return LOCK_MODE ? Math.min(stored, maxIdx) : stored;
  }
  const firstIncomplete = attempt.questions.findIndex((q) => !isQuestionComplete(q));
  return firstIncomplete >= 0 ? firstIncomplete : 0;
}

function setNetworkState(offline) {
  isOffline = offline;
  const state = $("network-state");
  if (!state) return;
  state.classList.toggle("hidden", !offline);
  state.textContent = offline
    ? "当前处于离线状态：你的每题答案与备注均已安全保存在本机，恢复网络后将自动同步。"
    : "";
  if (offline) setSaveState("离线（本机已存）", "error");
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

  LOCK_MODE = Boolean(attempt.lock_first_answer);
  document.body.classList.toggle("lock-flow", LOCK_MODE);

  if (LOCK_MODE && currentUser?.role === "doctor" && !currentUser?.baseline_completed) {
    window.location.href = "/teach/baseline";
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
      pre_ai_time_seconds: Math.max(0, a.pre_ai_time_seconds || 0),
      post_ai_time_seconds: Math.max(0, a.post_ai_time_seconds || 0),
      zoom_count: Math.max(0, a.zoom_count || 0),
      pre_ai_zoom_count: Math.max(0, a.pre_ai_zoom_count || 0),
      post_ai_zoom_count: Math.max(0, a.post_ai_zoom_count || 0),
      blur_count: Math.max(0, a.blur_count || 0),
      away_seconds: Math.max(0, a.away_seconds || 0),
      ai_disagree_reason: a.ai_disagree_reason || "",
      pre_ai_answer_text: a.pre_ai_answer_text ?? null,
      ai_revealed: Boolean(a.ai_revealed),
      ai_final_confirmed: Boolean(a.ai_final_confirmed),
      first_locked: Boolean(a.first_locked),
      final_confirm_count: Number(a.final_confirm_count || (a.ai_final_confirmed ? 1 : 0)),
      dirty: false,
      rev: 0,
    });
  }

  const storedBackup = loadAttemptStore(attempt.id);
  saveQueue = createQuizSaveQueue();
  initAiPanel(storedBackup);
  const store = mergeLocalBackup(storedBackup);
  $("task-name").textContent = attempt.task_name;
  if (LOCK_MODE) {
    const phaseName = attempt.phase === "test" ? "测试二" : "测试一";
    $("task-eyebrow").textContent = `${phaseName} · 共 ${attempt.questions.length} 题 · 顺序作答`;
    $("batch-label").textContent = phaseName;
  } else {
    $("task-eyebrow").textContent = `批次 ${(attempt.batch_index || 0) + 1} / ${attempt.batch_total || 1} · ${attempt.task_code}`;
    $("batch-label").textContent = `${(attempt.batch_index || 0) + 1} / ${attempt.batch_total || 1}`;
  }
  $("total-count").textContent = String(attempt.questions.length);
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

function initAiPanel(storedBackup) {
  const root = $("ai-panel-body");
  if (!root) return;
  const mode = attempt.mode || "independent";
  if ($("mode-chip")) {
    let chip = MODE_LABELS[mode] || mode;
    if (attempt.phase === "test") chip = "测试二 · 独立判读";
    else if (attempt.phase === "training") {
      chip = mode === "independent" ? "测试一 · 独立判读" : "测试一";
    }
    $("mode-chip").textContent = chip;
  }
  $("quiz-shell")?.classList.toggle("no-ai", mode === "independent");
  $("quiz-shell")?.classList.add(`mode-${mode}`);
  aiPanel = createAiPanel({
    root,
    inlineRoot: $("ai-inline"),
    stepperInlineRoot: $("inline-stepper"),
    onFlowChange: syncFlow,
    getNextStep: wrapUpStep,
    attempt,
    getAnswer: ensureAnswer,
    flush: flushAllDirty,
    accrueTime: accrueCurrentTime,
    setAnswer: (value) => chooseAnswer(value, { force: true }),
    initialCache: loadAiSuggestionCache(attempt.id),
    onCacheSuggestion: (qid, suggestion) => saveAiSuggestionCache(attempt.id, qid, suggestion),
    initialPendingFinal: storedBackup?.pendingFinal || {},
    onPendingFinalChange: () => persistLocal(),
    onLockChange: () => {
      if (LOCK_MODE) renderOptions(currentQuestion());
      else syncAnswerLock();
      renderNav();
      syncFlow();
    },
    onServerAnswer: applyFinalAnswer,
    inlineDecision: LOCK_MODE,
  });
}

function isAiQuestion(q) {
  return Boolean(q?.ai_available) && aiPanel?.mode === "ai_review";
}

function isFirstLocked(q) {
  const a = ensureAnswer(q.id);
  if (LOCK_MODE) return Boolean(a.first_locked || a.ai_revealed);
  return Boolean(aiPanel?.isAnswerLocked(q.id));
}

// 教学站：看过 AI、尚未确认终答——此时主选项区用来选终答
function awaitingFinalPick(q) {
  const a = ensureAnswer(q.id);
  return LOCK_MODE && isAiQuestion(q) && a.ai_revealed && !a.ai_final_confirmed;
}

// 教学站：含 AI 题在首次确认终答后、交卷前，允许返回重新选择终答并再次点击确认入库
function canReviseFinal(q) {
  const a = ensureAnswer(q.id);
  return LOCK_MODE && isAiQuestion(q) && a.ai_revealed && a.ai_final_confirmed;
}

// 教学站：“确定不是癌”拆成“确定 / 不是癌”两段，窄屏底部五列按钮里分两行显示，宽屏仍是一行
function optionLabelHtml(opt) {
  const m = /^(确定|倾向)(.+)$/.exec(opt);
  return m ? `<span class="ol-a">${escapeHtml(m[1])}</span><span class="ol-b">${escapeHtml(m[2])}</span>` : escapeHtml(opt);
}

function renderOptions(q) {
  const cur = ensureAnswer(q.id);
  const suggestion = LOCK_MODE ? aiPanel?.revealedSuggestionOf(q.id) : null;
  const first = cur.pre_ai_answer_text || (cur.ai_revealed ? cur.answer_text : "");
  let selectedValue;
  if (awaitingFinalPick(q)) selectedValue = aiPanel.pendingFinalOf(q.id);
  else if (canReviseFinal(q)) selectedValue = aiPanel.pendingFinalOf(q.id) || cur.answer_text;
  else if (LOCK_MODE) selectedValue = cur.answer_text;
  else selectedValue = cur.ai_revealed && cur.pre_ai_answer_text ? cur.pre_ai_answer_text : cur.answer_text;
  const optsEl = $("answer-options");
  optsEl.innerHTML = optionsForDisplay.map((opt, i) => {
    const tags = [];
    if (suggestion) {
      if (first && opt === first) tags.push(`<span class="option-tag tag-first">首答</span>`);
      if (opt === suggestion.suggested_label) tags.push(`<span class="option-tag tag-ai">AI</span>`);
    }
    return `
    <label class="option-pill scale-option ${selectedValue === opt ? "selected" : ""}">
      <input type="radio" name="answer" value="${escapeHtml(opt)}" ${selectedValue === opt ? "checked" : ""}>
      <span class="option-key">${i + 1}</span>
      <span class="option-label">${LOCK_MODE ? optionLabelHtml(opt) : escapeHtml(opt)}</span>${tags.length ? `<span class="option-tags">${tags.join("")}</span>` : ""}
    </label>`;
  }).join("");
  optsEl.querySelectorAll("input[name=answer]").forEach((inp) => {
    inp.addEventListener("change", (e) => chooseAnswer(e.target.value));
  });
  syncAnswerLock();
}

function nextIncompleteIndex(from) {
  const n = attempt.questions.length;
  for (let k = 1; k <= n; k += 1) {
    const i = (from + k) % n;
    if (!isQuestionComplete(attempt.questions[i])) return i;
  }
  return -1;
}

// 本题锁定/定稿后：自动进入下一道未完成的题；全部完成则停在本题，主按钮变为“交卷”
function advanceAfterCommit() {
  const idx = nextIncompleteIndex(currentIdx);
  if (idx >= 0 && idx !== currentIdx) {
    ignoreOptionClicksUntil = Date.now() + 350;
    goTo(idx);
  } else {
    renderQuestion(currentIdx);
  }
}

async function lockCurrentAnswer() {
  const q = currentQuestion();
  const ans = ensureAnswer(q.id);
  if (locking || !ans.answer_text || ans.first_locked) return;
  locking = true;
  syncFlow();
  try {
    const snap = await apiPost(
      `/api/teach/attempts/${attempt.id}/questions/${q.id}/lock`,
      { answer_text: ans.answer_text },
    );
    ans.first_locked = Boolean(snap.first_locked);
    ans.answer_text = snap.answer_text || ans.answer_text;
    persistLocal();
    locking = false;
    setQuizFeedback("");
    if (currentQuestion().id === q.id) {
      accrueCurrentTime();
      advanceAfterCommit();
    } else {
      renderNav();
      syncFlow();
    }
  } catch (e) {
    locking = false;
    if (e.status === 401) {
      openSessionModal();
      setQuizFeedback("登录已过期，请重新登录后再锁定本题。", "error");
    } else {
      setQuizFeedback(`锁定失败：${e.message || "请检查网络后重试"}`, "error");
    }
    syncFlow();
  }
}

function syncAnswerLock() {
  const q = currentQuestion();
  if (LOCK_MODE) {
    syncAnswerLockTeaching(q);
    return;
  }
  const locked = Boolean(aiPanel?.isAnswerLocked(q.id));
  const optsEl = $("answer-options");
  optsEl.classList.toggle("locked", locked);
  optsEl.querySelectorAll("input[name=answer]").forEach((inp) => { inp.disabled = locked; });
  $("answer-locked-pill")?.classList.toggle("hidden", !locked);
  const heading = $("answer-heading");
  if (heading && aiPanel?.mode === "ai_review") {
    const ans = ensureAnswer(q.id);
    if (ans.ai_final_confirmed) {
      heading.textContent = "本题已完成复核定稿";
    } else if (locked) {
      heading.textContent = "AI 前首答已锁定（请在 AI 栏完成复核定稿）";
    } else {
      heading.textContent = "第 1 步：请独立观察涂片并选择首答等级";
    }
  }
}

function syncAnswerLockTeaching(q) {
  const ans = ensureAnswer(q.id);
  const optsEl = $("answer-options");
  const picking = awaitingFinalPick(q);
  const revising = canReviseFinal(q);
  const pendingRev = revising ? aiPanel?.pendingFinalOf(q.id) : "";
  const hasPendingRev = Boolean(revising && pendingRev && pendingRev !== ans.answer_text);
  const locked = isFirstLocked(q) && !picking && !revising;
  optsEl.classList.toggle("locked", locked);
  optsEl.classList.toggle("final-pick", picking || revising);
  optsEl.querySelectorAll("input[name=answer]").forEach((inp) => { inp.disabled = locked; });
  let heading;
  let pill = "";
  if (isAiQuestion(q)) {
    if (ans.ai_final_confirmed) {
      if (hasPendingRev) {
        heading = "已改选终答，请点击下方「确认修改终答」记录入库";
        pill = `修改待确认（原终答：${ans.answer_text}）`;
      } else {
        heading = "本题终答已确认（首答不可改；如需修改终答，改选后须再次确认）";
        pill = (ans.final_confirm_count || 1) > 1
          ? `终答已确认 · 第 ${ans.final_confirm_count} 次`
          : "终答已确认（可回改）";
      }
    } else if (picking) {
      heading = "第 3 步：结合 AI 解析，选择你的终答（可维持首答）";
      pill = "首答已锁定";
    } else {
      heading = "第 1 步：独立观察涂片，选择首答（锁定后首答不可修改）";
    }
  } else if (ans.first_locked) {
    heading = "本题已锁定";
    pill = "已锁定，不可修改";
  } else {
    heading = "请选择与图像特征最一致的判读等级";
  }
  if ($("answer-heading")) $("answer-heading").textContent = heading;
  const pillEl = $("answer-locked-pill");
  if (pillEl) {
    pillEl.textContent = pill;
    pillEl.classList.toggle("hidden", !pill);
  }
}

function applyFinalAnswer(snapshot, { isRevision = false } = {}) {
  const ans = ensureAnswer(snapshot.question_id);
  ans.answer_text = snapshot.answer_text || "";
  ans.pre_ai_answer_text = snapshot.pre_ai_answer_text ?? null;
  ans.ai_revealed = true;
  ans.ai_final_confirmed = Boolean(snapshot.ai_final_confirmed);
  ans.first_locked = true;
  ans.final_confirm_count = Number(snapshot.final_confirm_count || (ans.final_confirm_count || 0) + 1);
  persistLocal();
  if (currentQuestion().id === snapshot.question_id) {
    accrueCurrentTime();
    if (LOCK_MODE && !isRevision) {
      advanceAfterCommit();
    } else {
      renderQuestion(currentIdx);
      if (isRevision) {
        setQuizFeedback(
          `已记录第 ${ans.final_confirm_count} 次终答确认：「${ans.answer_text}」`,
          "success",
        );
      }
    }
  } else {
    renderNav();
    syncFlow();
  }
}

function isQuestionComplete(q) {
  const a = ensureAnswer(q.id);
  if (LOCK_MODE) {
    return isAiQuestion(q) ? Boolean(a.ai_final_confirmed) : Boolean(a.first_locked && a.answer_text);
  }
  return Boolean(a.answer_text) && !aiPanel?.isAwaitingFinal(q.id);
}

function completedCount() {
  return attempt.questions.filter(isQuestionComplete).length;
}

function wrapUpStep() {
  const total = attempt.questions.length;
  const incomplete = [];
  attempt.questions.forEach((q, i) => {
    if (!isQuestionComplete(q)) incomplete.push(i);
  });
  if (!incomplete.length) {
    return {
      label: LOCK_MODE ? "交卷 · 结束本批" : "提交本次评估",
      hint: `全部 ${total} 题已完成`,
      action: openSubmitReview,
    };
  }
  if (currentIdx < total - 1) {
    return {
      label: LOCK_MODE ? "下一题 ↵" : "下一题",
      hint: `本题已完成 · 还有 ${incomplete.length} 题未完成`,
      action: () => goTo(currentIdx + 1),
    };
  }
  return {
    label: `去完成剩下的 ${incomplete.length} 题`,
    hint: "已到最后一题，前面还有题目未完成",
    action: () => goTo(incomplete[0]),
  };
}

function syncFlow() {
  const btn = $("flow-btn");
  if (!btn || !attempt || !attempt.questions.length) return;
  const q = currentQuestion();
  let step = aiPanel?.pendingStep(q) || null;
  if (!step && LOCK_MODE && !isAiQuestion(q)) {
    const a = ensureAnswer(q.id);
    if (locking) {
      step = { label: "正在锁定…", hint: "", disabled: true };
    } else if (!a.answer_text) {
      step = { label: "请先选择判读等级", hint: "选好后按 Enter 或点此锁定本题", disabled: true };
    } else if (!a.first_locked) {
      step = {
        label: "锁定本题 · 下一题 ↵",
        hint: `已选「${a.answer_text}」· 锁定后不可修改`,
        action: lockCurrentAnswer,
      };
    }
  }
  if (!step) {
    step = ensureAnswer(q.id).answer_text
      ? wrapUpStep()
      : {
        label: "请先选择判读等级",
        hint: aiPanel?.mode === "ai_assist"
          ? "可以参考 AI 的建议，再选与图像最一致的一档"
          : "点选与图像特征最一致的一档",
        disabled: true,
      };
  }
  flowAction = step.disabled ? null : step.action || null;
  btn.textContent = step.label;
  btn.disabled = Boolean(step.disabled);
  btn.classList.toggle("flow-ai", Boolean(step.ai));
  if ($("flow-hint")) $("flow-hint").textContent = step.hint || "";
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

function navButtonTeaching(q, i) {
  const a = ensureAnswer(q.id);
  const cls = ["nav-pill"];
  const complete = isQuestionComplete(q);
  const lockedAhead = i > maxReachableIndex();
  if (i === currentIdx) cls.push("active");
  const states = [];
  if (complete) {
    cls.push("answered");
    states.push("已完成");
  } else if (lockedAhead) {
    cls.push("nav-locked");
    states.push("完成前面题目后解锁");
  } else if (a.answer_text) {
    cls.push("awaiting-final");
    states.push(isAiQuestion(q) && a.ai_revealed ? "待确认终答" : "已选未锁定");
  } else {
    if (highlightUnanswered) cls.push("unanswered-alert");
    states.push("当前待作答");
  }
  if (a.review_flag) {
    cls.push("reviewed");
    states.push("待复查");
  }
  const current = i === currentIdx ? ` aria-current="true"` : "";
  const disabledAttr = lockedAhead ? " disabled" : "";
  return `<button class="${cls.join(" ")}" data-idx="${i}"${current}${disabledAttr} title="第 ${questionLabel(q, i)} 题 · ${states.join(" · ")}">${questionLabel(q, i)}</button>`;
}

function navButton(q, i) {
  if (LOCK_MODE) return navButtonTeaching(q, i);
  const a = ensureAnswer(q.id);
  const cls = ["nav-pill"];
  if (i === currentIdx) cls.push("active");
  if (a.answer_text) cls.push("answered");
  else if (highlightUnanswered) cls.push("unanswered-alert");
  if (a.review_flag) cls.push("reviewed");
  const states = [];
  if (aiPanel?.isAwaitingFinal(q.id)) {
    cls.push("awaiting-final");
    states.push("待确认最终判读");
  } else {
    states.push(a.answer_text ? "已作答" : "未作答");
  }
  if (a.review_flag) states.push("待复查");
  const current = i === currentIdx ? ` aria-current="true"` : "";
  return `<button class="${cls.join(" ")}" data-idx="${i}"${current} title="第 ${questionLabel(q, i)} 题 · ${states.join(" · ")}">${questionLabel(q, i)}</button>`;
}

function matchesNavFilter(q) {
  if (navFilter === "todo") return !isQuestionComplete(q);
  if (navFilter === "awaiting") {
    return LOCK_MODE
      ? Boolean(ensureAnswer(q.id).answer_text) && !isQuestionComplete(q)
      : Boolean(aiPanel?.isAwaitingFinal(q.id));
  }
  if (navFilter === "review") return Boolean(ensureAnswer(q.id).review_flag);
  return true;
}

function renderNavCounts() {
  const total = attempt.questions.length;
  const ans = completedCount();
  if ($("nav-toggle-count")) $("nav-toggle-count").textContent = `${ans} / ${total}`;
  $("answered-count").textContent = String(ans);
  $("review-count").textContent = String(reviewCount());
  $("progress-label").textContent = `${ans} / ${total}`;
  $("progress-caption").textContent = `已评估 ${ans} / ${total}`;
  $("progress-fill").style.width = total ? `${(ans / total) * 100}%` : "0%";
  if ($("rail-count")) $("rail-count").textContent = `${ans}/${total}`;
  if ($("rail-fill")) $("rail-fill").style.height = total ? `${(ans / total) * 100}%` : "0%";
  syncSubmitButton(total - ans);
}

// 教学站：没做完不能交卷，按钮直接写明还剩几题，避免和单题“锁定”按钮混淆
function syncSubmitButton(remaining) {
  if (!LOCK_MODE || isSubmitting) return;
  const label = remaining > 0 ? `交卷（还剩 ${remaining} 题）` : "交卷 · 结束本批";
  [$("submit-btn"), ...document.querySelectorAll('[data-proxy="submit-btn"]')].forEach((btn) => {
    if (!btn) return;
    btn.textContent = label;
    btn.disabled = remaining > 0;
    btn.title = remaining > 0 ? "本批全部题目锁定后才能交卷" : "交卷后本批归档，不能再修改";
  });
}

function renderNav() {
  const nav = $("question-nav");
  if (nav.dataset.layout === "grid") {
    const filtered = attempt.questions
      .map((q, i) => [q, i])
      .filter(([q]) => matchesNavFilter(q));
    nav.innerHTML = filtered.length
      ? `<div class="nav-grid">${filtered.map(([q, i]) => navButton(q, i)).join("")}</div>`
      : `<p class="nav-empty-filter">当前筛选下没有题目。</p>`;
    nav.querySelectorAll("button[data-idx]").forEach((b) => {
      b.addEventListener("click", () => goTo(Number(b.dataset.idx)));
    });
    const active = nav.querySelector(".nav-pill.active");
    if (active && nav.scrollHeight > nav.clientHeight) {
      nav.scrollTop = active.offsetTop - (nav.clientHeight - active.offsetHeight) / 2;
    }
    renderNavCounts();
    return;
  }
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

  renderNavCounts();
}

function clearImageTimers() {
  if (imageRetryTimer) {
    clearTimeout(imageRetryTimer);
    imageRetryTimer = null;
  }
  if (imageTimeoutTimer) {
    clearTimeout(imageTimeoutTimer);
    imageTimeoutTimer = null;
  }
}

function setImageError(on, message) {
  imageHasError = Boolean(on);
  $("image-error")?.classList.toggle("hidden", !on);
  if (message && $("image-error-text")) {
    $("image-error-text").textContent = message;
  }
}

function setImageLoading(on, message = "正在加载涂片图像…") {
  const el = $("image-loading");
  if (!el) return;
  if (message) el.textContent = message;
  el.classList.toggle("hidden", !on);
}

function buildImageAttemptUrl(baseUrl, attemptNum) {
  if (attemptNum <= 0) return baseUrl;
  const glue = baseUrl.includes("?") ? "&" : "?";
  return `${baseUrl}${glue}_r=${attemptNum}&_t=${Date.now()}`;
}

async function probeImageAuthStatus(baseUrl, token) {
  try {
    const res = await fetch(baseUrl, {
      method: "HEAD",
      credentials: "same-origin",
      cache: "no-store",
    });
    if (String(imageLoadToken) !== token) return null;
    return res.status;
  } catch {
    return null;
  }
}

function startImageAttempt(baseUrl, attemptNum, token) {
  clearImageTimers();
  const img = $("question-image");
  if (!img) return;
  img.dataset.loadToken = token;
  try {
    img.fetchPriority = "high";
  } catch {
    // older browsers
  }
  setImageError(false);
  const srcUrl = buildImageAttemptUrl(baseUrl, attemptNum);
  img.src = srcUrl;
  const ready = attemptNum === 0 && img.complete && img.naturalWidth > 0;
  if (ready) {
    setImageLoading(false);
    preloadUpcomingQuestionImages(attempt.questions, currentIdx);
    return;
  }
  const msg = attemptNum > 0
    ? `网络波动，正在自动重连加载图像（第 ${attemptNum}/${IMAGE_RETRY_DELAYS_MS.length} 次）…`
    : "正在加载涂片图像…";
  setImageLoading(true, msg);
  imageTimeoutTimer = setTimeout(() => {
    imageTimeoutTimer = null;
    if (img.dataset.loadToken !== token) return;
    if (img.complete && img.naturalWidth > 0) {
      setImageLoading(false);
      return;
    }
    handleImageLoadFailure(token, baseUrl, true);
  }, IMAGE_LOAD_TIMEOUT_MS);
}

async function handleImageLoadFailure(token, baseUrl, isTimeout = false) {
  clearImageTimers();
  if (String(imageLoadToken) !== token) return;
  invalidatePreloadedImage(baseUrl);

  if (!isTimeout && imageRetryCount <= 1 && !isOffline) {
    const statusCode = await probeImageAuthStatus(baseUrl, token);
    if (String(imageLoadToken) !== token) return;
    if (statusCode === 401) {
      setImageLoading(false);
      setImageError(true, "登录会话已过期，请先重新登录，系统将自动恢复图像加载。");
      openSessionModal();
      return;
    }
    if (statusCode === 403) {
      setImageLoading(false);
      setImageError(true, "当前账号状态需要刷新，请刷新页面后继续。");
      return;
    }
  }

  if (imageRetryCount < IMAGE_RETRY_DELAYS_MS.length) {
    const delay = IMAGE_RETRY_DELAYS_MS[imageRetryCount];
    imageRetryCount += 1;
    setImageLoading(
      true,
      `网络较慢，正在自动重连加载图像（第 ${imageRetryCount}/${IMAGE_RETRY_DELAYS_MS.length} 次）…`,
    );
    setImageError(false);
    imageRetryTimer = setTimeout(() => {
      imageRetryTimer = null;
      if (String(imageLoadToken) !== token) return;
      startImageAttempt(baseUrl, imageRetryCount, token);
    }, delay);
    return;
  }

  setImageLoading(false);
  setImageError(true, "图像加载失败，请检查网络连接后点击「重新加载图像」。");
}

function showQuestionImage(url) {
  clearImageTimers();
  const token = String(++imageLoadToken);
  imageCurrentBaseUrl = url;
  imageRetryCount = 0;
  startImageAttempt(url, 0, token);
}

function renderQuestion(idx) {
  currentIdx = idx;
  questionEnterAt = Date.now();
  lastInputAt = Date.now();
  timePaused = Boolean(document.hidden || guideDialog?.open);
  persistLocal();
  const q = currentQuestion();
  const cur = ensureAnswer(q.id);

  $("question-counter").textContent = `第 ${idx + 1} / ${attempt.questions.length} 题`;
  $("question-title").textContent = `题号 #${q.order_index + 1}`;
  $("meta-order").textContent = String(q.order_index + 1);
  $("meta-batch-pos").textContent = `${questionLabel(q, idx)} / ${attempt.questions.length}`;
  showQuestionImage(q.image_url);
  const noteInput = $("note-input"); // 教学站已去掉备注框，研究站保留
  if (noteInput) noteInput.value = cur.note || "";
  $("review-toggle").classList.toggle("is-on", Boolean(cur.review_flag));
  $("review-toggle").setAttribute("aria-pressed", cur.review_flag ? "true" : "false");
  $("review-toggle").textContent = cur.review_flag ? "已标记复查" : "标记复查";
  renderImageFeedback(cur.image_feedback || "");
  refreshSaveState();
  aiPanel?.show(q);
  renderOptions(q);

  if (noteInput) noteInput.oninput = () => {
    cancelAutoAdvance();
    const ans = ensureAnswer(q.id);
    ans.note = noteInput.value;
    markDirty(ans);
    persistLocal();
    scheduleSave();
  };

  $("prev-btn").disabled = idx === 0;
  $("next-btn").disabled = idx >= maxReachableIndex();
  renderNav();
  syncFlow();
  updateTimeLabel();
  if (timeTicker) clearInterval(timeTicker);
  timeTicker = setInterval(updateTimeLabel, 1000);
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
    if ($("note-input") && document.activeElement === $("note-input")) return;
    if (!$("submit-modal").classList.contains("hidden")) return;
    if (!$("lightbox").classList.contains("hidden")) return;
    ignoreOptionClicksUntil = Date.now() + 450;
    goTo(currentIdx + 1);
  }, delay);
}

function chooseAnswer(value, { force = false } = {}) {
  if (!force && Date.now() < ignoreOptionClicksUntil) return;
  const q = currentQuestion();
  if (LOCK_MODE) {
    if (awaitingFinalPick(q) || canReviseFinal(q)) {
      aiPanel.selectFinalByOption(value);
      renderOptions(q);
      syncFlow();
      return;
    }
    if (isFirstLocked(q)) {
      renderOptions(q);
      return;
    }
  }
  if (aiPanel?.isAnswerLocked(q.id)) return;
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
  scheduleSave();
  if (highlightUnanswered && answeredCount() === attempt.questions.length) {
    setUnansweredHighlight(false);
    setQuizFeedback("");
  }
  renderNav();
  aiPanel?.refresh();
  syncFlow();
  if (firstAnswer && !aiPanel?.keepsReaderOnQuestion && !LOCK_MODE) scheduleAutoAdvance();
}

function chooseAnswerByIndex(idx) {
  if (idx < 0 || idx >= optionsForDisplay.length) return;
  const label = optionsForDisplay[idx];
  const q = currentQuestion();
  if (LOCK_MODE) {
    chooseAnswer(label);
    return;
  }
  if (aiPanel?.isAnswerLocked(q.id)) {
    aiPanel.selectFinalByOption(label);
    return;
  }
  chooseAnswer(label);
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
  scheduleSave();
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
  scheduleSave();
}

function collectDirtyBatch() {
  const items = [];
  const revs = new Map();
  if (!attempt || !attempt.questions.length) return { items, revs };
  for (const q of attempt.questions) {
    const cur = ensureAnswer(q.id);
    if (!cur.dirty) continue;
    revs.set(q.id, cur.rev || 0);
    const item = {
      question_id: q.id,
      answer_text: cur.answer_text || "",
      note: cur.note || "",
      image_feedback: cur.image_feedback || "",
      review_flag: Boolean(cur.review_flag),
      time_spent_seconds: Math.max(0, Math.min(MAX_QUESTION_SECONDS, cur.time_spent_seconds || 0)),
      pre_ai_time_seconds: Math.max(0, Math.min(MAX_QUESTION_SECONDS, cur.pre_ai_time_seconds || 0)),
      post_ai_time_seconds: Math.max(0, Math.min(MAX_QUESTION_SECONDS, cur.post_ai_time_seconds || 0)),
      zoom_count: Math.max(0, cur.zoom_count || 0),
      pre_ai_zoom_count: Math.max(0, cur.pre_ai_zoom_count || 0),
      post_ai_zoom_count: Math.max(0, cur.post_ai_zoom_count || 0),
      blur_count: Math.max(0, cur.blur_count || 0),
      away_seconds: Math.max(0, cur.away_seconds || 0),
    };
    if (aiPanel) item.ai_disagree_reason = cur.ai_disagree_reason || "";
    items.push(item);
  }
  return { items, revs };
}

function applySavedSnapshots(snapshots, batch) {
  for (const saved of snapshots || []) {
    const cur = ensureAnswer(saved.question_id);
    if (batch && (cur.rev || 0) !== batch.revs.get(saved.question_id)) continue;
    cur.answer_text = saved.answer_text || "";
    cur.note = saved.note || "";
    cur.image_feedback = saved.image_feedback || "";
    cur.review_flag = Boolean(saved.review_flag);
    cur.time_spent_seconds = Math.max(cur.time_spent_seconds || 0, saved.time_spent_seconds || 0);
    cur.pre_ai_time_seconds = Math.max(cur.pre_ai_time_seconds || 0, saved.pre_ai_time_seconds || 0);
    cur.post_ai_time_seconds = Math.max(cur.post_ai_time_seconds || 0, saved.post_ai_time_seconds || 0);
    cur.zoom_count = Math.max(cur.zoom_count || 0, saved.zoom_count || 0);
    cur.pre_ai_zoom_count = Math.max(cur.pre_ai_zoom_count || 0, saved.pre_ai_zoom_count || 0);
    cur.post_ai_zoom_count = Math.max(cur.post_ai_zoom_count || 0, saved.post_ai_zoom_count || 0);
    cur.blur_count = Math.max(cur.blur_count || 0, saved.blur_count || 0);
    cur.away_seconds = Math.max(cur.away_seconds || 0, saved.away_seconds || 0);
    cur.ai_disagree_reason = saved.ai_disagree_reason || "";
    // 迟到的保存回执可能早于解锁落库（首答快照为空）：不要用它抹掉已拿到的首答快照
    cur.pre_ai_answer_text = saved.pre_ai_answer_text ?? cur.pre_ai_answer_text ?? null;
    cur.ai_revealed = Boolean(saved.ai_revealed) || cur.ai_revealed;
    cur.ai_final_confirmed = Boolean(saved.ai_final_confirmed) || cur.ai_final_confirmed;
    cur.first_locked = Boolean(saved.first_locked) || cur.first_locked;
    cur.final_confirm_count = Math.max(
      cur.final_confirm_count || 0,
      Number(saved.final_confirm_count || 0),
    );
    cur.dirty = false;
  }
}

function refreshSaveState() {
  if (!attempt || !attempt.questions.length) return;
  const pending = dirtyAnswerCount();
  if (isOffline) {
    setSaveState("离线（本机已存）", "error");
    return;
  }
  if (queueState === "retrying") {
    setSaveState(`同步重试中（${Math.round(queueRetryMs / 1000)}s）`, "error");
    return;
  }
  if (queueState === "saving") {
    setSaveState("同步中...", "muted");
    return;
  }
  if (pending > 0) {
    setSaveState(`待同步 ${pending} 题`, "muted");
    return;
  }
  const cur = ensureAnswer(currentQuestion().id);
  const saved = answerHasSavedContent(cur);
  setSaveState(saved ? "已同步" : "未作答", saved ? "success" : "muted");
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
  if (error?.status === 401) {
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

// 翻页不阻塞在网络请求上：界面先渲染，同步由队列在后台完成。
function goTo(idx) {
  if (idx < 0 || idx >= attempt.questions.length || idx === currentIdx) return false;
  if (LOCK_MODE && idx > maxReachableIndex()) {
    setQuizFeedback("请按顺序完成当前题目后再进入下一题。", "error");
    return false;
  }
  const prevQ = currentQuestion();
  if (prevQ && canReviseFinal(prevQ)) {
    aiPanel?.clearPendingFinal?.(prevQ.id);
  }
  cancelAutoAdvance();
  settleAway();
  accrueCurrentTime();
  persistLocal();
  if (isOffline) {
    setSaveState("离线（本机已存）", "error");
  } else {
    saveQueue?.flushNow().catch(() => {});
  }
  setQuizFeedback("");
  renderQuestion(idx);
  if ($("ai-panel-body") && window.matchMedia?.("(max-width: 1000px)").matches) {
    document.querySelector(".case-panel")?.scrollIntoView({ block: "start" });
  }
  return true;
}

function scheduleSave() {
  persistLocal();
  updateSaveDetails();
  saveQueue?.schedule();
}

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

function boundedKeepaliveItems(items, priorityQuestionId) {
  if (!items.length) return [];
  const sorted = [...items].sort((a, b) => {
    if (a.question_id === priorityQuestionId) return -1;
    if (b.question_id === priorityQuestionId) return 1;
    return 0;
  });
  const selected = [];
  let bytes = 16;
  for (const item of sorted) {
    const chunkBytes = JSON.stringify(item).length + 2;
    if (selected.length > 0 && bytes + chunkBytes > KEEPALIVE_BYTE_BUDGET) break;
    selected.push(item);
    bytes += chunkBytes;
  }
  return selected;
}

function beginAway() {
  if (!attempt || attempt.status !== "in_progress" || !attempt.questions.length) return;
  if (awayStartMs !== null) return;
  awayStartMs = Date.now();
  const q = currentQuestion();
  if (!q) return;
  const cur = ensureAnswer(q.id);
  cur.blur_count = Math.min(500, (cur.blur_count || 0) + 1);
  markDirty(cur);
}

function settleAway({ keepAway = false } = {}) {
  if (awayStartMs === null) return;
  const now = Date.now();
  const elapsedAway = Math.max(0, Math.min(3600, Math.round((now - awayStartMs) / 1000)));
  awayStartMs = keepAway ? now : null;
  if (!attempt || !attempt.questions.length || elapsedAway <= 0) return;
  const q = currentQuestion();
  if (!q) return;
  const cur = ensureAnswer(q.id);
  cur.away_seconds = Math.min(36000, Math.max(0, cur.away_seconds || 0) + elapsedAway);
  markDirty(cur);
}

function persistOnLeave() {
  if (!attempt) return;
  settleAway({ keepAway: true });
  accrueCurrentTime();
  persistLocal();
  const { items } = collectDirtyBatch();
  if (!items.length || isOffline) return;
  const bounded = boundedKeepaliveItems(items, currentQuestion()?.id);
  if (bounded.length) {
    apiKeepalive("PUT", `/api/attempts/${attempt.id}/answers`, { answers: bounded });
  }
}

function pauseTimer() {
  accrueCurrentTime();
  timePaused = true;
}

function resumeTimer() {
  if (guideDialog?.open) return;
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
  if (tag === "input" && ["radio", "checkbox"].includes(String(target.type).toLowerCase())) return false;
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
    const img = $("question-image");
    if (imageHasError || (img && (!img.complete || img.naturalWidth === 0))) {
      retryCurrentImage();
    }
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
  invalidatePreloadedImage(q.image_url);
  clearImageTimers();
  const token = String(++imageLoadToken);
  imageCurrentBaseUrl = q.image_url;
  imageRetryCount = 0;
  startImageAttempt(q.image_url, 1, token);
}

function openCurrentLightbox() {
  if (!$("image-error")?.classList.contains("hidden")) return;
  const q = currentQuestion();
  const cur = ensureAnswer(q.id);
  cur.zoom_count = (cur.zoom_count || 0) + 1;
  if (cur.ai_revealed) {
    cur.post_ai_zoom_count = (cur.post_ai_zoom_count || 0) + 1;
  } else {
    cur.pre_ai_zoom_count = (cur.pre_ai_zoom_count || 0) + 1;
  }
  markDirty(cur);
  persistLocal();
  scheduleSave();
  const pos = `第 ${currentIdx + 1}/${attempt.questions.length} 题`;
  const aiSummary = aiPanel?.getRevealedSummary(q.id);
  const caption = aiSummary
    ? `${pos} · ThyroMentor 提示：${aiSummary.suggested_label}${aiSummary.features.length ? `（${aiSummary.features.join(" · ")}）` : ""}`
    : `${pos} · 双击快速放大 2.4×，双指或滚轮自由缩放平移`;
  lightbox.open(q.image_url, {
    caption,
    canPrev: currentIdx > 0,
    canNext: currentIdx < maxReachableIndex(),
  });
}

function jumpToFirstPending() {
  if (!attempt?.questions?.length) return;
  const pendingIdx = attempt.questions.findIndex((q) => !isQuestionComplete(q));
  if (pendingIdx >= 0) {
    goTo(pendingIdx);
    if (document.body.classList.contains("sheet-open")) {
      $("sheet-close")?.click();
    }
    return;
  }
  const reviewIdx = attempt.questions.findIndex((q) => Boolean(ensureAnswer(q.id).review_flag));
  if (reviewIdx >= 0) {
    goTo(reviewIdx);
    if (document.body.classList.contains("sheet-open")) {
      $("sheet-close")?.click();
    }
    setQuizFeedback("全部题目已完成，已定位到首道复查题。", "success");
    return;
  }
  setQuizFeedback("本批全部题目已完成，可以直接点击提交。", "success");
}

function bindReadingGuide() {
  const button = $("review-guide");
  if (!guideDialog || !button) return;
  button.disabled = false;
  button.addEventListener("click", async () => {
    if (guideDialog.open) return;
    if (locking || aiPanel?.busy || isSubmitting) {
      setQuizFeedback("正在处理本题，请稍后再打开阅片教学。");
      return;
    }
    if (!guideDialog.childElementCount) {
      button.disabled = true;
      try {
        const { mountGuide } = await import("./teach_guide.js?v=20261222b");
        mountGuide(guideDialog);
      } catch {
        setQuizFeedback("阅片教学加载失败，请检查网络后重试。");
        return;
      } finally {
        button.disabled = false;
      }
    }
    if (locking || aiPanel?.busy || isSubmitting || sessionModalOpen) return;
    cancelAutoAdvance();
    pauseTimer();
    persistLocal();
    guideDialog.showModal();
    history.pushState({ readingGuide: true }, "");
  });
  // 手机系统返回键只收起教学，不卸载尚未确认的作答。
  window.addEventListener("popstate", () => {
    if (guideDialog.open && !history.state?.readingGuide) guideDialog.close();
  });
  guideDialog.addEventListener("close", () => {
    if (history.state?.readingGuide) history.back();
    if (!document.hidden) resumeTimer();
    button.focus({ preventScroll: true });
  });
}

function bindControls() {
  bindReadingGuide();
  $("prev-btn").addEventListener("click", () => { goTo(currentIdx - 1); });
  $("next-btn").addEventListener("click", () => { goTo(currentIdx + 1); });
  $("save-btn").addEventListener("click", async () => {
    const saved = await flushSave({ includeTime: true });
    if (!saved) setQuizFeedback("保存失败，请检查网络后重试（答案已保存在本机）。");
    else setQuizFeedback("已同步到服务器。", "success");
  });
  $("export-backup-btn")?.addEventListener("click", () => {
    accrueCurrentTime();
    persistLocal();
    if (downloadAttemptBackup(attempt, ensureAnswer)) {
      setQuizFeedback("已下载本批作答本地备份 JSON。", "success");
    }
  });
  $("jump-first-pending-btn")?.addEventListener("click", jumpToFirstPending);
  $("nav-filter-bar")?.querySelectorAll("[data-nav-filter]").forEach((pill) => {
    pill.addEventListener("click", () => {
      navFilter = pill.dataset.navFilter || "all";
      $("nav-filter-bar").querySelectorAll("[data-nav-filter]").forEach((b) => {
        b.classList.toggle("active", b === pill);
      });
      renderNav();
    });
  });
  $("review-toggle").addEventListener("click", toggleReview);
  $("feedback-unclear")?.addEventListener("click", () => toggleImageFeedback(IMAGE_FEEDBACK.unclear));
  $("feedback-incorrect")?.addEventListener("click", () => toggleImageFeedback(IMAGE_FEEDBACK.incorrect));
  $("submit-btn").addEventListener("click", openSubmitReview);
  $("flow-btn")?.addEventListener("click", () => flowAction?.());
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
  $("question-image").addEventListener("error", (event) => {
    const token = event.target.dataset.loadToken;
    if (token !== String(imageLoadToken)) return;
    handleImageLoadFailure(token, imageCurrentBaseUrl || currentQuestion()?.image_url || "", false);
  });
  $("question-image").addEventListener("load", (event) => {
    if (event.target.dataset.loadToken !== String(imageLoadToken)) return;
    clearImageTimers();
    imageRetryCount = 0;
    setImageLoading(false);
    setImageError(false);
    preloadUpcomingQuestionImages(attempt.questions, currentIdx);
  });
  $("note-input")?.addEventListener("focus", cancelAutoAdvance);

  const qImg = $("question-image");
  if (qImg) {
    qImg.draggable = false;
    qImg.addEventListener("contextmenu", (event) => event.preventDefault());
    qImg.addEventListener("dragstart", (event) => event.preventDefault());
  }
  $("image-tile")?.addEventListener("contextmenu", (event) => event.preventDefault());

  window.addEventListener("pagehide", persistOnLeave);
  window.addEventListener("beforeunload", persistOnLeave);
  window.addEventListener("blur", () => {
    pauseTimer();
    beginAway();
    persistLocal();
    if (!isOffline && dirtyAnswerCount() > 0) {
      saveQueue?.flushNow().catch(() => {});
    }
  });
  window.addEventListener("focus", () => {
    settleAway();
    if (!document.hidden) resumeTimer();
  });
  window.addEventListener("offline", () => {
    persistLocal();
    setNetworkState(true);
  });
  window.addEventListener("online", async () => {
    setNetworkState(false);
    const img = $("question-image");
    if (attempt && (imageHasError || (img && (!img.complete || img.naturalWidth === 0)))) {
      retryCurrentImage();
    }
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
      beginAway();
      persistLocal();
      if (!isOffline && dirtyAnswerCount() > 0) {
        saveQueue?.flushNow().catch(() => {});
      }
    } else {
      settleAway();
      resumeTimer();
      const img = $("question-image");
      if (attempt && !isOffline && (imageHasError || (img && (!img.complete || img.naturalWidth === 0)))) {
        retryCurrentImage();
      }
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
    if (guideDialog?.open || isEditableTarget(e.target) || e.altKey || e.ctrlKey || e.metaKey) return;
    if (!$("lightbox").classList.contains("hidden")) {
      if (e.key === "Escape" || e.key.toLowerCase() === "z") lightbox?.close();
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
    } else if (e.key === "Enter" && e.target?.tagName?.toLowerCase() !== "button") {
      if (aiPanel?.triggerPrimaryStep()) {
        e.preventDefault();
      } else if (LOCK_MODE && flowAction && !$("flow-btn")?.disabled) {
        e.preventDefault();
        flowAction();
      }
    } else if (e.key.toLowerCase() === "z") {
      e.preventDefault();
      openCurrentLightbox();
    } else if (e.key.toLowerCase() === "r") {
      e.preventDefault();
      toggleReview();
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
    const done = LOCK_MODE ? isQuestionComplete(q) : Boolean(a.answer_text);
    if (done) answered++;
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
  settleAway();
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
      const firstIdx = stats.unanswered[0][1];
      if (firstIdx !== currentIdx) goTo(firstIdx);
      setQuizFeedback(
        LOCK_MODE
          ? `还有 ${stats.unanswered.length} 题未锁定（或未确认终答），全部完成后才能交卷。`
          : `还有 ${stats.unanswered.length} 题未作答，请完成全部 ${stats.total} 题后再提交。`,
        "error",
      );
      return;
    }
    const unreviewed = aiPanel ? aiPanel.firstUnreviewedIndex() : -1;
    if (unreviewed >= 0) {
      if (unreviewed !== currentIdx) goTo(unreviewed);
      setQuizFeedback("单题三步评估要求每题都在查看 AI 建议后确认最终判读（维持或修改），才能提交。", "error");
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
    const firstIdx = stats.unanswered[0][1];
    if (firstIdx !== currentIdx) goTo(firstIdx);
    setQuizFeedback(
      `还有 ${stats.unanswered.length} 题未作答，请完成全部 ${stats.total} 题后再提交。`,
      "error",
    );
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

function bindLightbox() {
  lightbox = createLightbox({
    overlay: $("lightbox"),
    stage: $("lightbox-stage"),
    image: $("lightbox-image"),
    closeBtn: $("lightbox-close"),
    prevBtn: $("lightbox-prev-btn"),
    nextBtn: $("lightbox-next-btn"),
    fitBtn: $("fit-btn"),
    actualBtn: $("actual-btn"),
    zoomInBtn: $("zoom-in-btn"),
    zoomOutBtn: $("zoom-out-btn"),
    scaleLabel: $("lightbox-scale"),
    captionEl: $("lightbox-caption"),
    onPrev: () => {
      if (currentIdx > 0) {
        goTo(currentIdx - 1);
        openCurrentLightbox();
      }
    },
    onNext: () => {
      if (currentIdx < maxReachableIndex()) {
        goTo(currentIdx + 1);
        openCurrentLightbox();
      }
    },
  });
  $("image-tile").addEventListener("click", openCurrentLightbox);
}

load();

const PREFIX = "thyropada:attempt:";
const AI_CACHE_PREFIX = "thyromentor:ai-cache:";

function storage() {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

function sessionStore() {
  try {
    return window.sessionStorage || window.localStorage;
  } catch {
    return storage();
  }
}

export function loadAttemptStore(attemptId) {
  const store = storage();
  if (!store) return null;
  try {
    const raw = store.getItem(PREFIX + attemptId);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" ? parsed : null;
  } catch {
    return null;
  }
}

export function saveAttemptStore(attemptId, data) {
  const store = storage();
  if (!store) return false;
  try {
    store.setItem(PREFIX + attemptId, JSON.stringify({
      ...data,
      updatedAt: Date.now(),
    }));
    return true;
  } catch {
    return false;
  }
}

export function clearAttemptStore(attemptId) {
  const store = storage();
  if (store) {
    try {
      store.removeItem(PREFIX + attemptId);
    } catch {
      // ignore quota / private mode
    }
  }
  clearAiSuggestionCache(attemptId);
}

export function loadAiSuggestionCache(attemptId) {
  const store = sessionStore();
  if (!store) return {};
  try {
    const raw = store.getItem(AI_CACHE_PREFIX + attemptId);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" ? parsed : {};
  } catch {
    return {};
  }
}

export function saveAiSuggestionCache(attemptId, questionId, suggestion) {
  const store = sessionStore();
  if (!store || !suggestion) return false;
  try {
    const current = loadAiSuggestionCache(attemptId);
    current[String(questionId)] = suggestion;
    store.setItem(AI_CACHE_PREFIX + attemptId, JSON.stringify(current));
    return true;
  } catch {
    return false;
  }
}

export function clearAiSuggestionCache(attemptId) {
  const store = sessionStore();
  if (!store) return;
  try {
    store.removeItem(AI_CACHE_PREFIX + attemptId);
  } catch {
    // ignore
  }
}

export function buildAttemptBackupPayload(attempt, getAnswer) {
  if (!attempt) return null;
  const rows = (attempt.questions || []).map((q, idx) => {
    const ans = getAnswer(q.id) || {};
    return {
      question_id: q.id,
      order_index: q.order_index,
      batch_position: Number.isFinite(q.batch_position) ? q.batch_position : idx,
      pre_ai_answer_text: ans.pre_ai_answer_text || null,
      answer_text: ans.answer_text || "",
      ai_revealed: Boolean(ans.ai_revealed),
      ai_final_confirmed: Boolean(ans.ai_final_confirmed),
      ai_disagree_reason: ans.ai_disagree_reason || "",
      note: ans.note || "",
      image_feedback: ans.image_feedback || "",
      review_flag: Boolean(ans.review_flag),
      time_spent_seconds: Math.max(0, ans.time_spent_seconds || 0),
      unsynced: Boolean(ans.dirty),
    };
  });
  return {
    attempt_id: attempt.id,
    task_code: attempt.task_code,
    task_name: attempt.task_name,
    mode: attempt.mode || "independent",
    batch_index: attempt.batch_index || 0,
    exported_at: new Date().toISOString(),
    total: rows.length,
    answered: rows.filter((r) => Boolean(r.answer_text)).length,
    unsynced_count: rows.filter((r) => r.unsynced).length,
    answers: rows,
  };
}

export function downloadAttemptBackup(attempt, getAnswer) {
  const payload = buildAttemptBackupPayload(attempt, getAnswer);
  if (!payload || typeof document === "undefined") return false;
  const blob = new Blob([JSON.stringify(payload, null, 2)], {
    type: "application/json;charset=utf-8",
  });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `thyromentor-${attempt.task_code}-b${(attempt.batch_index || 0) + 1}-attempt${attempt.id}.json`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1500);
  return true;
}

export function introSeenKey(userId) {
  return `thyropada:quiz-intro:${userId || "anon"}`;
}

export function hasSeenQuizIntro(userId) {
  const store = storage();
  if (!store) return false;
  try {
    return store.getItem(introSeenKey(userId)) === "1";
  } catch {
    return false;
  }
}

export function markQuizIntroSeen(userId) {
  const store = storage();
  if (!store) return;
  try {
    store.setItem(introSeenKey(userId), "1");
  } catch {
    // ignore
  }
}

const PREFIX = "thyropada:attempt:";

function storage() {
  try {
    return window.localStorage;
  } catch {
    return null;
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
  if (!store) return;
  try {
    store.removeItem(PREFIX + attemptId);
  } catch {
    // ignore quota / private mode
  }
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

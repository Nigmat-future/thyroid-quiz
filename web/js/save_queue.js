// 答案保存队列：合并在途请求、失败退避重试。
// 不碰 DOM、不读全局，依赖全部注入 —— 便于在 Node 里直接测。
//
// 解决两个线上问题：
//   1. 防抖保存与翻页保存会同时发出同一份 PUT（生产日志实测写放大 1.84x）。
//   2. 翻页同步等待保存返回，网络抖动直接变成点击卡顿。

const DEFAULT_DEBOUNCE_MS = 600;
const DEFAULT_RETRY_BASE_MS = 1000;
const DEFAULT_RETRY_MAX_MS = 15000;
const DEFAULT_MAX_ROUNDS = 5;

/**
 * @param {object} deps
 * @param {() => {items: Array<object>, revs: Map<number, number>}|null} deps.collect
 *        取一份当前待保存快照；没有待保存项时返回空 items。
 * @param {(items: Array<object>) => Promise<object>} deps.send 真正发请求。
 * @param {(response: object, batch: object) => void} deps.commit 把服务端回执写回本地状态。
 * @param {() => boolean} [deps.isOffline] 离线时不发请求，等 online 事件再 flush。
 * @param {(state: string, detail?: number) => void} [deps.onState]
 *        状态流转：pending / saving / saved / idle / offline / retrying。
 * @param {(error: Error) => boolean} [deps.onError]
 *        返回 false 表示该错误不该重试（如 401 交给重新登录流程、409 已提交）。
 */
export function createSaveQueue({
  collect,
  send,
  commit,
  isOffline = () => false,
  onState = () => {},
  onError = () => true,
  debounceMs = DEFAULT_DEBOUNCE_MS,
  retryBaseMs = DEFAULT_RETRY_BASE_MS,
  retryMaxMs = DEFAULT_RETRY_MAX_MS,
  maxRounds = DEFAULT_MAX_ROUNDS,
  setTimer = setTimeout,
  clearTimer = clearTimeout,
} = {}) {
  let debounceTimer = null;
  let retryTimer = null;
  let retryDelayMs = retryBaseMs;
  let inFlight = null;
  let requestedAgain = false;
  let stopped = false;

  function cancelDebounce() {
    if (debounceTimer !== null) {
      clearTimer(debounceTimer);
      debounceTimer = null;
    }
  }

  function cancelRetry() {
    if (retryTimer !== null) {
      clearTimer(retryTimer);
      retryTimer = null;
    }
    retryDelayMs = retryBaseMs;
  }

  function scheduleRetry() {
    if (retryTimer !== null || stopped) return;
    const delay = retryDelayMs;
    onState("retrying", delay);
    retryTimer = setTimer(() => {
      retryTimer = null;
      flushNow().catch(() => {});
    }, delay);
    retryDelayMs = Math.min(retryMaxMs, retryDelayMs * 2);
  }

  function hasPending() {
    const batch = collect();
    return Boolean(batch && batch.items && batch.items.length);
  }

  async function drain() {
    let ok = true;
    for (let round = 0; round < maxRounds; round += 1) {
      requestedAgain = false;

      const batch = collect();
      if (!batch || !batch.items || !batch.items.length) {
        cancelRetry();
        onState("idle");
        return ok;
      }
      if (isOffline()) {
        onState("offline");
        return false;
      }

      onState("saving");
      let response;
      try {
        response = await send(batch.items);
      } catch (error) {
        if (onError(error) !== false) scheduleRetry();
        return false;
      }

      commit(response, batch);
      cancelRetry();
      onState("saved");

      if (!hasPending()) return ok;
      // 还有脏数据，但没人再要求 flush（例如回执因 rev 变化没清掉标记）：
      // 交回防抖，别在这里连着打服务器。
      if (!requestedAgain) {
        schedule();
        return ok;
      }
      // 请求在途期间用户又改了答案且要求了保存 → 立刻再发一轮。
    }

    // 连续 maxRounds 轮都没排空（用户一直在改）：同样交回防抖。
    schedule();
    return ok;
  }

  /**
   * 防抖排队一次保存。
   *
   * 已经排上退避重试时直接返回：重试会重新 collect 全部脏数据，
   * 再叠一个防抖只会多打一次注定失败的请求，还会把「N 秒后重试」
   * 的提示覆盖成「保存中...」。
   */
  function schedule() {
    if (stopped || retryTimer !== null) return;
    cancelDebounce();
    onState("pending");
    debounceTimer = setTimer(() => {
      debounceTimer = null;
      flushNow().catch(() => {});
    }, debounceMs);
  }

  /**
   * 立刻保存。已有请求在途时不再发第二份，而是复用同一个 promise 并
   * 标记「排空后再跑一轮」—— 这就是写放大的修复点。
   * @returns {Promise<boolean>} 全部落库为 true。
   */
  function flushNow() {
    if (stopped) return Promise.resolve(false);
    cancelDebounce();
    if (inFlight) {
      requestedAgain = true;
      return inFlight;
    }
    inFlight = drain().finally(() => {
      inFlight = null;
    });
    return inFlight;
  }

  /** 是否有请求在途。 */
  function isBusy() {
    return inFlight !== null;
  }

  /** 拆掉所有定时器；提交成功或离开页面时调用。 */
  function stop() {
    stopped = true;
    cancelDebounce();
    cancelRetry();
  }

  return { schedule, flushNow, isBusy, hasPending, stop };
}

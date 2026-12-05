// 统一的 fetch 封装：自动带 cookie + 匿名设备标识 + 抛业务错误。
// 所有页面通过 ESM import 复用。

const DEVICE_ID_KEY = "thyromentor:device_id";
let cachedDeviceId = "";

export function getDeviceId() {
  if (cachedDeviceId) return cachedDeviceId;
  try {
    const stored = localStorage.getItem(DEVICE_ID_KEY);
    if (stored && stored.length >= 8) {
      cachedDeviceId = stored.slice(0, 64);
      return cachedDeviceId;
    }
    const fresh = (typeof crypto !== "undefined" && crypto.randomUUID)
      ? crypto.randomUUID()
      : `dev_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 12)}`;
    localStorage.setItem(DEVICE_ID_KEY, fresh);
    cachedDeviceId = fresh.slice(0, 64);
    return cachedDeviceId;
  } catch {
    return "";
  }
}

function baseHeaders() {
  const headers = { Accept: "application/json" };
  const devId = getDeviceId();
  if (devId) headers["X-Device-Id"] = devId;
  return headers;
}

export async function api(method, path, body) {
  const opts = {
    method,
    credentials: "same-origin",
    headers: baseHeaders(),
  };
  if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(path, opts);
  let data = null;
  const ct = res.headers.get("Content-Type") || "";
  if (ct.includes("application/json")) {
    try {
      data = await res.json();
    } catch {
      data = null;
    }
  }
  if (!res.ok) {
    const detail = data && (data.detail || data.message);
    const msg = typeof detail === "string" ? detail : `请求失败 (${res.status})`;
    if (res.status === 403 && msg === "请先完善个人资料") {
      window.dispatchEvent(new CustomEvent("profile:required"));
    }
    if (
      res.status === 401
      && path !== "/api/auth/login"
      && path !== "/api/auth/register"
      && path !== "/api/auth/password-reset"
    ) {
      window.dispatchEvent(new CustomEvent("session:expired"));
    }
    const err = new Error(msg);
    err.status = res.status;
    err.payload = data;
    throw err;
  }
  return data;
}

export function apiKeepalive(method, path, body) {
  const headers = baseHeaders();
  const opts = {
    method,
    credentials: "same-origin",
    keepalive: true,
    headers,
  };
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  return fetch(path, opts).catch(() => null);
}

export const apiGet = (path) => api("GET", path);
export const apiPost = (path, body) => api("POST", path, body);
export const apiPut = (path, body) => api("PUT", path, body);
export const apiPatch = (path, body) => api("PATCH", path, body);
export const apiDelete = (path) => api("DELETE", path);

export async function fetchMe() {
  try {
    return await apiGet("/api/me");
  } catch (e) {
    if (e.status === 401) return null;
    throw e;
  }
}

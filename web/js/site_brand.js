// 站点环境识别与 ThyroMentor 视觉统一层：
// 当 SITE_PROFILE=teaching 时，登录/注册/结果/题库/后台自动切换为 ThyroMentor 顶栏与中性阅片视觉。
import { apiPost, fetchMe } from "./api.js";

const PROFILE_CACHE_KEY = "thyro:site_profile";
const TEACH_CSS_ID = "thyromentor-teach-css";
const TEACH_CSS_HREF = "/static/teach.css?v=20261127c";

const MARK_SVG = `
  <svg class="teach-mark" viewBox="0 0 32 32" aria-hidden="true">
    <path d="M5 6c5 0 9 4 9 10s-3 10-7 10c-3 0-4-4-4-9S3 6 5 6Z"/>
    <path d="M27 6c-5 0-9 4-9 10s3 10 7 10c3 0 4-4 4-9S29 6 27 6Z"/>
    <path d="M13 14h6v5h-6z"/>
  </svg>`;

function readCachedProfile() {
  try {
    return window.sessionStorage?.getItem(PROFILE_CACHE_KEY) || "";
  } catch {
    return "";
  }
}

function writeCachedProfile(profile) {
  try {
    if (profile) window.sessionStorage?.setItem(PROFILE_CACHE_KEY, profile);
  } catch {
    // ignore private mode
  }
}

export function ensureTeachStylesheet() {
  if (document.querySelector('link[href*="/static/teach.css"]')) return;
  const link = document.createElement("link");
  link.id = TEACH_CSS_ID;
  link.rel = "stylesheet";
  link.href = TEACH_CSS_HREF;
  document.head.appendChild(link);
}

export async function getSiteProfile() {
  if (document.body?.classList.contains("teach")) {
    writeCachedProfile("teaching");
    return "teaching";
  }
  const cached = readCachedProfile();
  if (cached === "teaching") {
    ensureTeachStylesheet();
    document.body?.classList.add("teach");
  }
  try {
    const res = await fetch("/api/health", { credentials: "same-origin" });
    if (res.ok) {
      const data = await res.json();
      const profile = String(data?.site_profile || "research").toLowerCase();
      writeCachedProfile(profile);
      return profile;
    }
  } catch {
    // fallback to cached profile
  }
  return cached || "research";
}

export async function isTeachingSite() {
  return (await getSiteProfile()) === "teaching";
}

function buildTopbar(activePage) {
  const header = document.createElement("header");
  header.className = "teach-topbar";
  header.innerHTML = `
    <a class="teach-brand" href="/">
      ${MARK_SVG}
      <span class="teach-brand-text">
        <strong>ThyroMentor</strong>
        <small>甲状腺 FNA 细胞学 AI 教学与评估</small>
      </span>
    </a>
    <nav class="teach-nav" aria-label="主导航">
      <a href="/" class="nav-link ${activePage === "home" || activePage === "result" ? "active" : ""}">病例作答</a>
      <a href="/author" class="nav-link hidden ${activePage === "author" ? "active" : ""}" data-role="author admin">题库与存储</a>
      <a href="/admin" class="nav-link hidden ${activePage === "admin" ? "active" : ""}" data-role="admin">数据与统计</a>
    </nav>
    <span class="teach-user" id="teach-user"></span>`;
  return header;
}

async function hydrateTopbarUser() {
  const me = await fetchMe().catch(() => null);
  const slot = document.getElementById("teach-user");
  if (!me || !slot) return me;
  document.querySelectorAll(".teach-nav [data-role]").forEach((link) => {
    if (link.dataset.role.split(" ").includes(me.role)) link.classList.remove("hidden");
  });
  const badge = document.createElement("span");
  badge.className = "teach-user-name";
  badge.textContent = me.display_name || me.username;
  const logout = document.createElement("button");
  logout.type = "button";
  logout.className = "btn";
  logout.textContent = "退出";
  logout.addEventListener("click", async () => {
    await apiPost("/api/auth/logout").catch(() => null);
    window.location.href = "/login";
  });
  slot.replaceChildren(badge, logout);
  return me;
}

export async function applyTeachingSiteChrome({ page = "" } = {}) {
  const teaching = await isTeachingSite();
  if (!teaching) return false;

  ensureTeachStylesheet();
  document.body.classList.add("teach");
  if (document.title.includes("ThyroPADA")) {
    document.title = document.title.replace("ThyroPADA", "ThyroMentor");
  }

  if (page === "auth") {
    const panel = document.querySelector(".auth-panel");
    if (panel && !panel.querySelector(".teach-auth-brand")) {
      const brand = document.createElement("a");
      brand.href = "/";
      brand.className = "teach-auth-brand";
      brand.innerHTML = `
        ${MARK_SVG}
        <div>
          <strong>ThyroMentor</strong>
          <span>甲状腺 FNA 细胞学 AI 教学与评估平台</span>
        </div>`;
      panel.prepend(brand);
    }
    const eyebrow = panel?.querySelector(".eyebrow");
    if (eyebrow) {
      eyebrow.textContent = eyebrow.textContent.replace("研究账号", "教学评估账号");
    }
    return true;
  }

  const oldHeader = document.querySelector(".site-header");
  if (oldHeader && !document.querySelector(".teach-topbar")) {
    const topbar = buildTopbar(page);
    const titleText = oldHeader.querySelector("h1")?.textContent || "";
    const metaEl = oldHeader.querySelector("#task-meta");
    const subhead = document.createElement("div");
    subhead.className = "teach-subhead teach-subhead-compact";
    const backHref = page === "author_task" ? "/author" : "/";
    const backLabel = page === "author_task" ? "返回题库列表" : "返回病例列表";
    subhead.innerHTML = `
      ${page === "result" || page === "author_task"
        ? `<a href="${backHref}" class="back-link" aria-label="${backLabel}"><span>${backLabel}</span></a>`
        : ""}
      <div class="teach-title">
        <h1 id="task-name">${titleText}</h1>
        ${metaEl ? `<p class="eyebrow" id="task-meta">${metaEl.innerHTML}</p>` : ""}
      </div>`;
    oldHeader.replaceWith(topbar, subhead);
    hydrateTopbarUser();
  }
  return true;
}

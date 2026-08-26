// 平台管理：账号管理 + 判读记录筛选 + 数据导出
import { apiDelete, apiGet, apiPatch } from "./api.js";
import { bindAttemptDetailButtons, formatAuc, formatSubmitAttempts } from "./admin_attempt_detail.js";
import { bindCareerStageField, formatCareerLabel, fillCareerFields } from "./career.js";
import { requireLoggedInWithProfile } from "./profile.js";

const $ = (id) => document.getElementById(id);

const ROLE_LABELS = { admin: "管理员", author: "任务管理员", doctor: "判读者" };
const STATUS_LABELS = { in_progress: "进行中", submitted: "已提交" };
const adminViews = { users: "management", attempts: "management" };
const RESEARCH_VIEW = "research";
const RESEARCH_VIEW_CLASS = "research-view";

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

function fmt(d) { return d ? new Date(d).toLocaleString("zh-CN", { hour12: false }) : "-"; }
function formatPercent(value) { return typeof value === "number" ? `${(value * 100).toFixed(1)}%` : "-"; }
function formatAgreement(item) {
  return item.answered ? `${item.correct}/${item.answered} (${formatPercent(item.accuracy)})` : "-";
}
function renderMetricLines(lines) {
  return `<div class="metric-stack">${lines.map(([label, value]) => `
    <div><span>${escapeHtml(label)}</span><strong>${value}</strong></div>
  `).join("")}</div>`;
}
function renderUserCoreMetrics(user) {
  return renderMetricLines([
    ["整体AUC", formatAuc(user.auc)],
    ["Accuracy", formatAgreement(user)],
    ["不确定", `${user.uncertain || 0}`],
  ]);
}
function renderUserDiagnosticMetrics(user) {
  return renderMetricLines([
    ["NPV", formatPercent(user.npv)],
    ["PPV", formatPercent(user.ppv)],
    ["Sensitivity", formatPercent(user.sensitivity)],
    ["Specificity", formatPercent(user.specificity)],
  ]);
}
function renderUserProgress(user) {
  return renderMetricLines([
    ["已提交尝试", `${user.submitted_attempts || 0}`],
    ["已提交已答", `${user.submitted_answered || 0} 题`],
    ["进行中已答", `${user.in_progress_answered || 0} 题`],
  ]);
}
function renderAttemptAgreement(attempt) {
  if (!attempt.answered) return "-";
  return `${attempt.correct}/${attempt.answered} (${formatPercent(attempt.score)})`
    + `<span class="history-subtext">已答 ${attempt.answered}/${attempt.total || 0}</span>`;
}
function renderAttemptFeedback(attempt) {
  const unclear = attempt.feedback_unclear || 0;
  const incorrect = attempt.feedback_incorrect || 0;
  if (!unclear && !incorrect) return "-";
  const parts = [];
  if (unclear) parts.push(`不清晰 ${unclear}`);
  if (incorrect) parts.push(`有误 ${incorrect}`);
  return parts.join(" · ");
}
function renderFeedbackSummaryBanner(list) {
  const unclear = list.reduce((sum, item) => sum + (item.feedback_unclear || 0), 0);
  const incorrect = list.reduce((sum, item) => sum + (item.feedback_incorrect || 0), 0);
  const total = unclear + incorrect;
  if (!total) {
    return `
      <div class="summary-block feedback-summary">
        <div class="panel-head summary-head">
          <div><p class="eyebrow">图像反馈汇总</p><h3>当前筛选</h3></div>
        </div>
        <p class="brand-copy">暂无图像反馈记录。</p>
      </div>`;
  }
  return `
    <div class="summary-block feedback-summary">
      <div class="panel-head summary-head">
        <div><p class="eyebrow">图像反馈汇总</p><h3>当前筛选</h3></div>
      </div>
      <div class="feedback-summary-grid">
        <div class="summary-card"><span>反馈总数</span><strong>${total}</strong></div>
        <div class="summary-card"><span>图片不清晰</span><strong>${unclear}</strong></div>
        <div class="summary-card"><span>图片有误</span><strong>${incorrect}</strong></div>
        <div class="summary-card"><span>涉及判读记录</span><strong>${list.filter((item) => (item.feedback_unclear || 0) + (item.feedback_incorrect || 0) > 0).length}</strong></div>
      </div>
    </div>`;
}
function renderAttemptSummaryTable(list, researchView) {
  if (!list.length) return `<p class="brand-copy">当前筛选下暂无用户汇总。</p>`;
  const researchColumns = researchView
    ? `<th>Accuracy</th><th>AUC</th><th>NPV</th><th>PPV</th><th>Sensitivity</th><th>Specificity</th><th>不确定</th>`
    : `<th>完成度</th><th>进行中已答</th>`;
  return `
    <div class="summary-block">
      <div class="panel-head summary-head">
        <div><p class="eyebrow">当前筛选汇总</p><h3>${researchView ? "研究指标" : "按用户查看"}</h3></div>
      </div>
      <table class="history-table summary-table">
        <thead><tr><th>用户</th>${researchColumns}</tr></thead>
        <tbody>${list.map((user) => `
          <tr>
            <td>${escapeHtml(user.username)}${user.display_name ? `<span class="history-subtext">${escapeHtml(user.display_name)}</span>` : ""}${user.work_hospital ? `<span class="history-subtext">${escapeHtml(user.work_hospital)}</span>` : ""}${user.physician_title ? `<span class="history-subtext">${escapeHtml(user.physician_title)}</span>` : ""}${user.career_stage ? `<span class="history-subtext">${escapeHtml(formatCareerLabel(user))}</span>` : ""}</td>
            ${researchView
              ? `<td>${formatAgreement(user)}</td><td>${formatAuc(user.auc)}</td><td>${formatPercent(user.npv)}</td><td>${formatPercent(user.ppv)}</td><td>${formatPercent(user.sensitivity)}</td><td>${formatPercent(user.specificity)}</td><td>${user.uncertain || 0}</td>`
              : `<td>${user.submitted_answered || 0} 题</td><td>${user.in_progress_answered || 0} 题</td>`}
          </tr>
        `).join("")}</tbody>
      </table>
    </div>`;
}

let me = null;

async function ensureAdmin() {
  me = await requireLoggedInWithProfile();
  if (!me) return false;
  if (me.role !== "admin") {
    document.querySelector("main").innerHTML = `<section class="panel"><h2>权限不足</h2><p class="brand-copy">仅管理员可访问。</p></section>`;
    return false;
  }
  return true;
}

function bindTabs() {
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const target = btn.dataset.tab;
      document.querySelectorAll(".tab-pane").forEach((p) => p.classList.toggle("hidden", p.dataset.pane !== target));
      if (target === "users") loadUsers();
      if (target === "attempts") loadAttempts();
    });
  });
}

function bindViewToggles() {
  document.querySelectorAll(".admin-view-toggle [data-admin-view]").forEach((button) => {
    button.addEventListener("click", () => {
      const target = button.dataset.viewTarget;
      const view = button.dataset.adminView;
      if (!target || !view || !(target in adminViews)) return;
      adminViews[target] = view;
      button.closest(".admin-view-toggle")?.querySelectorAll("[data-admin-view]").forEach((item) => {
        item.classList.toggle("active", item === button);
      });
      if (target === "users") loadUsers();
      if (target === "attempts") loadAttempts();
    });
  });
}

async function loadUsers() {
  const root = $("users-root");
  try {
    const list = await apiGet("/api/admin/users");
    const researchView = adminViews.users === RESEARCH_VIEW;
    const tableHead = researchView
      ? "<th>ID</th><th>用户</th><th>角色 / 状态</th><th>核心指标</th><th>诊断指标</th><th>提交数据</th><th></th>"
      : "<th>ID</th><th>用户</th><th>角色 / 状态</th><th>完成度</th><th>关键表现</th><th>注册</th><th></th>";
    root.innerHTML = `
      <table class="history-table">
        <thead><tr>${tableHead}</tr></thead>
        <tbody>${list.map((user) => `
          <tr>
            <td>${user.id}</td>
            <td>${escapeHtml(user.username)}${user.display_name ? `<span class="history-subtext">${escapeHtml(user.display_name)}</span>` : ""}${user.work_hospital ? `<span class="history-subtext">${escapeHtml(user.work_hospital)}</span>` : ""}${user.physician_title ? `<span class="history-subtext">${escapeHtml(user.physician_title)}</span>` : ""}${user.career_stage ? `<span class="history-subtext">${escapeHtml(formatCareerLabel(user))}</span>` : ""}</td>
            <td><span class="chip">${ROLE_LABELS[user.role] || user.role}</span><span class="history-subtext">${user.is_active ? "启用" : "停用"}</span></td>
            ${researchView
              ? `<td>${renderUserCoreMetrics(user)}</td><td>${renderUserDiagnosticMetrics(user)}</td><td>${renderUserProgress(user)}</td>`
              : `<td>${renderUserProgress(user)}</td><td>${renderMetricLines([["AUC", formatAuc(user.auc)], ["Accuracy", formatAgreement(user)]])}</td><td>${fmt(user.created_at)}</td>`}
            <td><button class="btn" data-edit="${user.id}">编辑</button></td>
          </tr>
        `).join("")}</tbody>
      </table>`;
    root.querySelectorAll("button[data-edit]").forEach((button) => {
      button.addEventListener("click", () => openUserModal(list.find((item) => item.id === Number(button.dataset.edit))));
    });
  } catch (e) {
    root.innerHTML = `<p class="feedback" data-kind="error">${escapeHtml(e.message)}</p>`;
  }
}

function openUserModal(user) {
  $("modal-title").textContent = user.username;
  $("m-id").value = user.id;
  $("m-display").value = user.display_name || "";
  $("m-hospital").value = user.work_hospital || "";
  $("m-title").value = user.physician_title || "";
  fillCareerFields(user, $("m-career"), $("m-career-other"), $("m-career-other-wrap"));
  $("m-license-years").value = user.license_years ?? "";
  $("m-role").value = user.role;
  $("m-active").checked = !!user.is_active;
  $("m-password").value = "";
  $("modal-feedback").textContent = "";
  $("user-modal").classList.remove("hidden");
}

function bindUserModal() {
  $("modal-close").addEventListener("click", () => $("user-modal").classList.add("hidden"));
  $("user-modal").addEventListener("click", (e) => {
    if (e.target.id === "user-modal") $("user-modal").classList.add("hidden");
  });
  $("m-delete").addEventListener("click", async () => {
    const id = Number($("m-id").value);
    const username = $("modal-title").textContent;
    if (!confirm(`确认删除用户「${username}」？\n此操作不可撤销，将同时删除该用户的全部答题记录。`)) return;
    try {
      await apiDelete(`/api/admin/users/${id}`);
      $("user-modal").classList.add("hidden");
      await loadUsers();
    } catch (err) {
      $("modal-feedback").dataset.kind = "error";
      $("modal-feedback").textContent = err.message;
    }
  });
  $("user-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = Number($("m-id").value);
    const payload = {
      role: $("m-role").value,
      is_active: $("m-active").checked ? 1 : 0,
      display_name: $("m-display").value || null,
      work_hospital: $("m-hospital").value || null,
      physician_title: $("m-title").value || null,
      career_stage: $("m-career").value || null,
      career_stage_other: $("m-career").value === "other" ? ($("m-career-other").value || null) : null,
    };
    const licenseRaw = $("m-license-years").value.trim();
    payload.license_years = licenseRaw === "" ? null : Number(licenseRaw);
    const pw = $("m-password").value;
    if (pw) {
      if (pw.length < 6) { $("modal-feedback").textContent = "密码至少 6 位"; return; }
      payload.new_password = pw;
    }
    try {
      await apiPatch(`/api/admin/users/${id}`, payload);
      $("modal-feedback").dataset.kind = "success";
      $("modal-feedback").textContent = "已保存";
      await loadUsers();
      setTimeout(() => $("user-modal").classList.add("hidden"), 600);
    } catch (err) {
      $("modal-feedback").dataset.kind = "error";
      $("modal-feedback").textContent = err.message;
    }
  });
}

async function loadAttempts() {
  const params = new URLSearchParams();
  const tc = $("f-task").value.trim();
  const uid = $("f-user").value.trim();
  const st = $("f-status").value;
  if (tc) params.set("task_code", tc);
  if (uid) params.set("user_id", uid);
  if (st) params.set("status", st);
  const q = params.toString();
  const summaryRoot = $("attempts-summary-root");
  const root = $("attempts-root");
  try {
    const [summaryList, list] = await Promise.all([
      apiGet("/api/admin/attempts/user-summaries" + (q ? "?" + q : "")),
      apiGet("/api/admin/attempts" + (q ? "?" + q : "")),
    ]);
    const researchView = adminViews.attempts === RESEARCH_VIEW;
    summaryRoot.innerHTML = renderFeedbackSummaryBanner(list)
      + renderAttemptSummaryTable(summaryList, researchView);
    if (!list.length) { root.innerHTML = `<p class="brand-copy">无结果</p>`; return; }
    const tableHead = researchView
      ? "<th>ID</th><th>用户</th><th>研究任务</th><th>状态</th><th>图像反馈</th><th>提交尝试</th><th>Accuracy</th><th>AUC</th><th>开始</th><th>提交</th><th></th>"
      : "<th>ID</th><th>用户</th><th>研究任务</th><th>状态</th><th>图像反馈</th><th>完成度</th><th>开始</th><th>提交</th><th></th>";
    root.innerHTML = `
      <table class="history-table">
        <thead><tr>${tableHead}</tr></thead>
        <tbody>${list.map((attempt) => `
          <tr>
            <td>${attempt.id}</td>
            <td>${escapeHtml(attempt.username)}${attempt.display_name ? ` (${escapeHtml(attempt.display_name)})` : ""}</td>
            <td>${escapeHtml(attempt.task_name)} <code>${escapeHtml(attempt.task_code)}</code><span class="history-subtext">批次 ${(attempt.batch_index || 0) + 1}</span></td>
            <td><span class="chip ${attempt.status === "submitted" ? "chip-success" : "chip-muted"}">${STATUS_LABELS[attempt.status] || attempt.status}</span></td>
            <td>${escapeHtml(renderAttemptFeedback(attempt))}</td>
            ${researchView
              ? `<td>${escapeHtml(formatSubmitAttempts(attempt))}</td><td>${renderAttemptAgreement(attempt)}</td><td>${formatAuc(attempt.auc)}</td>`
              : `<td>${renderAttemptAgreement(attempt)}</td>`}
            <td>${fmt(attempt.started_at)}</td>
            <td>${fmt(attempt.submitted_at)}</td>
            <td><button class="btn" type="button" data-attempt-detail="${attempt.id}">查看</button></td>
          </tr>
        `).join("")}</tbody>
      </table>`;
    bindAttemptDetailButtons(root);
  } catch (e) {
    summaryRoot.innerHTML = "";
    root.innerHTML = `<p class="feedback" data-kind="error">${escapeHtml(e.message)}</p>`;
  }
}

function bindFilter() {
  $("attempt-filter").addEventListener("submit", (e) => { e.preventDefault(); loadAttempts(); });
  $("reset-filter").addEventListener("click", () => {
    $("f-task").value = ""; $("f-user").value = ""; $("f-status").value = "";
    loadAttempts();
  });
}

(async function init() {
  if (!(await ensureAdmin())) return;
  bindCareerStageField({
    stageId: "m-career",
    otherWrapId: "m-career-other-wrap",
    otherInputId: "m-career-other",
  });
  bindTabs();
  bindViewToggles();
  bindUserModal();
  bindFilter();
  await loadUsers();
})();

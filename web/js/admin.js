// 平台管理：账号管理 + 按人/按批次判读记录分析与趋势图 + 数据导出
import { apiDelete, apiGet, apiPatch } from "./api.js";
import { bindAttemptDetailButtons, formatAuc, formatSubmitAttempts } from "./admin_attempt_detail.js?v=20261128a";
import {
  bindChartInteractions,
  renderCohortCharts,
  renderUserDetailCharts,
  renderUserSparkline,
} from "./admin_charts.js?v=20261128a";
import { MODE_LABELS } from "./ai_panel.js?v=20261128a";
import { bindCareerStageField, formatCareerLabel, fillCareerFields } from "./career.js";
import { requireLoggedInWithProfile } from "./profile.js";
import { applyTeachingSiteChrome } from "./site_brand.js";

const $ = (id) => document.getElementById(id);

const ROLE_LABELS = { admin: "管理员", author: "任务管理员", doctor: "判读者" };
const STATUS_LABELS = { in_progress: "进行中", submitted: "已提交" };
const TRIAL_ARM_LABELS = {
  g1_ai0: "第一组 · 无AI",
  g2_ai100: "第二组 · 100题AI",
  g3_ai300: "第三组 · 300题AI",
  g4_ai500: "第四组 · 500题AI",
};
const adminViews = { users: "management", attempts: "management" };
const RESEARCH_VIEW = "research";
const RESEARCH_VIEW_CLASS = "research-view";

let activeTab = "users";
let groupMode = "by-user"; // "by-user" | "flat"
const expandedUsers = new Set();
let isTeachingSite = false;
let usersById = new Map();
let lastSummaryList = [];
let lastAttemptList = [];
let pendingUrlTask = "";

function trialArmChip(arm) {
  if (!arm) return "";
  const label = TRIAL_ARM_LABELS[arm] || arm;
  const cls = arm === "g1_ai0" ? "chip chip-muted" : "chip chip-ai";
  return `<span class="${cls}">${escapeHtml(label)}</span>`;
}

function syncUrlState() {
  const params = new URLSearchParams();
  if (activeTab && activeTab !== "users") params.set("tab", activeTab);
  if (adminViews.users === RESEARCH_VIEW) params.set("uview", RESEARCH_VIEW);
  if (adminViews.attempts === RESEARCH_VIEW) params.set("aview", RESEARCH_VIEW);
  if (groupMode !== "by-user") params.set("group", groupMode);

  const taskVal = $("f-task")?.value?.trim() || pendingUrlTask || "";
  const queryVal = $("f-query")?.value?.trim() || "";
  const statusVal = $("f-status")?.value || "";
  const armVal = $("f-arm")?.value || "";
  if (taskVal) params.set("task", taskVal);
  if (queryVal) params.set("q", queryVal);
  if (statusVal) params.set("status", statusVal);
  if (armVal) params.set("arm", armVal);
  if (expandedUsers.size > 0) {
    params.set("expand", [...expandedUsers].sort((a, b) => a - b).join(","));
  }
  const qs = params.toString();
  const nextUrl = `${window.location.pathname}${qs ? `?${qs}` : ""}`;
  window.history.replaceState(null, "", nextUrl);
}

function restoreUrlState() {
  const params = new URLSearchParams(window.location.search);
  const tab = params.get("tab");
  if (tab === "users" || tab === "attempts" || tab === "exports") {
    activeTab = tab;
  }
  if (params.get("uview") === RESEARCH_VIEW) adminViews.users = RESEARCH_VIEW;
  if (params.get("aview") === RESEARCH_VIEW) adminViews.attempts = RESEARCH_VIEW;
  if (params.get("group") === "flat") groupMode = "flat";

  pendingUrlTask = params.get("task") || "";
  if ($("f-query")) $("f-query").value = params.get("q") || "";
  if ($("f-status")) $("f-status").value = params.get("status") || "";
  if ($("f-arm")) $("f-arm").value = params.get("arm") || "";

  const expandRaw = params.get("expand") || "";
  expandRaw.split(",").forEach((part) => {
    const uid = Number(part.trim());
    if (Number.isInteger(uid) && uid > 0) expandedUsers.add(uid);
  });

  document.querySelectorAll(".tab[data-tab]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === activeTab);
  });
  document.querySelectorAll(".tab-pane").forEach((pane) => {
    pane.classList.toggle("hidden", pane.dataset.pane !== activeTab);
  });
  document.querySelectorAll(".admin-view-toggle [data-admin-view]").forEach((btn) => {
    const target = btn.dataset.viewTarget;
    if (target && target in adminViews) {
      btn.classList.toggle("active", btn.dataset.adminView === adminViews[target]);
    }
  });
  document.querySelectorAll("#attempts-group-toggle [data-group-mode]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.groupMode === groupMode);
  });
}

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

function fmt(d) { return d ? new Date(d).toLocaleString("zh-CN", { hour12: false }) : "-"; }
function formatPercent(value) { return typeof value === "number" ? `${(value * 100).toFixed(1)}%` : "-"; }
function formatSeconds(value) {
  return typeof value === "number" && Number.isFinite(value) ? `${value.toFixed(1)}s` : "-";
}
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
  const preHint = typeof attempt.pre_ai_accuracy === "number"
    ? `<span class="history-subtext">首答 ${formatPercent(attempt.pre_ai_accuracy)} → 定稿 ${formatPercent(attempt.score)}</span>`
    : `<span class="history-subtext">已答 ${attempt.answered}/${attempt.total || 0}</span>`;
  return `${attempt.correct}/${attempt.answered} (${formatPercent(attempt.score)})${preHint}`;
}
function renderAttemptAiShift(attempt) {
  if (!attempt.mode || attempt.mode === "independent") return "-";
  const w2r = attempt.ai_wrong_to_right || 0;
  const r2w = attempt.ai_right_to_wrong || 0;
  const changed = attempt.ai_changed_count || 0;
  if (!changed && !w2r && !r2w) return "无改判";
  return `<span class="shift-pill is-good">+${w2r}</span> <span class="shift-pill is-bad">-${r2w}</span><span class="history-subtext">改判 ${changed}</span>`;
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
    : `<th>完成度</th><th>进行中已答</th><th>Accuracy / AUC</th>`;
  return `
    <div class="summary-block">
      <div class="panel-head summary-head">
        <div><p class="eyebrow">当前筛选汇总</p><h3>${researchView ? "研究指标" : "队列整体表现"}</h3></div>
      </div>
      <table class="history-table summary-table">
        <thead><tr><th>用户</th>${researchColumns}</tr></thead>
        <tbody>${list.map((user) => `
          <tr>
            <td>${escapeHtml(user.username)}${user.display_name ? `<span class="history-subtext">${escapeHtml(user.display_name)}</span>` : ""}${user.work_hospital ? `<span class="history-subtext">${escapeHtml(user.work_hospital)}</span>` : ""}${user.physician_title ? `<span class="history-subtext">${escapeHtml(user.physician_title)}</span>` : ""}${user.career_stage ? `<span class="history-subtext">${escapeHtml(formatCareerLabel(user))}</span>` : ""}</td>
            ${researchView
              ? `<td>${formatAgreement(user)}</td><td>${formatAuc(user.auc)}</td><td>${formatPercent(user.npv)}</td><td>${formatPercent(user.ppv)}</td><td>${formatPercent(user.sensitivity)}</td><td>${formatPercent(user.specificity)}</td><td>${user.uncertain || 0}</td>`
              : `<td>${user.submitted_answered || 0} 题</td><td>${user.in_progress_answered || 0} 题</td><td>${formatAgreement(user)} · AUC ${formatAuc(user.auc)}</td>`}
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
  document.querySelectorAll(".tab[data-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab[data-tab]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const target = btn.dataset.tab;
      activeTab = target;
      document.querySelectorAll(".tab-pane").forEach((p) => p.classList.toggle("hidden", p.dataset.pane !== target));
      syncUrlState();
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
      syncUrlState();
      if (target === "users") loadUsers();
      if (target === "attempts") renderAttemptsSection();
    });
  });

  document.querySelectorAll("#attempts-group-toggle [data-group-mode]").forEach((button) => {
    button.addEventListener("click", () => {
      const mode = button.dataset.groupMode;
      if (!mode || mode === groupMode) return;
      groupMode = mode;
      button.closest("#attempts-group-toggle")?.querySelectorAll("[data-group-mode]").forEach((item) => {
        item.classList.toggle("active", item === button);
      });
      syncUrlState();
      renderAttemptsSection();
    });
  });
}

function renderUserSurveyCell(user) {
  if (user.role !== "doctor") return `<span class="history-subtext">-</span>`;
  const baseChip = user.baseline_completed
    ? `<span class="chip chip-success">基线已填</span>`
    : `<span class="chip chip-muted">基线未填</span>`;
  const postText = user.post_training_completed ? "500题后测：已填" : "500题后测：未填";
  return `${baseChip}<span class="history-subtext">${postText}</span>`;
}

async function loadUsers() {
  const root = $("users-root");
  try {
    const list = await apiGet("/api/admin/users");
    usersById = new Map(list.map((u) => [u.id, u]));
    const researchView = adminViews.users === RESEARCH_VIEW;
    const surveyTh = isTeachingSite ? "<th>基线表 / 后测</th>" : "";
    const tableHead = researchView
      ? `<th>ID</th><th>用户</th><th>角色 / 状态</th>${surveyTh}<th>核心指标</th><th>诊断指标</th><th>提交数据</th><th></th>`
      : `<th>ID</th><th>用户</th><th>角色 / 状态</th>${surveyTh}<th>完成度</th><th>关键表现</th><th>注册</th><th></th>`;
    root.innerHTML = `
      <table class="history-table">
        <thead><tr>${tableHead}</tr></thead>
        <tbody>${list.map((user) => `
          <tr>
            <td>${user.id}</td>
            <td>${escapeHtml(user.username)}${user.display_name ? `<span class="history-subtext">${escapeHtml(user.display_name)}</span>` : ""}${user.work_hospital ? `<span class="history-subtext">${escapeHtml(user.work_hospital)}</span>` : ""}${user.physician_title ? `<span class="history-subtext">${escapeHtml(user.physician_title)}</span>` : ""}${user.career_stage ? `<span class="history-subtext">${escapeHtml(formatCareerLabel(user))}</span>` : ""}</td>
            <td><span class="chip">${ROLE_LABELS[user.role] || user.role}</span>${trialArmChip(user.trial_arm)}<span class="history-subtext">${user.is_active ? "启用" : "停用"}</span></td>
            ${isTeachingSite ? `<td>${renderUserSurveyCell(user)}</td>` : ""}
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
  if ($("m-trial-arm")) $("m-trial-arm").value = user.trial_arm || "";
  const assignedLearner = isTeachingSite && user.role === "doctor" && !!user.trial_arm;
  $("m-role").disabled = assignedLearner;
  $("m-delete").disabled = assignedLearner;
  $("m-delete").title = assignedLearner ? "已分组学员可停用，不可删除" : "";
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

function renderBatchTableRows(attempts, researchView, { showUserCol = true } = {}) {
  const hasAiMode = attempts.some((a) => a.mode && a.mode !== "independent");
  const tableHead = researchView
    ? `${showUserCol ? "<th>用户</th>" : ""}<th>任务 / 批次</th><th>状态</th><th>图像反馈</th><th>提交尝试</th><th>Accuracy</th><th>AUC</th>${hasAiMode ? "<th>AI 改判</th>" : ""}<th>单题耗时</th><th>开始 / 提交</th><th></th>`
    : `${showUserCol ? "<th>用户</th>" : ""}<th>任务 / 批次</th><th>状态</th><th>图像反馈</th><th>完成度</th><th>AUC</th>${hasAiMode ? "<th>AI 改判</th>" : ""}<th>单题耗时</th><th>开始 / 提交</th><th></th>`;

  const rowsHtml = attempts.map((attempt) => `
    <tr>
      ${showUserCol ? `<td><strong>#${attempt.id}</strong> ${escapeHtml(attempt.username)}${attempt.display_name ? `<span class="history-subtext">${escapeHtml(attempt.display_name)}</span>` : ""}</td>` : ""}
      <td>
        <strong>第 ${(attempt.batch_index || 0) + 1} 批</strong>
        <span class="history-subtext">${escapeHtml(attempt.task_name)} · <code>${escapeHtml(attempt.task_code)}</code>${attempt.mode && attempt.mode !== "independent" ? ` · ${escapeHtml(MODE_LABELS[attempt.mode] || attempt.mode)}` : ""}</span>
      </td>
      <td><span class="chip ${attempt.status === "submitted" ? "chip-success" : "chip-muted"}">${STATUS_LABELS[attempt.status] || attempt.status}</span></td>
      <td>${escapeHtml(renderAttemptFeedback(attempt))}</td>
      ${researchView
        ? `<td>${escapeHtml(formatSubmitAttempts(attempt))}</td><td>${renderAttemptAgreement(attempt)}</td><td>${formatAuc(attempt.auc)}</td>`
        : `<td>${renderAttemptAgreement(attempt)}</td><td>${formatAuc(attempt.auc)}</td>`}
      ${hasAiMode ? `<td>${renderAttemptAiShift(attempt)}</td>` : ""}
      <td>${formatSeconds(attempt.avg_time_seconds)}</td>
      <td>${fmt(attempt.started_at)}<span class="history-subtext">${attempt.submitted_at ? `交 ${fmt(attempt.submitted_at)}` : "未提交"}</span></td>
      <td><button class="btn" type="button" data-attempt-detail="${attempt.id}">查看</button></td>
    </tr>
  `).join("");

  return `
    <div class="table-scroll">
      <table class="history-table">
        <thead><tr>${tableHead}</tr></thead>
        <tbody>${rowsHtml}</tbody>
      </table>
    </div>`;
}

function renderPersonGroupedList(summaryList, attemptList, researchView) {
  if (!attemptList.length) return `<p class="brand-copy">当前筛选条件下无判读记录。</p>`;

  const attemptsByUser = new Map();
  for (const a of attemptList) {
    if (!attemptsByUser.has(a.user_id)) attemptsByUser.set(a.user_id, []);
    attemptsByUser.get(a.user_id).push(a);
  }
  const summaryByUser = new Map(summaryList.map((u) => [u.user_id, u]));

  const userIds = [...attemptsByUser.keys()].sort((uidA, uidB) => {
    const aDone = (summaryByUser.get(uidA)?.submitted_answered || 0) + (summaryByUser.get(uidA)?.in_progress_answered || 0);
    const bDone = (summaryByUser.get(uidB)?.submitted_answered || 0) + (summaryByUser.get(uidB)?.in_progress_answered || 0);
    return bDone - aDone || uidA - uidB;
  });

  // 默认如果只有 1 位受试者，自动展开，省去多点一次
  if (userIds.length === 1 && expandedUsers.size === 0) {
    expandedUsers.add(userIds[0]);
  }

  const cardsHtml = userIds.map((uid) => {
    const userAttempts = [...attemptsByUser.get(uid)].sort(
      (a, b) => a.task_code.localeCompare(b.task_code) || (a.batch_index || 0) - (b.batch_index || 0),
    );
    const u = summaryByUser.get(uid) || {
      user_id: uid,
      username: userAttempts[0]?.username || `user_${uid}`,
      display_name: userAttempts[0]?.display_name || "",
      submitted_attempts: userAttempts.filter((a) => a.status === "submitted").length,
      in_progress_attempts: userAttempts.filter((a) => a.status !== "submitted").length,
      submitted_answered: 0,
      in_progress_answered: 0,
      answered: 0,
      correct: 0,
      total: 0,
    };
    const isExpanded = expandedUsers.has(uid);
    const totalAnswered = (u.submitted_answered || 0) + (u.in_progress_answered || 0);
    const totalPool = Math.max(totalAnswered, u.total || 0);
    const pct = totalPool ? Math.min(100, Math.round((totalAnswered / totalPool) * 100)) : 0;
    const subTags = [
      u.work_hospital,
      u.physician_title,
      u.career_stage ? formatCareerLabel(u) : "",
    ].filter(Boolean).map(escapeHtml).join(" · ");

    const hasAi = typeof u.pre_ai_accuracy === "number";
    const accDiff = hasAi && typeof u.accuracy === "number"
      ? ((u.accuracy - u.pre_ai_accuracy) * 100).toFixed(1)
      : null;

    const metricsCells = researchView
      ? `
        <div class="person-metric"><span>Accuracy</span><strong>${formatAgreement(u)}</strong></div>
        <div class="person-metric"><span>AUC</span><strong>${formatAuc(u.auc)}</strong></div>
        <div class="person-metric"><span>Sens / Spec</span><strong>${formatPercent(u.sensitivity)} / ${formatPercent(u.specificity)}</strong></div>
        <div class="person-metric"><span>PPV / NPV</span><strong>${formatPercent(u.ppv)} / ${formatPercent(u.npv)}</strong></div>`
      : `
        <div class="person-metric"><span>已答 / 总题</span><strong>${totalAnswered} / ${totalPool} (${pct}%)</strong></div>
        <div class="person-metric"><span>准确率</span><strong>${formatPercent(u.accuracy)}${accDiff !== null ? `<small class="delta-tag ${Number(accDiff) >= 0 ? "is-up" : "is-down"}">首答 ${formatPercent(u.pre_ai_accuracy)} (${Number(accDiff) >= 0 ? "+" : ""}${accDiff}%)</small>` : ""}</strong></div>
        <div class="person-metric"><span>总体 AUC</span><strong>${formatAuc(u.auc)}</strong></div>
        <div class="person-metric"><span>平均耗时</span><strong>${formatSeconds(u.avg_time_seconds)}</strong></div>`;

    return `
      <article class="person-attempt-card ${isExpanded ? "is-open" : ""}" id="person-card-${uid}" data-user-card="${uid}">
        <div class="person-card-head">
          <div class="person-identity">
            <div class="person-name-row">
              <h3>${escapeHtml(u.display_name || u.username)}</h3>
              <span class="chip chip-muted">@${escapeHtml(u.username)}</span>
              ${trialArmChip(u.trial_arm ?? usersById.get(uid)?.trial_arm)}
              <span class="chip ${u.in_progress_attempts ? "" : "chip-success"}">已交 ${u.submitted_attempts || 0} 批 · 进行中 ${u.in_progress_attempts || 0} 批</span>
              ${(u.ai_wrong_to_right || u.ai_right_to_wrong) ? `<span class="chip chip-ai">AI 带对 +${u.ai_wrong_to_right || 0} / 带错 -${u.ai_right_to_wrong || 0}</span>` : ""}
            </div>
            ${subTags ? `<p class="person-submeta">${subTags}</p>` : ""}
            <div class="person-progress-row">
              <div class="progress-bar"><div class="progress-fill" style="width:${pct}%"></div></div>
              <span>${totalAnswered} 题已判读</span>
            </div>
          </div>

          <div class="person-metrics-strip">
            ${metricsCells}
          </div>

          <div class="person-spark-col">
            <span class="spark-label">批次走势</span>
            ${renderUserSparkline(userAttempts)}
          </div>

          <button type="button" class="btn ${isExpanded ? "btn-primary" : ""}" data-toggle-user="${uid}" aria-expanded="${isExpanded}">
            ${isExpanded ? `收起 (${userAttempts.length} 批)` : `展开批次 (${userAttempts.length})`}
          </button>
        </div>

        ${isExpanded ? `
          <div class="person-card-body">
            ${renderUserDetailCharts(u, userAttempts)}
            <div class="person-batches-head">
              <h4>该受试者各批次明细（共 ${userAttempts.length} 批，按批次序次排列）</h4>
              <span class="brand-copy">点击任意批次右侧「查看」可展开单题 AUC 走线与原图对照</span>
            </div>
            ${renderBatchTableRows(userAttempts, researchView, { showUserCol: false })}
          </div>` : ""}
      </article>`;
  }).join("");

  return `
    <div class="person-list-toolbar">
      <span class="brand-copy">共 <strong>${userIds.length}</strong> 位作答人员 · <strong>${attemptList.length}</strong> 条批次记录（按作答量降序，点开个人查看批次与走势）</span>
      <div class="actions">
        <button type="button" class="btn" id="expand-all-users">全部展开</button>
        <button type="button" class="btn" id="collapse-all-users">全部收起</button>
      </div>
    </div>
    <div class="person-attempts-list">${cardsHtml}</div>`;
}

function renderAttemptsSection() {
  const chartsRoot = $("attempts-charts-root");
  const summaryRoot = $("attempts-summary-root");
  const root = $("attempts-root");
  const researchView = adminViews.attempts === RESEARCH_VIEW;
  const attemptsPane = document.querySelector('[data-pane="attempts"]');
  attemptsPane?.classList.toggle(RESEARCH_VIEW_CLASS, researchView);

  if (chartsRoot) {
    chartsRoot.innerHTML = renderCohortCharts(lastSummaryList, lastAttemptList);
    bindChartInteractions(chartsRoot);
    chartsRoot.querySelectorAll("[data-jump-user]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const uid = Number(btn.dataset.jumpUser);
        if (!uid) return;
        if (groupMode !== "by-user") {
          groupMode = "by-user";
          document.querySelectorAll("#attempts-group-toggle [data-group-mode]").forEach((item) => {
            item.classList.toggle("active", item.dataset.groupMode === "by-user");
          });
        }
        expandedUsers.add(uid);
        syncUrlState();
        renderAttemptsSection();
        document.getElementById(`person-card-${uid}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
      });
    });
  }

  summaryRoot.innerHTML = renderFeedbackSummaryBanner(lastAttemptList)
    + (groupMode === "flat" ? renderAttemptSummaryTable(lastSummaryList, researchView) : "");

  if (!lastAttemptList.length) {
    root.innerHTML = `<p class="brand-copy">无结果</p>`;
    return;
  }

  if (groupMode === "by-user") {
    root.innerHTML = renderPersonGroupedList(lastSummaryList, lastAttemptList, researchView);
    root.querySelectorAll("[data-toggle-user]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const uid = Number(btn.dataset.toggleUser);
        if (expandedUsers.has(uid)) expandedUsers.delete(uid);
        else expandedUsers.add(uid);
        syncUrlState();
        renderAttemptsSection();
      });
    });
    $("expand-all-users")?.addEventListener("click", () => {
      lastAttemptList.forEach((a) => expandedUsers.add(a.user_id));
      syncUrlState();
      renderAttemptsSection();
    });
    $("collapse-all-users")?.addEventListener("click", () => {
      expandedUsers.clear();
      syncUrlState();
      renderAttemptsSection();
    });
    bindChartInteractions(root);
  } else {
    root.innerHTML = renderBatchTableRows(lastAttemptList, researchView, { showUserCol: true });
  }

  bindAttemptDetailButtons(root);
}

function applyClientFilters(summaryList, attemptList) {
  const q = ($("f-query")?.value || "").trim().toLowerCase();
  const armFilter = $("f-arm")?.value || "";
  if (!q && !armFilter) return { summaryList, attemptList };

  const summaryById = new Map((summaryList || []).map((u) => [u.user_id, u]));
  const matchesUser = (uid, fallbackUsername, fallbackDisplayName) => {
    const info = summaryById.get(uid) || usersById.get(uid) || {};
    const arm = info.trial_arm ?? usersById.get(uid)?.trial_arm ?? "";
    if (armFilter === "__none__" && arm) return false;
    if (armFilter && armFilter !== "__none__" && arm !== armFilter) return false;
    if (!q) return true;
    if (String(uid) === q) return true;
    const hay = [
      info.username ?? fallbackUsername ?? "",
      info.display_name ?? fallbackDisplayName ?? "",
      info.work_hospital ?? "",
      info.physician_title ?? "",
    ].join(" ").toLowerCase();
    return hay.includes(q);
  };

  const filteredSummaries = (summaryList || []).filter((u) =>
    matchesUser(u.user_id, u.username, u.display_name),
  );
  const filteredAttempts = (attemptList || []).filter((a) =>
    matchesUser(a.user_id, a.username, a.display_name),
  );
  return { summaryList: filteredSummaries, attemptList: filteredAttempts };
}

async function populateTaskFilter() {
  const select = $("f-task");
  if (!select) return;
  try {
    const tasks = await apiGet("/api/tasks");
    const desired = pendingUrlTask || select.value || "";
    const opts = [`<option value="">全部任务</option>`];
    const seen = new Set([""]);
    for (const task of tasks || []) {
      seen.add(task.code);
      opts.push(`<option value="${escapeHtml(task.code)}">${escapeHtml(task.name)} (${escapeHtml(task.code)})</option>`);
    }
    if (desired && !seen.has(desired)) {
      opts.push(`<option value="${escapeHtml(desired)}">${escapeHtml(desired)}</option>`);
    }
    select.innerHTML = opts.join("");
    select.value = desired;
    pendingUrlTask = "";
  } catch {
    // 若任务列表暂时失败，保留“全部任务”兜底
  }
}

async function loadAttempts() {
  const params = new URLSearchParams();
  const tc = $("f-task")?.value?.trim() || "";
  const qRaw = ($("f-query")?.value || "").trim();
  const st = $("f-status")?.value || "";
  if (tc) params.set("task_code", tc);
  if (/^\d+$/.test(qRaw)) params.set("user_id", qRaw);
  if (st) params.set("status", st);
  const q = params.toString();
  syncUrlState();
  const chartsRoot = $("attempts-charts-root");
  const summaryRoot = $("attempts-summary-root");
  const root = $("attempts-root");
  try {
    const requests = [
      apiGet("/api/admin/attempts/user-summaries" + (q ? "?" + q : "")),
      apiGet("/api/admin/attempts" + (q ? "?" + q : "")),
    ];
    if (!usersById.size) requests.push(apiGet("/api/admin/users"));
    const [summaryList, list, usersList] = await Promise.all(requests);
    if (Array.isArray(usersList)) {
      usersById = new Map(usersList.map((u) => [u.id, u]));
    }
    const filtered = applyClientFilters(summaryList || [], list || []);
    lastSummaryList = filtered.summaryList;
    lastAttemptList = filtered.attemptList;
    renderAttemptsSection();
  } catch (e) {
    if (chartsRoot) chartsRoot.innerHTML = "";
    summaryRoot.innerHTML = "";
    root.innerHTML = `<p class="feedback" data-kind="error">${escapeHtml(e.message)}</p>`;
  }
}

function bindFilter() {
  $("attempt-filter").addEventListener("submit", (e) => { e.preventDefault(); loadAttempts(); });
  $("f-task")?.addEventListener("change", () => loadAttempts());
  $("f-status")?.addEventListener("change", () => loadAttempts());
  $("f-arm")?.addEventListener("change", () => loadAttempts());
  $("reset-filter").addEventListener("click", () => {
    if ($("f-task")) $("f-task").value = "";
    if ($("f-query")) $("f-query").value = "";
    if ($("f-status")) $("f-status").value = "";
    if ($("f-arm")) $("f-arm").value = "";
    loadAttempts();
  });
}

(async function init() {
  isTeachingSite = await applyTeachingSiteChrome({ page: "admin" });
  $("teach-export-callout")?.classList.toggle("hidden", !isTeachingSite);
  $("f-arm-wrap")?.classList.toggle("hidden", !isTeachingSite);
  $("m-trial-arm-wrap")?.classList.toggle("hidden", !isTeachingSite);
  if (!(await ensureAdmin())) return;
  if (isTeachingSite && $("m-arm-capacity")) {
    apiGet("/api/teach/arm-capacity").then(({ per_arm }) => {
      if (Number.isInteger(per_arm)) {
        $("m-arm-capacity").textContent = `，每组上限 ${per_arm} 人`;
      }
    }).catch(() => {
      $("m-arm-capacity").textContent = "，暂时无法读取每组上限";
    });
  }
  bindCareerStageField({
    stageId: "m-career",
    otherWrapId: "m-career-other-wrap",
    otherInputId: "m-career-other",
  });
  restoreUrlState();
  bindTabs();
  bindViewToggles();
  bindUserModal();
  bindFilter();
  await populateTaskFilter();
  syncUrlState();
  if (activeTab === "attempts") {
    await loadAttempts();
  } else if (activeTab === "users") {
    await loadUsers();
  }
})();

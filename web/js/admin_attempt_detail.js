import { apiGet } from "./api.js";
import { createLightbox } from "./lightbox.js?v=20261128a";

let adminLightbox = null;
function getAdminLightbox() {
  if (adminLightbox) return adminLightbox;
  const overlay = document.getElementById("lightbox");
  if (!overlay) return null;
  adminLightbox = createLightbox({
    overlay,
    stage: document.getElementById("lightbox-stage"),
    image: document.getElementById("lightbox-image"),
    closeBtn: document.getElementById("lightbox-close"),
    fitBtn: document.getElementById("fit-btn"),
    actualBtn: document.getElementById("actual-btn"),
    zoomInBtn: document.getElementById("zoom-in-btn"),
    zoomOutBtn: document.getElementById("zoom-out-btn"),
    scaleLabel: document.getElementById("lightbox-scale"),
    captionEl: document.getElementById("lightbox-caption"),
  });
  return adminLightbox;
}

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

function formatPercent(value) {
  return typeof value === "number" ? `${(value * 100).toFixed(1)}%` : "-";
}

export function formatAuc(value) {
  return typeof value === "number" ? value.toFixed(3) : "-";
}

export function formatSubmitAttempts(attempt) {
  const clicks = attempt.submit_click_count || 0;
  const blocked = attempt.blocked_unanswered_count || 0;
  if (!clicks && !blocked && !(attempt.api_success_count || 0)) return "-";
  return `点击 ${clicks} / 拦住 ${blocked}`;
}

function formatMetricCount(value) {
  return typeof value === "number" ? String(value) : "-";
}

function calculateAuc(points) {
  const positives = points.filter((point) => point.truth === 1).map((point) => point.score);
  const negatives = points.filter((point) => point.truth === 0).map((point) => point.score);
  if (!positives.length || !negatives.length) return null;

  let wins = 0;
  positives.forEach((positive) => {
    negatives.forEach((negative) => {
      if (positive > negative) wins += 1;
      if (positive === negative) wins += 0.5;
    });
  });
  return wins / (positives.length * negatives.length);
}

function buildQuestionTrajectories(rows) {
  const sortedRows = [...rows].sort((a, b) => {
    const left = a.batch_position ?? a.order_index ?? 0;
    const right = b.batch_position ?? b.order_index ?? 0;
    return left - right;
  });
  const usablePoints = [];
  let answeredN = 0;
  let correctN = 0;
  return sortedRows.map((row, index) => {
    if (row.answer_text) {
      answeredN += 1;
      if (row.is_correct) correctN += 1;
    }
    if (
      typeof row.truth_binary === "number"
      && typeof row.doctor_malignancy_score === "number"
    ) {
      usablePoints.push({
        truth: row.truth_binary,
        score: row.doctor_malignancy_score,
      });
    }
    const positives = usablePoints.filter((point) => point.truth === 1).length;
    const negatives = usablePoints.filter((point) => point.truth === 0).length;
    return {
      questionNumber: index + 1,
      auc: calculateAuc(usablePoints),
      cumAccuracy: answeredN > 0 ? correctN / answeredN : null,
      timeSpent: Math.max(0, row.time_spent_seconds || 0),
      answeredN,
      positives,
      negatives,
    };
  });
}

const IMAGE_FEEDBACK_LABELS = {
  unclear: "图片不清晰",
  incorrect: "图片有误",
};

function imageFeedbackLabel(value) {
  return IMAGE_FEEDBACK_LABELS[value] || "";
}

function correctnessChip(row) {
  if (!row.answer_text) return `<span class="chip chip-muted">未答</span>`;
  return row.is_correct
    ? `<span class="chip chip-success">正确</span>`
    : `<span class="chip chip-danger">错误</span>`;
}

function renderMetrics(metrics) {
  return `
    <div class="attempt-metrics">
      <div><span>题数</span><strong>${metrics.total}</strong></div>
      <div><span>已答</span><strong>${metrics.answered}</strong></div>
      <div><span>正确</span><strong>${metrics.correct}</strong></div>
      <div><span>正确率</span><strong>${formatPercent(metrics.accuracy)}</strong></div>
      <div><span>AUC</span><strong>${formatAuc(metrics.auc)}</strong></div>
      <div><span>AUC样本</span><strong>${metrics.auc_positive}/${metrics.auc_negative}</strong></div>
      <div><span>图片不清晰</span><strong>${formatMetricCount(metrics.feedback_unclear)}</strong></div>
      <div><span>图片有误</span><strong>${formatMetricCount(metrics.feedback_incorrect)}</strong></div>
    </div>`;
}

function renderAucAndProgressCurves(rows) {
  const curve = buildQuestionTrajectories(rows);
  const aucPoints = curve.filter((point) => typeof point.auc === "number");
  const accPoints = curve.filter((point) => typeof point.cumAccuracy === "number");
  const maxQ = Math.max(...curve.map((p) => p.questionNumber), 1);

  const aucCard = !aucPoints.length
    ? `
      <section class="auc-curve-card">
        <div class="auc-curve-head">
          <h3>实时AUC曲线</h3>
          <span>至少需要 1 个癌样本和 1 个非癌样本</span>
        </div>
        <div class="auc-empty">当前样本不足，暂时无法形成 AUC 曲线。</div>
      </section>`
    : (() => {
      const width = 520;
      const height = 200;
      const padLeft = 42;
      const padRight = 16;
      const padTop = 16;
      const padBottom = 30;
      const plotWidth = width - padLeft - padRight;
      const plotHeight = height - padTop - padBottom;
      const toX = (q) => padLeft + ((q - 1) / Math.max(maxQ - 1, 1)) * plotWidth;
      const toY = (v) => padTop + (1 - v) * plotHeight;
      const path = aucPoints
        .map((pt, idx) => `${idx === 0 ? "M" : "L"} ${toX(pt.questionNumber).toFixed(1)} ${toY(pt.auc).toFixed(1)}`)
        .join(" ");
      const latest = aucPoints.at(-1);
      return `
        <section class="auc-curve-card">
          <div class="auc-curve-head">
            <h3>实时累积 AUC 走线</h3>
            <span>第 ${latest.questionNumber} 题：AUC ${formatAuc(latest.auc)}（${latest.positives}/${latest.negatives}）</span>
          </div>
          <svg class="auc-curve" viewBox="0 0 ${width} ${height}" role="img" aria-label="实时AUC曲线">
            <line x1="${padLeft}" y1="${padTop}" x2="${padLeft}" y2="${height - padBottom}" />
            <line x1="${padLeft}" y1="${height - padBottom}" x2="${width - padRight}" y2="${height - padBottom}" />
            ${[0, 0.25, 0.5, 0.75, 1].map((tick) => `
              <g class="auc-grid">
                <line x1="${padLeft}" y1="${toY(tick)}" x2="${width - padRight}" y2="${toY(tick)}" />
                <text x="6" y="${toY(tick) + 4}">${tick.toFixed(2)}</text>
              </g>
            `).join("")}
            <path class="auc-line" d="${path}" pathLength="1" />
            ${aucPoints.map((pt) => `
              <circle class="auc-point" cx="${toX(pt.questionNumber).toFixed(1)}" cy="${toY(pt.auc).toFixed(1)}" r="3">
                <title>第 ${pt.questionNumber} 题：AUC ${formatAuc(pt.auc)}，样本 ${pt.positives}/${pt.negatives}</title>
              </circle>
            `).join("")}
            <text class="auc-axis-label" x="${width / 2}" y="${height - 6}">题序进度 (1–${maxQ})</text>
          </svg>
        </section>`;
    })();

  const accCard = !accPoints.length
    ? `
      <section class="auc-curve-card">
        <div class="auc-curve-head"><h3>批内累积正确率走线</h3></div>
        <div class="auc-empty">暂无已答题样本。</div>
      </section>`
    : (() => {
      const width = 520;
      const height = 204;
      const padLeft = 44;
      const padRight = 40;
      const padTop = 18;
      const padBottom = 32;
      const plotWidth = width - padLeft - padRight;
      const plotHeight = height - padTop - padBottom;
      const toX = (q) => padLeft + ((q - 1) / Math.max(maxQ - 1, 1)) * plotWidth;
      const toY = (v) => padTop + (1 - v) * plotHeight;
      const maxTime = Math.max(10, ...accPoints.map((pt) => pt.timeSpent || 0));
      const toTimeY = (t) => padTop + (1 - Math.min(1, t / maxTime)) * plotHeight;
      const path = accPoints
        .map((pt, idx) => `${idx === 0 ? "M" : "L"} ${toX(pt.questionNumber).toFixed(1)} ${toY(pt.cumAccuracy).toFixed(1)}`)
        .join(" ");
      const timePath = accPoints
        .map((pt, idx) => `${idx === 0 ? "M" : "L"} ${toX(pt.questionNumber).toFixed(1)} ${toTimeY(pt.timeSpent).toFixed(1)}`)
        .join(" ");
      const latest = accPoints.at(-1);
      return `
        <section class="auc-curve-card">
          <div class="auc-curve-head">
            <h3>批内累积正确率 & 单题耗时走线</h3>
            <span>累积正确率 ${formatPercent(latest.cumAccuracy)} · 最高单题 ${maxTime}s</span>
          </div>
          <svg class="auc-curve auc-curve-secondary" viewBox="0 0 ${width} ${height}" role="img" aria-label="批内累积正确率与耗时曲线">
            <line x1="${padLeft}" y1="${padTop}" x2="${padLeft}" y2="${height - padBottom}" />
            <line x1="${padLeft}" y1="${height - padBottom}" x2="${width - padRight}" y2="${height - padBottom}" />
            ${[0, 0.25, 0.5, 0.75, 1].map((tick) => `
              <g class="auc-grid">
                <line x1="${padLeft}" y1="${toY(tick)}" x2="${width - padRight}" y2="${toY(tick)}" />
                <text x="6" y="${toY(tick) + 4}">${Math.round(tick * 100)}%</text>
                <text x="${width - padRight + 5}" y="${toY(tick) + 4}">${Math.round(tick * maxTime)}s</text>
              </g>
            `).join("")}
            <path class="auc-time-line" d="${timePath}" />
            <path class="auc-line" d="${path}" pathLength="1" />
            ${accPoints.map((pt) => `
              <circle class="auc-point" cx="${toX(pt.questionNumber).toFixed(1)}" cy="${toY(pt.cumAccuracy).toFixed(1)}" r="3">
                <title>第 ${pt.questionNumber} 题：累积正确率 ${formatPercent(pt.cumAccuracy)}，单题耗时 ${pt.timeSpent}s</title>
              </circle>
            `).join("")}
            <text class="auc-axis-label" x="${width / 2}" y="${height - 6}" text-anchor="middle">题序进度 (1–${maxQ}) · 绿线=累积正确率 / 橙线=单题耗时</text>
          </svg>
        </section>`;
    })();

  return `<div class="detail-curves-grid">${aucCard}${accCard}</div>`;
}

function renderDetailRows(rows, hasAiCols) {
  return rows.map((row) => {
    const cap = [
      `第 ${row.batch_position + 1} 题`,
      row.answer_text ? `定稿：${row.answer_text}` : "未答",
      row.ground_truth ? `真值：${row.ground_truth}` : "",
      row.ai_suggested_label ? `AI：${row.ai_suggested_label}` : "",
    ].filter(Boolean).join(" · ");
    return `
      <tr>
        <td>${row.batch_position + 1}</td>
        <td>
          <button type="button" class="attempt-thumb-btn" data-zoom-src="${escapeHtml(row.image_url)}" data-zoom-caption="${escapeHtml(cap)}" title="点击放大查看涂片原图">
            <img class="attempt-thumb" src="${escapeHtml(row.image_url)}" alt="">
          </button>
        </td>
        ${hasAiCols ? `<td>${escapeHtml(row.pre_ai_answer_text || "-")}</td><td>${escapeHtml(row.ai_suggested_label || "-")}</td>` : ""}
        <td>${escapeHtml(row.answer_text || "未答")}</td>
        ${hasAiCols ? `<td class="reason-cell">${escapeHtml(row.ai_disagree_reason || "-")}</td>` : ""}
        <td>${escapeHtml(row.ground_truth)}</td>
        <td>${correctnessChip(row)}</td>
        <td>${formatMetricCount(row.doctor_malignancy_score)}</td>
        <td>${formatMetricCount(row.truth_binary)}</td>
        <td>
          ${escapeHtml(row.source_center || "-")}
          <span class="history-subtext">${escapeHtml(row.source_file_path || "")}</span>
        </td>
        <td>${imageFeedbackLabel(row.image_feedback) ? escapeHtml(imageFeedbackLabel(row.image_feedback)) : "-"}</td>
        <td>
          ${row.time_spent_seconds || 0}s
          ${row.review_flag ? `<span class="history-subtext">需复核</span>` : ""}
        </td>
      </tr>`;
  }).join("");
}

function formatSubmitProgress(stats) {
  if (!stats) return "-";
  const clicks = stats.submit_click_count || 0;
  const blocked = stats.blocked_unanswered_count || 0;
  if (!clicks && !blocked && !(stats.api_success_count || 0)) return "-";
  return `点击 ${clicks} / 拦住 ${blocked}`;
}

const SUBMIT_OUTCOME_LABELS = {
  blocked_unanswered: "未答完被拦",
  modal_opened: "打开确认框",
  confirm_clicked: "确认提交",
  save_failed: "保存失败",
  api_error: "提交接口失败",
  api_success: "提交成功",
  api_incomplete: "接口判定未答完",
  already_submitted: "已提交幂等",
};

const SUBMIT_STAGE_LABELS = {
  review: "点提交",
  confirm: "确认框",
  api: "服务端",
};

function renderSubmitStats(stats) {
  const s = stats || {};
  return `
    <div class="attempt-metrics">
      <div><span>点提交</span><strong>${formatMetricCount(s.submit_click_count || 0)}</strong></div>
      <div><span>未答拦住</span><strong>${formatMetricCount(s.blocked_unanswered_count || 0)}</strong></div>
      <div><span>打开确认</span><strong>${formatMetricCount(s.modal_opened_count || 0)}</strong></div>
      <div><span>确认点击</span><strong>${formatMetricCount(s.confirm_clicked_count || 0)}</strong></div>
      <div><span>提交成功</span><strong>${formatMetricCount(s.api_success_count || 0)}</strong></div>
    </div>`;
}

function renderSubmitEvents(events) {
  if (!Array.isArray(events) || !events.length) {
    return `<p class="brand-copy">暂无提交尝试记录。</p>`;
  }
  return `
    <table class="history-table">
      <thead>
        <tr><th>时间</th><th>阶段</th><th>结果</th><th>已答/未答/总题</th><th>备注</th></tr>
      </thead>
      <tbody>
        ${events.map((event) => `
          <tr>
            <td>${escapeHtml(event.created_at ? new Date(event.created_at).toLocaleString("zh-CN", { hour12: false }) : "-")}</td>
            <td>${escapeHtml(SUBMIT_STAGE_LABELS[event.stage] || event.stage)}</td>
            <td>${escapeHtml(SUBMIT_OUTCOME_LABELS[event.outcome] || event.outcome)}</td>
            <td>${formatMetricCount(event.answered)} / ${formatMetricCount(event.unanswered)} / ${formatMetricCount(event.total)}</td>
            <td>${escapeHtml(event.detail || "-")}</td>
          </tr>
        `).join("")}
      </tbody>
    </table>`;
}

function renderAttemptDetail(detail) {
  const rows = detail.rows || [];
  const hasAiCols = rows.some((r) => Boolean(r.pre_ai_answer_text || r.ai_suggested_label));
  return `
    <div class="attempt-detail">
      ${renderMetrics(detail.metrics)}
      ${renderAucAndProgressCurves(rows)}
      <section class="auc-curve-card">
        <div class="auc-curve-head">
          <h3>提交尝试</h3>
          <span>${formatSubmitProgress(detail.submit_stats)}</span>
        </div>
        ${renderSubmitStats(detail.submit_stats)}
        ${renderSubmitEvents(detail.submit_events)}
      </section>
      <div class="table-scroll">
        <table class="history-table attempt-detail-table">
          <thead>
            <tr>
              <th>题号</th><th>图像</th>
              ${hasAiCols ? "<th>AI 前首答</th><th>AI 建议</th>" : ""}
              <th>${hasAiCols ? "AI 后定稿" : "用户答案"}</th>
              ${hasAiCols ? "<th>不采纳理由</th>" : ""}
              <th>标准答案</th>
              <th>结果</th><th>AUC风险分</th><th>真值(0良/1恶)</th><th>来源</th><th>图像反馈</th><th>用时</th>
            </tr>
          </thead>
          <tbody>${renderDetailRows(rows, hasAiCols)}</tbody>
        </table>
      </div>
    </div>`;
}

async function toggleAttemptDetail(button, root) {
  const id = button.dataset.attemptDetail;
  const table = button.closest("table") || root;
  const existing = table.querySelector(`tr[data-detail-for="${id}"]`);
  if (existing) {
    existing.remove();
    button.textContent = "查看";
    return;
  }

  table.querySelectorAll("tr.attempt-detail-row").forEach((row) => row.remove());
  table.querySelectorAll("button[data-attempt-detail]").forEach((btn) => {
    btn.textContent = "查看";
  });

  const parent = button.closest("tr");
  const colspan = Math.max(1, parent?.children?.length || 10);
  const detailRow = document.createElement("tr");
  detailRow.className = "attempt-detail-row";
  detailRow.dataset.detailFor = id;
  detailRow.innerHTML = `<td colspan="${colspan}"><p class="brand-copy">加载中…</p></td>`;
  parent.after(detailRow);
  root.scrollLeft = 0;
  button.textContent = "收起";

  try {
    const detail = await apiGet(`/api/admin/attempts/${id}`);
    detailRow.innerHTML = `<td colspan="${colspan}">${renderAttemptDetail(detail)}</td>`;
    detailRow.querySelectorAll(".attempt-thumb-btn[data-zoom-src]").forEach((btn) => {
      btn.addEventListener("click", () => {
        getAdminLightbox()?.open(btn.dataset.zoomSrc, { caption: btn.dataset.zoomCaption || "" });
      });
    });
  } catch (error) {
    detailRow.innerHTML = `<td colspan="${colspan}"><p class="feedback" data-kind="error">${escapeHtml(error.message)}</p></td>`;
  }
}

export function bindAttemptDetailButtons(root) {
  root.querySelectorAll("button[data-attempt-detail]").forEach((button) => {
    button.addEventListener("click", () => toggleAttemptDetail(button, root));
  });
}

// 管理中心数据可视化组件（纯 SVG，零外部依赖，适配桌面与手机视口）。

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

function fmtPct(v) {
  return typeof v === "number" && Number.isFinite(v) ? `${(v * 100).toFixed(1)}%` : "-";
}

function fmtAuc(v) {
  return typeof v === "number" && Number.isFinite(v) ? v.toFixed(3) : "-";
}

function fmtSec(v) {
  return typeof v === "number" && Number.isFinite(v) ? `${v.toFixed(1)}s` : "-";
}

function avg(nums) {
  const valid = nums.filter((n) => typeof n === "number" && Number.isFinite(n));
  if (!valid.length) return null;
  return valid.reduce((a, b) => a + b, 0) / valid.length;
}

function buildPolylinePath(points, toX, toY) {
  return points
    .map((p, i) => `${i === 0 ? "M" : "L"} ${toX(p.x).toFixed(1)} ${toY(p.y).toFixed(1)}`)
    .join(" ");
}

function buildAreaPath(points, toX, toY, baseY) {
  if (points.length < 2) return "";
  const line = buildPolylinePath(points, toX, toY);
  const lastX = toX(points[points.length - 1].x).toFixed(1);
  const firstX = toX(points[0].x).toFixed(1);
  return `${line} L ${lastX} ${baseY.toFixed(1)} L ${firstX} ${baseY.toFixed(1)} Z`;
}

/**
 * 在受试者汇总行内显示迷你批次走势图（Sparkline）。
 * 优先按 batch_index 展示每批正确率；若存在 AI 前首答数据则叠加虚线参照。
 */
export function renderUserSparkline(userAttempts) {
  const ordered = [...(userAttempts || [])]
    .filter((a) => (a.answered || 0) > 0 && typeof a.score === "number")
    .sort((a, b) => (a.batch_index || 0) - (b.batch_index || 0));

  if (!ordered.length) {
    return `<span class="sparkline-empty" title="暂无已作答批次">暂无走势</span>`;
  }

  const w = 120;
  const h = 32;
  const padX = 6;
  const padY = 5;
  const plotW = w - padX * 2;
  const plotH = h - padY * 2;

  const toX = (idx) => (ordered.length === 1
    ? w / 2
    : padX + (idx / (ordered.length - 1)) * plotW);
  const toY = (val) => padY + (1 - Math.max(0, Math.min(1, val))) * plotH;

  const finalPts = ordered.map((a, i) => ({ x: i, y: a.score, batch: (a.batch_index || 0) + 1 }));
  const prePts = ordered
    .map((a, i) => (typeof a.pre_ai_accuracy === "number" ? { x: i, y: a.pre_ai_accuracy } : null))
    .filter(Boolean);

  const delta = ordered.length >= 2
    ? ordered[ordered.length - 1].score - ordered[0].score
    : null;
  const deltaText = delta === null
    ? `${fmtPct(ordered[0].score)}`
    : `${delta >= 0 ? "+" : ""}${(delta * 100).toFixed(1)}%`;
  const deltaClass = delta === null ? "" : delta > 0.005 ? "is-up" : delta < -0.005 ? "is-down" : "";

  return `
    <div class="sparkline-wrap" title="按批次正确率走势（共 ${ordered.length} 批）：首批 ${fmtPct(ordered[0].score)} → 最新 ${fmtPct(ordered[ordered.length - 1].score)}">
      <svg class="sparkline-svg" viewBox="0 0 ${w} ${h}" aria-hidden="true">
        <line class="sparkline-ref" x1="${padX}" y1="${toY(0.5)}" x2="${w - padX}" y2="${toY(0.5)}" />
        ${prePts.length >= 2 ? `<path class="sparkline-pre" d="${buildPolylinePath(prePts, toX, toY)}" />` : ""}
        ${finalPts.length >= 2 ? `<path class="sparkline-line" d="${buildPolylinePath(finalPts, toX, toY)}" />` : ""}
        ${finalPts.map((p) => `<circle class="sparkline-dot" cx="${toX(p.x).toFixed(1)}" cy="${toY(p.y).toFixed(1)}" r="2.3" />`).join("")}
      </svg>
      <span class="sparkline-delta ${deltaClass}">${deltaText}</span>
    </div>`;
}

/**
 * 渲染通用可交互 SVG 折线图卡片（带网格、参考线、多序列图例与 hover 提示）。
 */
function renderLineChartCard({
  id,
  title,
  subtitle = "",
  series = [], // [{ name, colorClass, dashed, points: [{ x, y, label, detail }] }]
  xLabels = [], // [{ x, text }]
  yMin = 0,
  yMax = 1,
  yTicks = [0, 0.25, 0.5, 0.75, 1],
  formatY = fmtPct,
  refLine = null, // { y, label }
  emptyText = "当前筛选下样本不足，暂无法绘制走势图。",
}) {
  const nonEmpty = series.filter((s) => s.points && s.points.length > 0);
  if (!nonEmpty.length) {
    return `
      <section class="chart-card" id="${escapeHtml(id)}">
        <div class="chart-head">
          <div>
            <h3>${escapeHtml(title)}</h3>
            ${subtitle ? `<p class="chart-sub">${escapeHtml(subtitle)}</p>` : ""}
          </div>
        </div>
        <div class="auc-empty">${escapeHtml(emptyText)}</div>
      </section>`;
  }

  const allX = nonEmpty.flatMap((s) => s.points.map((p) => p.x));
  const minX = Math.min(...allX);
  const maxX = Math.max(...allX);
  const spanX = Math.max(1, maxX - minX);

  const width = 560;
  const height = 236;
  const padLeft = 54;
  const padRight = 18;
  const padTop = 18;
  const padBottom = 36;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;
  const baseY = padTop + plotH;

  const toX = (x) => (maxX === minX ? padLeft + plotW / 2 : padLeft + ((x - minX) / spanX) * plotW);
  const toY = (y) => {
    const ratio = (y - yMin) / Math.max(1e-6, yMax - yMin);
    return padTop + (1 - Math.max(0, Math.min(1, ratio))) * plotH;
  };

  // X 轴标签最多抽样 8 个，避免密集批次（如 20 批）文字重叠
  const stride = xLabels.length > 8 ? Math.ceil(xLabels.length / 8) : 1;
  const visibleTicks = xLabels.filter((_, idx) => idx % stride === 0 || idx === xLabels.length - 1);

  const legendHtml = nonEmpty.map((s) => `
    <span class="chart-legend-item ${escapeHtml(s.colorClass || "")} ${s.dashed ? "is-dashed" : ""}">
      <i></i>${escapeHtml(s.name)}
    </span>`).join("");

  const refHtml = refLine && refLine.y >= yMin && refLine.y <= yMax ? `
    <g class="chart-ref">
      <line x1="${padLeft}" y1="${toY(refLine.y).toFixed(1)}" x2="${width - padRight}" y2="${toY(refLine.y).toFixed(1)}" />
      <text x="${width - padRight - 2}" y="${(toY(refLine.y) - 4).toFixed(1)}" text-anchor="end">${escapeHtml(refLine.label)}</text>
    </g>` : "";

  const seriesHtml = nonEmpty.map((s) => {
    const pts = [...s.points].sort((a, b) => a.x - b.x);
    const path = pts.length >= 2 ? buildPolylinePath(pts, toX, toY) : "";
    const area = s.fillArea && pts.length >= 2 ? buildAreaPath(pts, toX, toY, baseY) : "";
    const cls = `${escapeHtml(s.colorClass || "series-primary")} ${s.dashed ? "is-dashed" : ""}`;
    return `
      <g class="chart-series ${cls}">
        ${area ? `<path class="chart-area" d="${area}" />` : ""}
        ${path ? `<path class="chart-line" d="${path}" />` : ""}
        ${pts.map((p) => `
          <circle class="chart-point" cx="${toX(p.x).toFixed(1)}" cy="${toY(p.y).toFixed(1)}" r="${s.thin ? 2.8 : 4}"
            data-tip="${escapeHtml(`${s.name} · ${p.label}：${formatY(p.y)}${p.detail ? `（${p.detail}）` : ""}`)}">
            <title>${escapeHtml(`${s.name} · ${p.label}：${formatY(p.y)}${p.detail ? `（${p.detail}）` : ""}`)}</title>
          </circle>`).join("")}
      </g>`;
  }).join("");

  return `
    <section class="chart-card" id="${escapeHtml(id)}">
      <div class="chart-head">
        <div>
          <h3>${escapeHtml(title)}</h3>
          ${subtitle ? `<p class="chart-sub">${escapeHtml(subtitle)}</p>` : ""}
        </div>
        <div class="chart-legend">${legendHtml}</div>
      </div>
      <div class="chart-svg-wrap">
        <svg class="trend-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="${escapeHtml(title)}">
          <line class="chart-axis" x1="${padLeft}" y1="${padTop}" x2="${padLeft}" y2="${baseY}" />
          <line class="chart-axis" x1="${padLeft}" y1="${baseY}" x2="${width - padRight}" y2="${baseY}" />
          ${yTicks.map((tick) => `
            <g class="chart-grid">
              <line x1="${padLeft}" y1="${toY(tick).toFixed(1)}" x2="${width - padRight}" y2="${toY(tick).toFixed(1)}" />
              <text x="${padLeft - 6}" y="${(toY(tick) + 4).toFixed(1)}" text-anchor="end">${escapeHtml(formatY(tick))}</text>
            </g>`).join("")}
          ${refHtml}
          ${visibleTicks.map((t) => `
            <text class="chart-x-label" x="${toX(t.x).toFixed(1)}" y="${height - 10}" text-anchor="middle">${escapeHtml(t.text)}</text>
          `).join("")}
          ${seriesHtml}
        </svg>
      </div>
      <p class="chart-hover-readout" data-readout-for="${escapeHtml(id)}">悬停或点选图上圆点可查看对应批次详情</p>
    </section>`;
}

/**
 * 人机决策行为四象限矩阵（Helpful Correction / Automation Bias / Correct Hold / Missed Correction）。
 */
function renderAiDecisionMatrixCard({
  id,
  title,
  subtitle = "",
  w2r = 0,
  r2w = 0,
  sr = 0,
  sw = 0,
}) {
  const total = w2r + r2w + sr + sw;
  if (!total) return "";
  const pctNum = (n) => ((n / total) * 100).toFixed(1);
  const netGain = w2r - r2w;
  return `
    <section class="chart-card chart-card-wide" id="${escapeHtml(id)}">
      <div class="chart-head">
        <div>
          <h3>${escapeHtml(title)}</h3>
          ${subtitle ? `<p class="chart-sub">${escapeHtml(subtitle)}</p>` : ""}
        </div>
        <div class="chart-legend">
          <span class="matrix-summary-pill ${netGain >= 0 ? "is-good" : "is-bad"}">净收益 ${netGain >= 0 ? "+" : ""}${netGain} 例 · 共 ${total} 次复核定稿</span>
        </div>
      </div>
      <div class="decision-matrix-grid" role="group" aria-label="${escapeHtml(title)}">
        <div class="decision-quad quad-good">
          <div class="quad-top"><span>良性纠偏 · 带对</span><strong>${w2r} 例</strong></div>
          <div class="quad-bar"><i style="width:${pctNum(w2r)}%"></i></div>
          <p class="quad-desc">${pctNum(w2r)}% · 首答错 → 看 AI 后改对（Helpful Correction）</p>
        </div>
        <div class="decision-quad quad-steady">
          <div class="quad-top"><span>正确坚持 · 稳固</span><strong>${sr} 例</strong></div>
          <div class="quad-bar"><i style="width:${pctNum(sr)}%"></i></div>
          <p class="quad-desc">${pctNum(sr)}% · 首答对 → 终答保持正确（Correct Hold）</p>
        </div>
        <div class="decision-quad quad-bad">
          <div class="quad-top"><span>盲从带错 · 负面采纳</span><strong>${r2w} 例</strong></div>
          <div class="quad-bar"><i style="width:${pctNum(r2w)}%"></i></div>
          <p class="quad-desc">${pctNum(r2w)}% · 首答对 → 受 AI 误导改错（Automation Bias）</p>
        </div>
        <div class="decision-quad quad-missed">
          <div class="quad-top"><span>错过纠偏 · 维持错误</span><strong>${sw} 例</strong></div>
          <div class="quad-bar"><i style="width:${pctNum(sw)}%"></i></div>
          <p class="quad-desc">${pctNum(sw)}% · 首答错 → 终答仍错（Missed Correction）</p>
        </div>
      </div>
    </section>`;
}

/**
 * 渲染个人专属的批次走势面板（点击某位学员/医师展开后展示）。
 */
export function renderUserDetailCharts(userSummary, userAttempts) {
  const ordered = [...(userAttempts || [])]
    .sort((a, b) => (a.batch_index || 0) - (b.batch_index || 0));

  const xLabels = ordered.map((a) => ({
    x: (a.batch_index || 0) + 1,
    text: `第${(a.batch_index || 0) + 1}批`,
  }));

  const accPoints = [];
  const preAccPoints = [];
  const aucPoints = [];
  const preAucPoints = [];
  const timePoints = [];
  const aiShiftPoints = [];

  for (const a of ordered) {
    const b = (a.batch_index || 0) + 1;
    const label = `第 ${b} 批`;
    const answeredText = `已答 ${a.answered || 0}/${a.total || 0}`;
    if (typeof a.score === "number" && (a.answered || 0) > 0) {
      accPoints.push({ x: b, y: a.score, label, detail: `${a.correct || 0}/${a.answered} · ${answeredText}` });
    }
    if (typeof a.pre_ai_accuracy === "number") {
      preAccPoints.push({ x: b, y: a.pre_ai_accuracy, label, detail: "AI 介入前独立首答" });
    }
    if (typeof a.auc === "number") {
      aucPoints.push({ x: b, y: a.auc, label, detail: answeredText });
    }
    if (typeof a.pre_ai_auc === "number") {
      preAucPoints.push({ x: b, y: a.pre_ai_auc, label, detail: "AI 介入前独立首答" });
    }
    if (typeof a.avg_time_seconds === "number" && a.avg_time_seconds > 0) {
      timePoints.push({ x: b, y: a.avg_time_seconds, label, detail: `总用时 ${a.total_time_seconds || 0}s` });
    }
    if ((a.ai_wrong_to_right || 0) > 0 || (a.ai_right_to_wrong || 0) > 0 || (a.ai_changed_count || 0) > 0) {
      aiShiftPoints.push({
        batch: b,
        w2r: a.ai_wrong_to_right || 0,
        r2w: a.ai_right_to_wrong || 0,
        changed: a.ai_changed_count || 0,
      });
    }
  }

  const maxTime = timePoints.length
    ? Math.max(10, Math.ceil(Math.max(...timePoints.map((p) => p.y)) / 10) * 10)
    : 60;
  const timeTicks = [0, maxTime * 0.25, maxTime * 0.5, maxTime * 0.75, maxTime];

  const accSeries = [
    ...(preAccPoints.length ? [{ name: "AI 前首答正确率", colorClass: "series-pre", dashed: true, points: preAccPoints }] : []),
    { name: preAccPoints.length ? "AI 后定稿正确率" : "正确率", colorClass: "series-primary", fillArea: true, points: accPoints },
  ];

  const aucSeries = [
    ...(preAucPoints.length ? [{ name: "AI 前首答 AUC", colorClass: "series-pre", dashed: true, points: preAucPoints }] : []),
    { name: preAucPoints.length ? "AI 后定稿 AUC" : "判读 AUC", colorClass: "series-ai", fillArea: !preAucPoints.length, points: aucPoints },
  ];

  const uid = userSummary.user_id;
  const aiEffectStrip = aiShiftPoints.length ? `
    <div class="chart-card chart-card-wide">
      <div class="chart-head">
        <div>
          <h3>各批次 AI 干预效应分布（带对 vs 带错）</h3>
          <p class="chart-sub">绿色代表看 AI 后由错改对，红色代表原本对却跟 AI 改错</p>
        </div>
        <div class="chart-legend">
          <span class="chart-legend-item series-good"><i></i>带对 (+${userSummary.ai_wrong_to_right || 0})</span>
          <span class="chart-legend-item series-bad"><i></i>带错 (-${userSummary.ai_right_to_wrong || 0})</span>
        </div>
      </div>
      <div class="ai-shift-bars">
        ${aiShiftPoints.map((pt) => {
          const maxShift = Math.max(1, ...aiShiftPoints.map((x) => Math.max(x.w2r, x.r2w)));
          const wPct = Math.round((pt.w2r / maxShift) * 100);
          const rPct = Math.round((pt.r2w / maxShift) * 100);
          return `
            <div class="ai-shift-col" title="第 ${pt.batch} 批：改判 ${pt.changed} 题，带对 ${pt.w2r} 题，带错 ${pt.r2w} 题">
              <div class="ai-shift-track">
                <span class="shift-bar is-good" style="height:${wPct}%">${pt.w2r || ""}</span>
                <span class="shift-bar is-bad" style="height:${rPct}%">${pt.r2w || ""}</span>
              </div>
              <span class="ai-shift-label">B${pt.batch}</span>
            </div>`;
        }).join("")}
      </div>
    </div>` : "";

  return `
    <div class="user-charts-grid">
      ${renderLineChartCard({
        id: `u-acc-${uid}`,
        title: "批次正确率走势",
        subtitle: preAccPoints.length ? "对比独立首答与复核定稿准确率" : "按批次序次观察学习曲线变化",
        series: accSeries,
        xLabels,
        yMin: 0,
        yMax: 1,
        yTicks: [0, 0.25, 0.5, 0.75, 1],
        formatY: fmtPct,
        refLine: { y: 0.5, label: "50% 基线" },
      })}
      ${renderLineChartCard({
        id: `u-auc-${uid}`,
        title: "批次 AUC 走势",
        subtitle: "ROC-AUC 随批次推进的变化轨迹",
        series: aucSeries,
        xLabels,
        yMin: 0,
        yMax: 1,
        yTicks: [0, 0.25, 0.5, 0.75, 1],
        formatY: fmtAuc,
        refLine: { y: 0.5, label: "0.50 随机线" },
      })}
      ${renderLineChartCard({
        id: `u-time-${uid}`,
        title: "单题平均耗时走势",
        subtitle: "反映阅片熟练度与疲劳变化（秒/题）",
        series: [{ name: "平均用时", colorClass: "series-amber", fillArea: true, points: timePoints }],
        xLabels,
        yMin: 0,
        yMax: maxTime,
        yTicks: timeTicks,
        formatY: fmtSec,
        emptyText: "暂无单题计时数据。",
      })}
      ${aiEffectStrip}
      ${renderAiDecisionMatrixCard({
        id: `u-matrix-${uid}`,
        title: "人机决策行为四象限矩阵",
        subtitle: "统计该受试者在 AI 后定稿闭环中的四类认知决策分布",
        w2r: userSummary.ai_wrong_to_right || 0,
        r2w: userSummary.ai_right_to_wrong || 0,
        sr: userSummary.ai_stayed_right || 0,
        sw: userSummary.ai_stayed_wrong || 0,
      })}
    </div>`;
}

/**
 * 渲染全局队列走势与受试者横评面板（放在判读记录页顶部）。
 */
export function renderCohortCharts(summaryList, attemptList) {
  if (!attemptList || !attemptList.length) return "";

  const byBatch = new Map();
  for (const a of attemptList) {
    const b = (a.batch_index || 0) + 1;
    if (!byBatch.has(b)) byBatch.set(b, []);
    byBatch.get(b).push(a);
  }
  const batchNums = [...byBatch.keys()].sort((a, b) => a - b);
  const xLabels = batchNums.map((b) => ({ x: b, text: `第${b}批` }));

  const cohortAccPts = [];
  const cohortPreAccPts = [];
  const cohortAucPts = [];
  const cohortPreAucPts = [];
  const cohortTimePts = [];

  for (const b of batchNums) {
    const rows = byBatch.get(b);
    const label = `第 ${b} 批`;
    const accAvg = avg(rows.filter((r) => (r.answered || 0) > 0).map((r) => r.score));
    const preAccAvg = avg(rows.map((r) => r.pre_ai_accuracy));
    const aucAvg = avg(rows.map((r) => r.auc));
    const preAucAvg = avg(rows.map((r) => r.pre_ai_auc));
    const timeAvg = avg(rows.filter((r) => (r.avg_time_seconds || 0) > 0).map((r) => r.avg_time_seconds));

    if (accAvg !== null) cohortAccPts.push({ x: b, y: accAvg, label, detail: `${rows.length} 条记录均值` });
    if (preAccAvg !== null) cohortPreAccPts.push({ x: b, y: preAccAvg, label, detail: "AI 前首答队列均值" });
    if (aucAvg !== null) cohortAucPts.push({ x: b, y: aucAvg, label, detail: `${rows.filter((r) => typeof r.auc === "number").length} 条有效 AUC` });
    if (preAucAvg !== null) cohortPreAucPts.push({ x: b, y: preAucAvg, label, detail: "AI 前首答 AUC 均值" });
    if (timeAvg !== null) cohortTimePts.push({ x: b, y: timeAvg, label, detail: "队列单题均值" });
  }

  // 若有多名受试者，叠加按人细走线（最多前 6 位高活跃者），方便直接看出个体差异
  const byUser = new Map();
  for (const a of attemptList) {
    if (!byUser.has(a.user_id)) byUser.set(a.user_id, []);
    byUser.get(a.user_id).push(a);
  }
  const topUsers = [...byUser.entries()]
    .sort((a, b) => b[1].length - a[1].length)
    .slice(0, 6);
  const showUserLines = topUsers.length > 1;
  const userAccSeries = showUserLines
    ? topUsers.map(([, rows], idx) => {
      const name = rows[0]?.display_name || rows[0]?.username || `用户${idx + 1}`;
      const pts = [...rows]
        .filter((r) => (r.answered || 0) > 0 && typeof r.score === "number")
        .sort((a, b) => (a.batch_index || 0) - (b.batch_index || 0))
        .map((r) => ({ x: (r.batch_index || 0) + 1, y: r.score, label: `第 ${(r.batch_index || 0) + 1} 批`, detail: name }));
      return { name, colorClass: `series-peer-${idx % 4}`, thin: true, points: pts };
    })
    : [];

  const maxTime = cohortTimePts.length
    ? Math.max(10, Math.ceil(Math.max(...cohortTimePts.map((p) => p.y)) / 10) * 10)
    : 60;

  // 受试者对比条形图（总已答题数 + Accuracy）
  const maxAnswered = Math.max(1, ...summaryList.map((u) => (u.submitted_answered || 0) + (u.in_progress_answered || 0)));
  const readerCompareRows = [...summaryList]
    .sort((a, b) => ((b.submitted_answered || 0) + (b.in_progress_answered || 0)) - ((a.submitted_answered || 0) + (a.in_progress_answered || 0)))
    .slice(0, 12)
    .map((u) => {
      const done = (u.submitted_answered || 0) + (u.in_progress_answered || 0);
      const barPct = Math.max(2, Math.round((done / maxAnswered) * 100));
      const accPct = typeof u.accuracy === "number" ? Math.round(u.accuracy * 100) : 0;
      const name = u.display_name ? `${u.display_name} (${u.username})` : u.username;
      return `
        <button type="button" class="reader-bar-row" data-jump-user="${u.user_id}" title="点击定位并展开「${escapeHtml(name)}」的各批次详情">
          <span class="reader-bar-name">${escapeHtml(name)}</span>
          <span class="reader-bar-tracks">
            <span class="reader-track-volume"><i style="width:${barPct}%"></i></span>
            <span class="reader-track-acc"><i style="width:${accPct}%"></i></span>
          </span>
          <span class="reader-bar-nums">
            <strong>${done} 题</strong>
            <span>Acc ${fmtPct(u.accuracy)} · AUC ${fmtAuc(u.auc)}</span>
          </span>
        </button>`;
    }).join("");

  const cohortW2r = attemptList.reduce((sum, a) => sum + (a.ai_wrong_to_right || 0), 0);
  const cohortR2w = attemptList.reduce((sum, a) => sum + (a.ai_right_to_wrong || 0), 0);
  const cohortSr = attemptList.reduce((sum, a) => sum + (a.ai_stayed_right || 0), 0);
  const cohortSw = attemptList.reduce((sum, a) => sum + (a.ai_stayed_wrong || 0), 0);

  return `
    <section class="cohort-charts-section" aria-label="作答走势与受试者对比">
      <div class="cohort-charts-grid">
        ${renderLineChartCard({
          id: "cohort-acc-chart",
          title: "全队列批次正确率走势",
          subtitle: cohortPreAccPts.length
            ? "对比 AI 前首答均值（虚线）与 AI 后定稿均值（实线）"
            : (showUserLines ? "粗线为队列均值，细线为各受试者个人走线" : "按批次序次展示正确率走向"),
          series: [
            ...userAccSeries,
            ...(cohortPreAccPts.length ? [{ name: "AI 前首答均值", colorClass: "series-pre", dashed: true, points: cohortPreAccPts }] : []),
            { name: cohortPreAccPts.length ? "AI 后定稿均值" : "队列均值", colorClass: "series-primary", fillArea: !showUserLines, points: cohortAccPts },
          ],
          xLabels,
          yMin: 0,
          yMax: 1,
          yTicks: [0, 0.25, 0.5, 0.75, 1],
          formatY: fmtPct,
          refLine: { y: 0.5, label: "50% 基线" },
        })}
        ${renderLineChartCard({
          id: "cohort-auc-chart",
          title: "全队列批次 AUC 走势",
          subtitle: cohortPreAucPts.length ? "AI 前独立首答 AUC vs AI 后定稿 AUC" : "按批次序次展示判别区分度趋势",
          series: [
            ...(cohortPreAucPts.length ? [{ name: "AI 前首答 AUC", colorClass: "series-pre", dashed: true, points: cohortPreAucPts }] : []),
            { name: cohortPreAucPts.length ? "AI 后定稿 AUC" : "队列 AUC", colorClass: "series-ai", fillArea: true, points: cohortAucPts },
          ],
          xLabels,
          yMin: 0,
          yMax: 1,
          yTicks: [0, 0.25, 0.5, 0.75, 1],
          formatY: fmtAuc,
          refLine: { y: 0.5, label: "0.50 随机线" },
        })}
        ${renderLineChartCard({
          id: "cohort-time-chart",
          title: "单题平均耗时走势",
          subtitle: "各批次平均每例判读用时（秒/题）",
          series: [{ name: "平均用时", colorClass: "series-amber", fillArea: true, points: cohortTimePts }],
          xLabels,
          yMin: 0,
          yMax: maxTime,
          yTicks: [0, maxTime * 0.25, maxTime * 0.5, maxTime * 0.75, maxTime],
          formatY: fmtSec,
          emptyText: "暂无单题计时记录。",
        })}
        <section class="chart-card">
          <div class="chart-head">
            <div>
              <h3>受试者作答量与准确率对比</h3>
              <p class="chart-sub">上条为已答题量，下条为准确率；点击任意行直达其批次详情</p>
            </div>
          </div>
          <div class="reader-bars-list">${readerCompareRows || `<p class="brand-copy">暂无受试者数据</p>`}</div>
        </section>
        ${renderAiDecisionMatrixCard({
          id: "cohort-ai-matrix",
          title: "全队列人机协同决策四象限矩阵",
          subtitle: "汇聚当前筛选下全部 AI 复核定稿病例，直观对比良性纠偏（带对）与自动化偏差（带错）比例",
          w2r: cohortW2r,
          r2w: cohortR2w,
          sr: cohortSr,
          sw: cohortSw,
        })}
      </div>
    </section>`;
}

/**
 * 为指定容器内的所有走势图圆点绑定悬停/点击读数反馈。
 */
export function bindChartInteractions(container) {
  if (!container) return;
  container.querySelectorAll(".chart-card").forEach((card) => {
    const readout = card.querySelector("[data-readout-for]");
    if (!readout) return;
    const defaultText = readout.textContent;
    card.querySelectorAll(".chart-point[data-tip]").forEach((dot) => {
      const show = () => { readout.textContent = dot.dataset.tip; };
      dot.addEventListener("mouseenter", show);
      dot.addEventListener("click", show);
    });
    card.addEventListener("mouseleave", () => {
      readout.textContent = defaultText;
    });
  });
}

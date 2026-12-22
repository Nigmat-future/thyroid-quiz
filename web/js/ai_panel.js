// AI 建议面板（教学评估站）。是否放行由服务端按作答模式判定，这里只负责展示与交互。
import { apiPost } from "./api.js";

export const MODE_LABELS = {
  independent: "独立作答",
  ai_assist: "AI 辅助",
  ai_review: "单题三步评估",
};

const MODE_HELP = {
  independent: "本次为独立作答，全程不提供 AI 建议。",
  ai_assist: "本次为 AI 辅助：每题直接显示 AI 建议，可参考后作答。",
  ai_review: "每道题内依次完成：1. AI 前自主答题并锁定首答 → 2. AI 中查看建议与多维度解析 → 3. AI 后复核确认终答。两次判读都会记录。",
};

const CONFIDENCE_LABELS = { high: "高", medium: "中", low: "低" };

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

export function createAiPanel({
  root,
  inlineRoot,
  stepperInlineRoot,
  attempt,
  getAnswer,
  flush,
  accrueTime = () => {},
  setAnswer,
  onLockChange,
  onServerAnswer,
  onFlowChange,
  getNextStep,
  initialCache = {},
  onCacheSuggestion,
  initialPendingFinal = {},
  onPendingFinalChange,
  // 教学站：终答在主选项区里选、由底部主按钮确认，AI 栏只展示建议（不再需要在栏内往下滑）
  inlineDecision = false,
}) {
  const mode = attempt.mode || "independent";
  const questionById = new Map((attempt.questions || []).map((q) => [q.id, q]));
  const cache = new Map();
  const pendingFinal = new Map();
  const otherOpen = new Set();

  if (initialCache && typeof initialCache === "object") {
    for (const [qid, item] of Object.entries(initialCache)) {
      if (item && typeof item === "object") cache.set(Number(qid), item);
    }
  }
  if (initialPendingFinal && typeof initialPendingFinal === "object") {
    for (const [qid, label] of Object.entries(initialPendingFinal)) {
      if (label) pendingFinal.set(Number(qid), String(label));
    }
  }

  let current = null;
  let token = 0;
  let confirming = false;
  let revealing = null;
  let lastRevealAt = 0;

  function smooth() {
    return window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
  }

  function computeActiveStep() {
    const answer = current ? getAnswer(current.id) : {};
    const finalized = Boolean(answer.ai_final_confirmed);
    const hasPickedFinal = Boolean(current && pendingFinal.has(current.id));
    return finalized ? 4 : answer.ai_revealed ? (hasPickedFinal ? 3 : 2) : 1;
  }

  function stepper() {
    const activeStep = computeActiveStep();
    const labels = ["AI 前 · 自主答题", "AI 中 · 查看 AI", "AI 后 · 复核定稿"];
    const items = labels.map((label, i) => {
      const n = i + 1;
      const state = n < activeStep ? "done" : n === activeStep ? "active" : "todo";
      const current_ = state === "active" ? ` aria-current="step"` : "";
      return `<li class="ai-step ${state}"${current_}><span class="ai-step-no">${state === "done" ? "✓" : n}</span><span>${label}</span></li>`;
    }).join("");
    return `<ol class="ai-steps" aria-label="单题评估三步流程" title="${escapeHtml(MODE_HELP.ai_review)}">${items}</ol>`;
  }

  function renderInlineStepper() {
    if (!stepperInlineRoot) return;
    if (mode !== "ai_review" || !current?.ai_available) {
      stepperInlineRoot.hidden = true;
      stepperInlineRoot.innerHTML = "";
      return;
    }
    const activeStep = computeActiveStep();
    const answer = getAnswer(current.id);
    const shortLabels = ["1. 自主首答", "2. 查看 AI", "3. 复核定稿"];
    const pills = shortLabels.map((txt, idx) => {
      const n = idx + 1;
      const state = n < activeStep ? "done" : n === activeStep ? "active" : "todo";
      return `<span class="inline-step ${state}">${state === "done" ? "✓ " : ""}${txt}</span>`;
    }).join('<span class="inline-step-sep" aria-hidden="true">→</span>');
    const jumpBtn = answer.ai_revealed && !answer.ai_final_confirmed && !inlineDecision
      ? `<button type="button" class="inline-step-jump" id="inline-jump-ai">看 AI 栏 ↓</button>`
      : "";
    stepperInlineRoot.hidden = false;
    stepperInlineRoot.innerHTML = `<div class="inline-step-track">${pills}</div>${jumpBtn}`;
    stepperInlineRoot.querySelector("#inline-jump-ai")?.addEventListener("click", () => {
      root.closest(".ai-panel")?.scrollIntoView({ block: "start", behavior: smooth() });
    });
  }

  function meter(level) {
    return `<span class="ai-meter" data-level="${escapeHtml(level)}" aria-hidden="true"><i></i><i></i><i></i></span>`;
  }

  function renderInline() {
    if (!inlineRoot) return;
    inlineRoot.classList.remove("is-review");
    if (inlineDecision && mode === "ai_review" && current?.ai_available) {
      const answer = getAnswer(current.id);
      const suggestion = cache.get(current.id);
      if (!answer.ai_revealed || !suggestion) {
        inlineRoot.hidden = true;
        inlineRoot.innerHTML = "";
        return;
      }
      inlineRoot.hidden = false;
      inlineRoot.classList.add("is-review");
      inlineRoot.innerHTML = compactCard(current, suggestion);
      inlineRoot.querySelector("details.ai-mini-rationale")?.addEventListener("toggle", (e) => {
        writeRationaleOpen(e.currentTarget.open);
      });
      return;
    }
    if (mode !== "ai_assist" || !current?.ai_available) {
      inlineRoot.hidden = true;
      inlineRoot.innerHTML = "";
      return;
    }
    const suggestion = cache.get(current.id);
    inlineRoot.hidden = false;
    if (!suggestion) {
      inlineRoot.innerHTML = `<span class="ai-inline-label">AI 建议</span><span class="ai-inline-wait">加载中…</span>`;
      return;
    }
    const confidence = CONFIDENCE_LABELS[suggestion.confidence_level];
    const probs = suggestion.probabilities;
    const inlineProb = probs && suggestion.suggested_label in probs
      ? `${Math.max(0, Math.min(100, Number(probs[suggestion.suggested_label]) * 100)).toFixed(1)}%`
      : probs && "恶性" in probs
        ? `恶性 ${Math.max(0, Math.min(100, Number(probs["恶性"]) * 100)).toFixed(1)}%`
        : "";
    inlineRoot.innerHTML = `
      <span class="ai-inline-label">AI 建议</span>
      <strong>${escapeHtml(suggestion.suggested_label)}</strong>
      ${inlineProb ? `<span class="ai-inline-prob">${inlineProb}</span>` : ""}
      ${confidence ? `${meter(suggestion.confidence_level)}<span class="sr-only">模型自述把握：${confidence}</span>` : ""}
      <button type="button" class="ai-inline-more">看依据</button>`;
    inlineRoot.querySelector(".ai-inline-more").addEventListener("click", () => {
      root.closest(".ai-panel")?.scrollIntoView({ block: "start", behavior: smooth() });
    });
  }

  function frame(body) {
    const head = mode === "ai_review"
      ? (current?.ai_available ? stepper() : "")
      : `<p class="ai-mode-help">${escapeHtml(MODE_HELP[mode] || "")}</p>`;
    root.innerHTML = `${head}<div class="ai-body">${body}</div>`;
    renderInline();
    renderInlineStepper();
    onFlowChange?.();
  }

  function probabilityBars(probabilities, suggestedLabel = "") {
    if (!probabilities) return "";
    const optionLabels = attempt.answer_options.filter((label) => label in probabilities);
    if (optionLabels.length) {
      const rows = optionLabels.map((label) => {
        const pct = Math.max(0, Math.min(100, Number(probabilities[label]) * 100));
        const isTop = label === suggestedLabel;
        return `
          <div class="ai-prob-row ${isTop ? "is-top" : ""}">
            <span class="ai-prob-label">${escapeHtml(label)}</span>
            <div class="ai-prob-track"><div class="ai-prob-fill" style="width:${pct.toFixed(1)}%"></div></div>
            <strong>${pct.toFixed(1)}%</strong>
          </div>`;
      }).join("");
      return `
        <section class="ai-section ai-prob-card">
          <div class="ai-prob-head">
            <h3>五档校准概率分布</h3>
            <span class="ai-prob-source">总和 100%</span>
          </div>
          ${rows}
        </section>`;
    }
    if ("恶性" in probabilities) {
      const pMal = Math.max(0, Math.min(100, Number(probabilities["恶性"]) * 100));
      const pBen = "良性" in probabilities
        ? Math.max(0, Math.min(100, Number(probabilities["良性"]) * 100))
        : Math.max(0, 100 - pMal);
      const riskClass = pMal >= 60 ? "is-high" : pMal >= 40 ? "is-mid" : "is-low";
      return `
        <section class="ai-section ai-prob-card">
          <h3>预测概率</h3>
          <div class="ai-prob-row ai-prob-malignant ${riskClass}">
            <span class="ai-prob-label">恶性概率</span>
            <div class="ai-prob-track"><div class="ai-prob-fill" style="width:${pMal.toFixed(1)}%"></div></div>
            <strong>${pMal.toFixed(1)}%</strong>
          </div>
          <div class="ai-prob-row ai-prob-benign">
            <span class="ai-prob-label">良性概率</span>
            <div class="ai-prob-track"><div class="ai-prob-fill" style="width:${pBen.toFixed(1)}%"></div></div>
            <strong>${pBen.toFixed(1)}%</strong>
          </div>
        </section>`;
    }
    return "";
  }

  function suggestionBlocks(suggestion) {
    const confidence = CONFIDENCE_LABELS[suggestion.confidence_level];
    const features = (suggestion.features || []).map((f) => `<li>${escapeHtml(f)}</li>`).join("");
    return `
      <section class="ai-suggestion">
        <span>AI 建议判读等级</span>
        <strong>${escapeHtml(suggestion.suggested_label)}</strong>
        ${confidence ? `<p>${meter(suggestion.confidence_level)}模型自述把握：${confidence}</p>` : ""}
      </section>
      ${probabilityBars(suggestion.probabilities, suggestion.suggested_label)}
      ${features ? `<section class="ai-section"><h3>形态学判读依据</h3><ul class="ai-features">${features}</ul></section>` : ""}
      ${suggestion.rationale ? `<section class="ai-section"><h3>综合解析</h3><p class="ai-rationale">${escapeHtml(suggestion.rationale)}</p></section>` : ""}`;
  }

  // 窄屏用的紧凑 AI 卡：对照条 + 一排五档小柱 + 形态依据 + 可折叠的综合解析
  function readRationaleOpen() {
    try {
      return sessionStorage.getItem("thyromentor.rationaleOpen") === "1";
    } catch {
      return false;
    }
  }

  function writeRationaleOpen(open) {
    try {
      sessionStorage.setItem("thyromentor.rationaleOpen", open ? "1" : "0");
    } catch {
      // 存不了就只影响本题
    }
  }

  function twoLine(label) {
    const m = /^(确定|倾向)(.+)$/.exec(label);
    return m ? `${escapeHtml(m[1])}<br>${escapeHtml(m[2])}` : escapeHtml(label);
  }

  function miniProbColumns(probabilities, suggestedLabel) {
    if (!probabilities) return "";
    const labels = attempt.answer_options.filter((label) => label in probabilities);
    if (!labels.length) return "";
    const cols = labels.map((label) => {
      const pct = Math.max(0, Math.min(100, Number(probabilities[label]) * 100));
      const top = label === suggestedLabel;
      return `
        <div class="ai-mini-col ${top ? "is-top" : ""}">
          <span class="ai-mini-val">${pct.toFixed(pct >= 10 ? 0 : 1)}%</span>
          <span class="ai-mini-track"><i style="height:${Math.max(pct, 2).toFixed(1)}%"></i></span>
          <span class="ai-mini-lab">${twoLine(label)}</span>
        </div>`;
    }).join("");
    return `<div class="ai-mini-probs" aria-label="五档校准概率">${cols}</div>`;
  }

  function compactCard(question, suggestion) {
    const confidence = CONFIDENCE_LABELS[suggestion.confidence_level];
    const features = (suggestion.features || []).map((f) => `<li>${escapeHtml(f)}</li>`).join("");
    const rationale = suggestion.rationale
      ? `<details class="ai-mini-rationale" ${readRationaleOpen() ? "open" : ""}>
          <summary>综合解析</summary>
          <p>${escapeHtml(suggestion.rationale)}</p>
        </details>`
      : "";
    return `
      <div class="ai-inline-card">
        <p class="ai-inline-title">ThyroMentor 辅助建议${confidence ? `<span>模型自述把握 ${confidence}</span>` : ""}</p>
        ${compareStrip(question, suggestion)}
        ${miniProbColumns(suggestion.probabilities, suggestion.suggested_label)}
        ${features ? `<ul class="ai-mini-features">${features}</ul>` : ""}
        ${rationale}
      </div>`;
  }

  // 首答 / AI 建议 / 终答 的对照条，放在 AI 内容最上方，不用滑到底部才能对照
  function compareStrip(question, suggestion) {
    const answer = getAnswer(question.id);
    const first = suggestion.pre_ai_answer_text || answer.pre_ai_answer_text || answer.answer_text || "";
    const pending = pendingFinal.get(question.id) || "";
    const isRevising = Boolean(answer.ai_final_confirmed && pending && pending !== answer.answer_text);
    const picked = isRevising
      ? pending
      : (answer.ai_final_confirmed ? answer.answer_text : pending);
    let finalLabel = "待确认终答";
    if (isRevising) {
      finalLabel = "待确认修改";
    } else if (answer.ai_final_confirmed) {
      finalLabel = (answer.final_confirm_count || 1) > 1
        ? `当前终答（第 ${answer.final_confirm_count} 次确认）`
        : "当前终答";
    }
    return `
      <dl class="ai-compare-strip">
        <div><dt>你的首答（已锁定）</dt><dd>${escapeHtml(first || "-")}</dd></div>
        <div class="is-ai"><dt>AI 建议</dt><dd>${escapeHtml(suggestion.suggested_label)}</dd></div>
        <div class="${isRevising ? "is-revising" : (picked ? "is-picked" : "is-empty")}"><dt>${finalLabel}</dt><dd>${picked ? escapeHtml(picked) : "未选择"}</dd></div>
      </dl>`;
  }

  function renderAssist(question, suggestion) {
    const answer = getAnswer(question.id);
    const now = answer.answer_text;
    const differs = Boolean(now) && now !== suggestion.suggested_label;
    const verdict = !now ? "" : differs
      ? `<span class="chip">与 AI 不一致</span>`
      : `<span class="chip chip-ai">与 AI 一致</span>`;
    frame(`
      ${suggestionBlocks(suggestion)}
      <section class="ai-section">
        <h3>与你的判读对照</h3>
        <dl class="ai-compare"><div><dt>当前判读</dt><dd>${now ? escapeHtml(now) : "未作答"}</dd></div></dl>
        ${verdict}
        ${now !== suggestion.suggested_label ? `<button type="button" class="btn ai-adopt" id="ai-adopt-btn">采纳 AI 建议</button>` : ""}
      </section>
    `);
    root.querySelector("#ai-adopt-btn")?.addEventListener("click", () => setAnswer(suggestion.suggested_label));
  }

  function confirmLabel(picked, first) {
    if (!picked) return "请先选择最终判读";
    return picked === first ? "确认：维持首答" : `确认：改为「${picked}」`;
  }

  function setPendingChoice(questionId, value) {
    if (value) pendingFinal.set(questionId, value);
    else pendingFinal.delete(questionId);
    onPendingFinalChange?.();
  }

  function renderDecision(question, suggestion, message = "") {
    if (inlineDecision) {
      frame(`
        ${compareStrip(question, suggestion)}
        ${message ? `<p class="feedback" data-kind="error">${escapeHtml(message)}</p>` : ""}
        ${suggestionBlocks(suggestion)}
      `);
      return;
    }
    const answer = getAnswer(question.id);
    const first = suggestion.pre_ai_answer_text || answer.answer_text;
    const ai = suggestion.suggested_label;
    const picked = pendingFinal.get(question.id) || "";
    const others = attempt.answer_options.filter((label) => label !== first && label !== ai);
    const otherPicked = others.includes(picked);
    const showOthers = otherOpen.has(question.id) || otherPicked;

    const optionIdx = (label) => {
      const idx = attempt.answer_options.indexOf(label);
      return idx >= 0 ? `<kbd class="ai-opt-kbd">${idx + 1}</kbd>` : "";
    };

    const choice = (label, title, extraClass = "") => `
      <button type="button" class="ai-final-option ${extraClass} ${picked === label ? "selected" : ""}"
        role="radio" aria-checked="${picked === label}" data-final="${escapeHtml(label)}">
        <span class="ai-final-title">${title}</span>
        <span class="ai-final-value">${escapeHtml(label)} ${optionIdx(label)}</span>
      </button>`;

    const rows = [choice(first, first === ai ? "维持首答（与 AI 的建议相同）" : "维持你的 AI 前首答")];
    if (first !== ai) rows.push(choice(ai, "采纳 ThyroMentor 建议", "is-ai"));
    if (others.length) {
      rows.push(`
        <button type="button" class="ai-final-option ai-final-more ${otherPicked ? "selected" : ""}"
          id="ai-other-toggle" aria-expanded="${showOthers}">
          <span class="ai-final-title">改为其他等级</span>
          <span class="ai-final-value">${otherPicked ? `${escapeHtml(picked)} ${optionIdx(picked)}` : (showOthers ? "请在下方点选等级" : "展开其余选项")}</span>
        </button>`);
      if (showOthers) {
        rows.push(`<div class="ai-final-others">${others.map((label) => `
          <button type="button" class="ai-final-sub ${picked === label ? "selected" : ""}"
            role="radio" aria-checked="${picked === label}" data-final="${escapeHtml(label)}">
            <span>${escapeHtml(label)}</span>${optionIdx(label)}
          </button>`).join("")}</div>`);
      }
    }

    const peekThumb = question.image_url ? `
      <button type="button" class="ai-peek-card ai-peek" id="ai-peek-btn" aria-label="放大对照原图">
        <img src="${escapeHtml(question.image_url)}" alt="" loading="lazy">
        <span class="ai-peek-copy">
          <strong>对照原图核实特征</strong>
          <small>点击全屏双击/双指放大观察细胞核</small>
        </span>
        <span class="ai-peek-cta">查看 ›</span>
      </button>` : `<button type="button" class="btn ai-peek" id="ai-peek-btn">再看一眼图像</button>`;

    frame(`
      ${suggestionBlocks(suggestion)}
      <section class="ai-section ai-decision">
        <h3>结合 AI 解析，请确认本题最终定稿</h3>
        ${peekThumb}
        <div class="ai-final-options" role="radiogroup" aria-label="最终判读">${rows.join("")}</div>
        ${message ? `<p class="feedback" data-kind="error">${escapeHtml(message)}</p>` : ""}
        <div class="ai-confirm">
          <button type="button" class="btn btn-primary" id="ai-final-btn" ${picked && !confirming ? "" : "disabled"}>${escapeHtml(confirming ? "正在确认…" : confirmLabel(picked, first))}</button>
          <p class="ai-hint">确认后本题定稿不可再改（电脑端可按 <kbd>Enter</kbd> 确认）</p>
        </div>
      </section>
    `);

    root.querySelectorAll("[data-final]").forEach((button) => {
      button.addEventListener("click", () => {
        setPendingChoice(question.id, button.dataset.final);
        if (!others.includes(button.dataset.final)) otherOpen.delete(question.id);
        renderDecision(question, suggestion);
        root.querySelector("[data-final].selected")?.focus({ preventScroll: true });
        bringIntoView(root.querySelector(".ai-confirm"));
      });
    });
    root.querySelector("#ai-other-toggle")?.addEventListener("click", () => {
      if (otherOpen.has(question.id)) otherOpen.delete(question.id);
      else otherOpen.add(question.id);
      if (otherPicked) setPendingChoice(question.id, "");
      renderDecision(question, suggestion);
      root.querySelector("#ai-other-toggle")?.focus({ preventScroll: true });
    });
    root.querySelector("#ai-peek-btn")?.addEventListener("click", () => {
      document.getElementById("image-tile")?.click();
    });
    root.querySelector("#ai-final-btn")?.addEventListener("click", () => confirmFinal(question, suggestion));
  }

  async function confirmFinal(question, suggestion) {
    const picked = pendingFinal.get(question.id);
    if (!picked || confirming) return;
    const wasAlreadyConfirmed = Boolean(getAnswer(question.id).ai_final_confirmed);
    confirming = true;
    renderDecision(question, suggestion);
    try {
      if (!(await flush())) throw new Error("尚有内容未保存成功，请检查网络后重试。");
      const snapshot = await apiPost(
        `/api/teach/attempts/${attempt.id}/questions/${question.id}/final`,
        { answer_text: picked },
      );
      setPendingChoice(question.id, "");
      otherOpen.delete(question.id);
      confirming = false;
      onServerAnswer(snapshot, { isRevision: wasAlreadyConfirmed });
    } catch (e) {
      confirming = false;
      if (current?.id === question.id) renderDecision(question, suggestion, e.message || "确认失败");
      else onFlowChange?.();
    }
  }

  function renderFinal(question, suggestion) {
    if (inlineDecision) {
      frame(`
        ${compareStrip(question, suggestion)}
        ${suggestionBlocks(suggestion)}
      `);
      return;
    }
    const answer = getAnswer(question.id);
    const first = suggestion.pre_ai_answer_text || answer.pre_ai_answer_text;
    const final = answer.answer_text;
    const followsAi = final === suggestion.suggested_label;
    const nextStep = getNextStep?.();
    const nextBtnLabel = nextStep?.label === "下一题" ? "进入下一题 ↵" : nextStep?.label;
    frame(`
      ${suggestionBlocks(suggestion)}
      <section class="ai-section ai-final-summary">
        <h3>本题三步判读记录</h3>
        <dl class="ai-compare">
          <div><dt>AI 前首答</dt><dd>${escapeHtml(first || "-")}</dd></div>
          <div><dt>ThyroMentor 建议</dt><dd class="ai-compare-ai">${escapeHtml(suggestion.suggested_label)}</dd></div>
          <div><dt>AI 后定稿</dt><dd>${escapeHtml(final)}</dd></div>
        </dl>
        <div class="ai-summary-chips">
          <span class="chip chip-muted">${final === first ? "维持首答" : "已修改判读"}</span>
          <span class="chip ${followsAi ? "chip-ai" : ""}">${followsAi ? "采纳 / 与 AI 一致" : "独立异议 / 未采纳 AI"}</span>
        </div>
        ${nextStep ? `
          <div class="ai-confirm">
            <button type="button" class="btn btn-primary" id="ai-next-btn">${escapeHtml(nextBtnLabel)}</button>
            ${nextStep.hint ? `<p class="ai-hint">${escapeHtml(nextStep.hint)}</p>` : ""}
          </div>` : ""}
      </section>
    `);
    root.querySelector("#ai-next-btn")?.addEventListener("click", () => nextStep?.action?.());
  }

  function renderSuggestion(question, suggestion) {
    if (mode !== "ai_review") renderAssist(question, suggestion);
    else if (getAnswer(question.id).ai_final_confirmed) renderFinal(question, suggestion);
    else renderDecision(question, suggestion);
  }

  function renderLocked(question, message = "") {
    const first = getAnswer(question.id).answer_text;
    frame(`
      <section class="ai-locked">
        <p>${first ? `已选首答「<strong>${escapeHtml(first)}</strong>」。锁定后首答不可修改，并立即展示 ThyroMentor 五档概率与细胞学解析。` : "本题提供 AI 建议。请先独立观察涂片并选择首答，锁定后才会显示 AI 解析。"}</p>
        <button type="button" class="btn btn-primary" id="ai-reveal-btn" ${first ? "" : "disabled"}>锁定首答，查看 AI ↵</button>
        ${message ? `<p class="feedback" data-kind="error">${escapeHtml(message)}</p>` : ""}
      </section>
    `);
    root.querySelector("#ai-reveal-btn")?.addEventListener("click", () => reveal(question, { saveFirst: true }));
  }

  function renderError(question, message) {
    frame(`
      <section class="ai-locked">
        <p class="feedback" data-kind="error">${escapeHtml(message)}</p>
        <button type="button" class="btn" id="ai-retry-btn">重试加载 AI 建议</button>
      </section>
    `);
    root.querySelector("#ai-retry-btn")?.addEventListener("click", () => show(question));
  }

  async function reveal(question, { saveFirst = false } = {}) {
    const mine = ++token;
    revealing = question.id;
    frame(`<p class="ai-empty">正在解锁并加载 ThyroMentor 解析…</p>`);
    try {
      // 首答随解锁请求一并提交（一次往返）：不再先等自动保存返回再解锁。
      // 计时在点击这一刻切到「AI 后」；计时与遥测在解锁返回后交给保存队列补存。
      let body;
      if (saveFirst) {
        const first = getAnswer(question.id).answer_text;
        if (!first) throw new Error("请先选择首答，再查看 AI。");
        accrueTime();
        body = { answer_text: first };
      }
      let suggestion;
      try {
        suggestion = await apiPost(
          `/api/teach/attempts/${attempt.id}/questions/${question.id}/ai`,
          body,
        );
      } catch (err) {
        // 没解锁成功、AI 没出现：这段等待仍算 AI 前；补存首答与计时后再报错
        if (saveFirst) flush().catch(() => {});
        throw err;
      }
      cache.set(question.id, suggestion);
      onCacheSuggestion?.(question.id, suggestion);
      const answer = getAnswer(question.id);
      answer.ai_revealed = true;
      answer.pre_ai_answer_text = suggestion.pre_ai_answer_text;
      // 先标记已解锁再补存：等待解锁返回的时间记入 AI 后，不污染 AI 前独立判读时长
      if (saveFirst) flush().catch(() => {});
      lastRevealAt = Date.now();
      if (revealing === question.id) revealing = null;
      onLockChange();
      if (mine === token && current?.id === question.id) {
        renderSuggestion(question, suggestion);
        if (saveFirst && !inlineDecision) bringIntoView(root.closest(".ai-panel"), "start");
        // 窄屏：锁定首答后直接滚到 AI 卡片，终答在底部拇指区选
        if (saveFirst && inlineDecision && inlineRoot && !inlineRoot.hidden
          && window.matchMedia?.("(max-width: 1180px)").matches) {
          inlineRoot.scrollIntoView({ block: "start", behavior: smooth() });
        }
      }
    } catch (e) {
      if (revealing === question.id) revealing = null;
      if (mine !== token || current?.id !== question.id) return;
      // 断网 / 超时时 fetch 抛的是英文 TypeError（Failed to fetch / Load failed）
      const message = e?.status || !(e instanceof TypeError)
        ? e?.message
        : "网络不稳定，AI 解析没有加载出来，请重试。";
      if (mode === "ai_review" && !getAnswer(question.id).ai_revealed) {
        renderLocked(question, message || "加载失败");
      } else {
        renderError(question, message || "AI 建议加载失败");
      }
    }
  }

  function show(question) {
    current = question;
    token += 1;
    if (mode === "independent") {
      frame("");
      return;
    }
    if (!question.ai_available) {
      frame(`<p class="ai-empty">本题为独立判读题，不提供 AI 建议。</p>`);
      return;
    }
    const cached = cache.get(question.id);
    if (cached && (mode !== "ai_review" || getAnswer(question.id).ai_revealed)) {
      renderSuggestion(question, cached);
      return;
    }
    if (mode === "ai_review" && !getAnswer(question.id).ai_revealed) {
      renderLocked(question);
      return;
    }
    reveal(question);
  }

  function bringIntoView(el, block = "nearest") {
    if (!el || !el.getClientRects().length) return;
    const rect = el.getBoundingClientRect();
    const visibleBottom = window.innerHeight - 110;
    const visible = block === "start"
      ? rect.top >= 0 && rect.top <= visibleBottom * 0.5
      : rect.top >= 0 && rect.bottom <= visibleBottom;
    if (visible) return;
    el.scrollIntoView({ block, behavior: smooth() });
  }

  function refresh() {
    if (!current || mode === "independent" || !current.ai_available) {
      renderInlineStepper();
      onFlowChange?.();
      return;
    }
    const cached = cache.get(current.id);
    if (cached && (mode !== "ai_review" || getAnswer(current.id).ai_revealed)) {
      renderSuggestion(current, cached);
    } else if (mode === "ai_review") {
      renderLocked(current);
      bringIntoView(root.querySelector("#ai-reveal-btn"));
    }
  }

  function pendingStep(question) {
    if (mode !== "ai_review" || !question.ai_available) return null;
    const answer = getAnswer(question.id);
    if (answer.ai_final_confirmed) {
      const revised = pendingFinal.get(question.id);
      if (revised && revised !== answer.answer_text) {
        const suggestion = cache.get(question.id);
        if (confirming) {
          return { label: "正在确认修改…", hint: "正在记录新的终答确认", disabled: true };
        }
        if (suggestion) {
          return {
            label: `确认修改终答「${revised}」↵`,
            hint: `当前已确认「${answer.answer_text}」→ 改选「${revised}」· 点击确认才入库`,
            ai: true,
            action: () => confirmFinal(question, suggestion),
          };
        }
      }
      return null;
    }
    if (!answer.answer_text) {
      return {
        label: "请先选择 AI 前判读",
        hint: "第 1 步 / 共 3 步 · 观察涂片并独立选择首答",
        disabled: true,
      };
    }
    if (revealing === question.id) {
      return { label: "正在解锁 AI 解析…", hint: "第 2 步 / 共 3 步 · 查看 AI", disabled: true };
    }
    if (!answer.ai_revealed) {
      return {
        label: "锁定首答 · 查看 AI ↵",
        hint: `第 1 步 / 共 3 步 · 已选「${answer.answer_text}」，锁定后首答不可修改`,
        ai: true,
        action: () => reveal(question, { saveFirst: true }),
      };
    }
    const suggestion = cache.get(question.id);
    if (!suggestion) {
      return {
        label: "重新加载 AI 建议",
        hint: "第 2 步 / 共 3 步 · 点击重新加载 AI 解析",
        ai: true,
        action: () => show(question),
      };
    }
    const picked = pendingFinal.get(question.id);
    if (!picked && inlineDecision) {
      return {
        label: "请选择终答",
        hint: "第 3 步 / 共 3 步 · 结合 AI 解析，在五档中选择终答（可维持首答）",
        disabled: true,
      };
    }
    if (picked && inlineDecision && !confirming) {
      return {
        label: `确认终答「${picked}」· 下一题 ↵`,
        hint: "第 3 步 / 共 3 步 · 点击确认入库；交卷前仍可返回修改并再次确认",
        action: () => confirmFinal(question, suggestion),
      };
    }
    if (!picked) {
      return {
        label: "去完成 AI 后复核 ↓",
        hint: "第 2 步 / 共 3 步 · 阅读 AI 解析并选择最终定稿",
        action: () => root.querySelector(".ai-decision")
          ?.scrollIntoView({ block: "start", behavior: smooth() }),
      };
    }
    if (confirming) {
      return { label: "正在确认…", hint: "第 3 步 / 共 3 步 · AI 后复核定稿", disabled: true };
    }
    return {
      label: confirmLabel(picked, suggestion.pre_ai_answer_text || answer.answer_text),
      hint: "第 3 步 / 共 3 步 · 点击确认入库；交卷前仍可返回修改并再次确认",
      action: () => confirmFinal(question, suggestion),
    };
  }

  function selectFinalByOption(label) {
    if (!current || mode !== "ai_review") return false;
    const answer = getAnswer(current.id);
    if (!answer.ai_revealed) return false;
    if (answer.ai_final_confirmed && !inlineDecision) return false;
    const suggestion = cache.get(current.id);
    if (!suggestion) return false;
    if (answer.ai_final_confirmed && label === answer.answer_text) {
      setPendingChoice(current.id, "");
      renderSuggestion(current, suggestion);
      return true;
    }
    const first = suggestion.pre_ai_answer_text || answer.answer_text;
    const ai = suggestion.suggested_label;
    if (label !== first && label !== ai) {
      otherOpen.add(current.id);
    } else {
      otherOpen.delete(current.id);
    }
    setPendingChoice(current.id, label);
    renderSuggestion(current, suggestion);
    if (!inlineDecision) bringIntoView(root.querySelector(".ai-confirm"));
    return true;
  }

  function clearPendingFinal(questionId) {
    if (!pendingFinal.has(questionId)) return false;
    setPendingChoice(questionId, "");
    return true;
  }

  function triggerPrimaryStep() {
    if (!current || mode !== "ai_review" || !current.ai_available) return false;
    if (Date.now() - lastRevealAt < 380) return true; // 刚解锁 AI 时防连按误确认
    const answer = getAnswer(current.id);
    if (answer.ai_final_confirmed) {
      const suggestion = cache.get(current.id);
      const revised = pendingFinal.get(current.id);
      if (suggestion && revised && revised !== answer.answer_text && !confirming) {
        confirmFinal(current, suggestion);
        return true;
      }
      const next = getNextStep?.();
      if (next?.action) {
        next.action();
        return true;
      }
      return false;
    }
    if (!answer.ai_revealed) {
      if (!answer.answer_text || revealing === current.id) return false;
      reveal(current, { saveFirst: true });
      return true;
    }
    const suggestion = cache.get(current.id);
    const picked = pendingFinal.get(current.id);
    if (suggestion && picked && !confirming) {
      confirmFinal(current, suggestion);
      return true;
    }
    return false;
  }

  function getRevealedSummary(questionId) {
    if (mode === "independent") return null;
    if (mode === "ai_review" && !getAnswer(questionId).ai_revealed) return null;
    const suggestion = cache.get(questionId);
    if (!suggestion) return null;
    return {
      suggested_label: suggestion.suggested_label,
      features: suggestion.features || [],
    };
  }

  function exportPendingFinals() {
    const out = {};
    for (const [qid, val] of pendingFinal.entries()) {
      if (val) out[String(qid)] = val;
    }
    return out;
  }

  function isAnswerLocked(questionId) {
    return mode === "ai_review" && Boolean(getAnswer(questionId).ai_revealed);
  }

  function isAwaitingFinal(questionId) {
    if (mode !== "ai_review") return false;
    if (!questionById.get(questionId)?.ai_available) return false;
    const answer = getAnswer(questionId);
    return Boolean(answer.answer_text) && !answer.ai_final_confirmed;
  }

  function firstUnreviewedIndex() {
    if (mode !== "ai_review") return -1;
    return attempt.questions.findIndex(
      (q) => q.ai_available && !getAnswer(q.id).ai_final_confirmed,
    );
  }

  function pendingFinalOf(questionId) {
    return pendingFinal.get(questionId) || "";
  }

  function revealedSuggestionOf(questionId) {
    if (mode !== "ai_review" || !getAnswer(questionId).ai_revealed) return null;
    return cache.get(questionId) || null;
  }

  return {
    mode,
    inlineDecision,
    get busy() { return confirming || revealing !== null; },
    keepsReaderOnQuestion: mode !== "independent",
    show,
    pendingFinalOf,
    clearPendingFinal,
    revealedSuggestionOf,
    refresh,
    pendingStep,
    selectFinalByOption,
    triggerPrimaryStep,
    getRevealedSummary,
    exportPendingFinals,
    isAnswerLocked,
    isAwaitingFinal,
    firstUnreviewedIndex,
  };
}

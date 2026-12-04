// 阶段一（前 500 题读片训练）完成后测问卷：AI 信任/依赖变化 + 疲劳感 + 主观收获
import { apiGet, apiPost, fetchMe } from "./api.js";
import { ensureProfileComplete, isProfileIncomplete } from "./profile.js";

const $ = (id) => document.getElementById(id);

const AI_ATTITUDE_DIMENSIONS = [
  {
    title: "维度一 · 使用行为与依赖倾向",
    items: [
      { idx: 0, text: "1. 遇到学习或专业问题时，我通常先通过 AI 获取初步答案" },
      { idx: 1, text: "2. 若不使用 AI，我完成同类学习任务所需的时间会明显增加" },
      { idx: 2, text: "3. 我倾向于将 AI 的输出作为形成最终结论的主要依据" },
    ],
  },
  {
    title: "维度二 · 感知有用性与信任",
    items: [
      { idx: 3, text: "4. 我认为 AI 给出的答案在多数情况下是可靠的" },
      { idx: 4, text: "5. 我认为 AI 在病理图像识别上的表现可达到低年资医师水平" },
      { idx: 5, text: "6. AI 给出结论时，我希望其同时说明判断依据（如标注可疑区域）" },
    ],
  },
  {
    title: "维度三 · 批判性审视",
    items: [
      { idx: 6, text: "7. 使用 AI 输出后，我会另行查证其关键结论" },
      { idx: 7, text: "8. 当 AI 与教材或教师意见不一致时，我倾向于以教材或教师为准" },
    ],
  },
  {
    title: "维度四 · 职业定位与伦理顾虑",
    items: [
      { idx: 8, text: "9. 我担心长期依赖 AI 会削弱医师自身的判读能力" },
      { idx: 9, text: "10. 临床决策中 AI 应处于辅助地位，最终判断由医师作出" },
    ],
  },
];

const AI_ATTITUDE_SCALE = [
  { value: 1, short: "1", label: "完全不同意" },
  { value: 2, short: "2", label: "比较不同意" },
  { value: 3, short: "3", label: "一般" },
  { value: 4, short: "4", label: "比较同意" },
  { value: 5, short: "5", label: "完全同意" },
];

const POST_RADIOS = {
  eye_fatigue: [
    { value: 1, label: "1 · 无明显不适" },
    { value: 2, label: "2 · 轻度" },
    { value: 3, label: "3 · 中度" },
    { value: 4, label: "4 · 较重" },
    { value: 5, label: "5 · 非常严重" },
  ],
  focus_level: [
    { value: 1, label: "1 · 非常分散" },
    { value: 2, label: "2 · 较分散" },
    { value: 3, label: "3 · 一般" },
    { value: 4, label: "4 · 较集中" },
    { value: 5, label: "5 · 非常集中" },
  ],
  fatigue_change: [
    { value: "明显减轻", label: "明显减轻" },
    { value: "略有减轻", label: "略有减轻" },
    { value: "基本不变", label: "基本不变" },
    { value: "略有加重", label: "略有加重" },
    { value: "明显加重", label: "明显加重" },
  ],
  perceived_gain: [
    { value: 1, label: "1 · 完全没有提升" },
    { value: 2, label: "2 · 略有提升" },
    { value: 3, label: "3 · 有一定提升" },
    { value: 4, label: "4 · 提升较明显" },
    { value: 5, label: "5 · 提升非常明显" },
  ],
  test_confidence: [
    { value: 1, label: "1 · 完全没信心" },
    { value: 2, label: "2 · 信心较少" },
    { value: 3, label: "3 · 一般" },
    { value: 4, label: "4 · 较有信心" },
    { value: 5, label: "5 · 非常有信心" },
  ],
  most_helpful: [
    { value: "大量阅片积累的形态直觉", label: "大量阅片积累的形态直觉" },
    { value: "逐题判断后的思路复盘", label: "逐题判断后的思路复盘" },
    { value: "AI 给出的特征提示与解析", label: "AI 给出的特征提示与解析" },
    { value: "重复接触典型与不典型病例", label: "重复接触典型与不典型病例" },
    { value: "帮助不大", label: "帮助不大" },
  ],
  perceived_difficulty: [
    { value: "太简单", label: "太简单" },
    { value: "偏简单", label: "偏简单" },
    { value: "适中", label: "适中" },
    { value: "偏难", label: "偏难" },
    { value: "太难", label: "太难" },
  ],
};

const AI_MOST_HELPFUL_VALUE = "AI 给出的特征提示与解析";
let currentUser = null;
let includeAiSection = true;
const state = {
  ai_attitude: Array(10).fill(null),
  fatigue_nrs: null,
  eye_fatigue: null,
  focus_level: null,
  fatigue_change: "",
  perceived_gain: null,
  test_confidence: null,
  most_helpful: "",
  perceived_difficulty: "",
  feedback_text: "",
};

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

function draftKey() {
  return `thyromentor:post-training-draft:${currentUser?.id || "anon"}`;
}

function saveDraft() {
  try {
    localStorage.setItem(draftKey(), JSON.stringify(state));
  } catch {
    // ignore
  }
}

function loadDraft() {
  try {
    const raw = localStorage.getItem(draftKey());
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" ? parsed : null;
  } catch {
    return null;
  }
}

function clearDraft() {
  try {
    localStorage.removeItem(draftKey());
  } catch {
    // ignore
  }
}

function showFeedback(msg, kind = "error") {
  const el = $("post-feedback");
  if (!el) return;
  el.textContent = msg || "";
  el.dataset.kind = msg ? kind : "";
}

function markMissing(el, msg) {
  document.querySelectorAll(".is-missing").forEach((x) => x.classList.remove("is-missing"));
  showFeedback(msg, "error");
  if (el) {
    el.classList.add("is-missing");
    el.scrollIntoView({ behavior: "smooth", block: "center" });
  }
}

function updateAiCounter() {
  const done = state.ai_attitude.filter((v) => v !== null && v !== undefined).length;
  const el = $("post-ai-progress");
  if (!el) return;
  el.textContent = `已评定 ${done} / 10`;
  el.className = `chip ${done === 10 ? "chip-success" : "chip-muted"}`;
}

function renderAiMatrix() {
  const root = $("post-ai-root");
  if (!root) return;
  const headerCols = AI_ATTITUDE_SCALE.map(
    (s) => `<th><span class="mx-num">${s.short}</span><small>${escapeHtml(s.label)}</small></th>`,
  ).join("");
  const bodyRows = AI_ATTITUDE_DIMENSIONS.map((dim) => {
    const dimRow = `<tr class="mx-dim-row"><td colspan="6">${escapeHtml(dim.title)}</td></tr>`;
    const rows = dim.items.map((item) => {
      const picked = state.ai_attitude[item.idx];
      const cells = AI_ATTITUDE_SCALE.map((s) => {
        const on = picked === s.value;
        return `
          <td class="mx-cell">
            <button type="button" class="mx-choice ${on ? "is-selected" : ""}"
              role="radio" aria-checked="${on}"
              data-ai-idx="${item.idx}" data-ai-val="${s.value}"
              aria-label="${escapeHtml(item.text)}：${escapeHtml(s.label)}">
              <span class="mx-dot" aria-hidden="true"></span>
              <span class="mx-mobile-label">${s.short} ${escapeHtml(s.label)}</span>
            </button>
          </td>`;
      }).join("");
      return `<tr class="mx-item-row" data-ai-row="${item.idx}"><td class="mx-stem">${escapeHtml(item.text)}</td>${cells}</tr>`;
    }).join("");
    return dimRow + rows;
  }).join("");

  root.innerHTML = `
    <table class="baseline-matrix matrix-5">
      <thead><tr><th class="mx-stem-col">陈述</th>${headerCols}</tr></thead>
      <tbody>${bodyRows}</tbody>
    </table>`;

  root.querySelectorAll("[data-ai-idx]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const idx = Number(btn.dataset.aiIdx);
      const val = Number(btn.dataset.aiVal);
      state.ai_attitude[idx] = val;
      const row = btn.closest("tr");
      row.classList.remove("is-missing");
      row.querySelectorAll(".mx-choice").forEach((b) => {
        const on = b === btn;
        b.classList.toggle("is-selected", on);
        b.setAttribute("aria-checked", String(on));
      });
      updateAiCounter();
      saveDraft();
    });
  });
}

function renderNrs() {
  const root = $("fatigue-nrs-root");
  if (!root) return;
  root.innerHTML = Array.from({ length: 11 }, (_, n) => {
    const on = state.fatigue_nrs === n;
    return `<button type="button" class="nrs-btn ${on ? "is-selected" : ""}" role="radio" aria-checked="${on}" data-nrs="${n}">${n}</button>`;
  }).join("");
  root.querySelectorAll("[data-nrs]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.fatigue_nrs = Number(btn.dataset.nrs);
      btn.closest(".is-missing")?.classList.remove("is-missing");
      renderNrs();
      saveDraft();
    });
  });
}

function renderPostRadios() {
  document.querySelectorAll("[data-post-radio]").forEach((box) => {
    const key = box.dataset.postRadio;
    let opts = POST_RADIOS[key] || [];
    if (key === "most_helpful" && !includeAiSection) {
      opts = opts.filter((o) => o.value !== AI_MOST_HELPFUL_VALUE);
      if (state.most_helpful === AI_MOST_HELPFUL_VALUE) {
        state.most_helpful = "";
      }
    }
    box.setAttribute("role", "radiogroup");
    box.innerHTML = opts.map((opt) => {
      const on = String(state[key] ?? "") === String(opt.value);
      return `<button type="button" class="bq-pill ${on ? "is-selected" : ""}" role="radio" aria-checked="${on}" data-val="${escapeHtml(opt.value)}">${escapeHtml(opt.label)}</button>`;
    }).join("");
    box.querySelectorAll(".bq-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        const raw = btn.dataset.val;
        const match = opts.find((o) => String(o.value) === raw);
        state[key] = match ? match.value : raw;
        btn.closest(".is-missing")?.classList.remove("is-missing");
        renderPostRadios();
        saveDraft();
      });
    });
  });
}

async function handleSubmit(e) {
  e.preventDefault();
  showFeedback("");
  document.querySelectorAll(".is-missing").forEach((x) => x.classList.remove("is-missing"));

  if (includeAiSection) {
    const missingAi = state.ai_attitude.findIndex((v) => v === null || v === undefined);
    if (missingAi >= 0) {
      markMissing(
        document.querySelector(`[data-ai-row="${missingAi}"]`),
        `AI 信任与态度量表第 ${missingAi + 1} 题尚未作答，请完成全部 10 题`,
      );
      return;
    }
  }
  const checks = [
    ["fatigue_nrs", "请选择此刻的整体疲劳感分数（0–10）"],
    ["eye_fatigue", "请选择当前眼睛酸胀 / 视觉疲劳程度"],
    ["focus_level", "请选择当前注意力集中程度"],
    ["fatigue_change", "请选择当前疲劳感变化"],
    ["perceived_gain", "请选择对甲状腺乳头状癌镜下特征辨认能力的提升程度"],
    ["test_confidence", "请选择对接下来独立完成「病理小测」的信心程度"],
    ["most_helpful", "请选择本阶段最有帮助的方面"],
    ["perceived_difficulty", "请选择对本次读片训练难度的感受"],
  ];
  for (const [key, msg] of checks) {
    if (state[key] === null || state[key] === undefined || state[key] === "") {
      markMissing(document.querySelector(`[data-field="${key}"]`), msg);
      return;
    }
  }

  const btn = $("post-submit-btn");
  btn.disabled = true;
  btn.textContent = "正在提交…";
  try {
    await apiPost("/api/teach/post-training", {
      ai_attitude: includeAiSection ? state.ai_attitude.map(Number) : null,
      fatigue_nrs: Number(state.fatigue_nrs),
      eye_fatigue: Number(state.eye_fatigue),
      focus_level: Number(state.focus_level),
      fatigue_change: state.fatigue_change,
      perceived_gain: Number(state.perceived_gain),
      test_confidence: Number(state.test_confidence),
      most_helpful: state.most_helpful,
      perceived_difficulty: state.perceived_difficulty,
      feedback_text: String(state.feedback_text || "").trim(),
    });
    clearDraft();
    showFeedback("提交成功，已为你解锁「病理小测」，正在返回工作台…", "success");
    window.location.href = "/";
  } catch (err) {
    showFeedback(err.message || "提交失败，请检查网络后重试", "error");
    btn.disabled = false;
    btn.textContent = "提交问卷，立即解锁「病理小测」";
  }
}

async function init() {
  let me = await fetchMe();
  if (!me) {
    window.location.href = "/login";
    return;
  }
  if (isProfileIncomplete(me)) me = await ensureProfileComplete(me);
  currentUser = me;
  if (me.role === "doctor" && !me.baseline_completed) {
    window.location.href = "/teach/baseline";
    return;
  }

  try {
    const existing = await apiGet("/api/teach/post-training");
    includeAiSection = existing?.include_ai_section !== false;
    if (existing?.completed) {
      $("post-already-done")?.classList.remove("hidden");
      if (existing.completed_at && $("post-done-meta")) {
        const dt = new Date(existing.completed_at).toLocaleString("zh-CN", { hour12: false });
        $("post-done-meta").textContent = `已于 ${dt} 完成阶段一后测问卷，阶段二「病理小测」已解锁。`;
      }
      return;
    }
  } catch (e) {
    if (e.status === 404) {
      window.location.href = "/";
      return;
    }
  }

  const draft = loadDraft();
  if (draft) {
    if (Array.isArray(draft.ai_attitude) && draft.ai_attitude.length === 10) {
      state.ai_attitude = draft.ai_attitude;
    }
    ["fatigue_nrs", "eye_fatigue", "focus_level", "fatigue_change", "perceived_gain", "test_confidence", "most_helpful", "perceived_difficulty", "feedback_text"].forEach((k) => {
      if (draft[k] !== undefined) state[k] = draft[k];
    });
  }

  if (includeAiSection) {
    renderAiMatrix();
    updateAiCounter();
  } else {
    $("post-ai-section")?.classList.add("hidden");
    const fatigueTitle = $("post-fatigue-title");
    if (fatigueTitle) {
      fatigueTitle.textContent = "一、当前疲劳感与状态评估";
      fatigueTitle.style.marginTop = "0";
    }
    const gainTitle = $("post-gain-title");
    if (gainTitle) gainTitle.textContent = "二、阶段一主观收获";
  }
  renderNrs();
  renderPostRadios();

  const ta = $("post-feedback-text");
  if (ta) {
    ta.value = state.feedback_text || "";
    ta.addEventListener("input", () => {
      state.feedback_text = ta.value;
      saveDraft();
    });
  }

  $("post-form")?.addEventListener("submit", handleSubmit);
  $("post-form")?.classList.remove("hidden");
}

init().catch((err) => {
  const shell = $("post-shell");
  if (shell) {
    shell.innerHTML = `<section class="panel"><h2>加载失败</h2><p class="brand-copy">${escapeHtml(err?.message || err)}</p></section>`;
  }
});

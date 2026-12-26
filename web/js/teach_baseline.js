// 受试者知情同意与基线信息表（教学评估站注册后首屏必填）
import { apiGet, apiPost, fetchMe } from "./api.js";
import { ensureProfileComplete, isProfileIncomplete } from "./profile.js";

const $ = (id) => document.getElementById(id);

const RADIO_OPTIONS = {
  gender: ["男", "女"],
  hukou: ["城镇", "农村"],
  grade: ["大一", "大二", "大三", "大四", "大五", "研究生阶段"],
  major: [
    "临床医学",
    "麻醉学",
    "医学影像学",
    "医学检验技术",
    "护理学",
    "药学",
    "预防医学",
    "口腔医学",
    "其他",
  ],
  pathology_status: ["未修读", "在修", "已修完"],
  pathology_score: ["85 分及以上", "75–84 分", "60–74 分", "记不清"],
  imaging_status: ["未修读", "在修", "已修完"],
  thyroid_learning: ["未接触", "学过部分章节", "系统学过"],
  stats_ebm_status: ["未修读", "在修", "已修完"],
  academic_rank: ["前 10%", "11%–30%", "31%–50%", "51%–70%", "70% 以后", "不清楚"],
  thyroid_fna_slides_viewed: ["0 张", "1–9 张", "≥10 张"],
  ptc_features_familiarity: [
    "完全没听说过",
    "听说过，但认不出来",
    "能辨认出部分",
    "能较准确辨认",
  ],
  microscope_experience: ["从未", "实验课看过", "自己独立阅片过"],
  research_experience: ["均未参加", "参加过 1 项", "参加过 2 项及以上"],
  eye_condition: ["正常", "近视或散光", "远视", "色弱或色盲", "其他眼病"],
  ai_usage_freq: ["从未使用", "每月数次", "每周 1–2 次", "每周 3 次及以上"],
  used_medical_imaging_ai: ["有", "无"],
  ai_main_purpose: ["学习查资料", "写作业/论文", "临床知识查询", "娱乐聊天"],
};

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

const CFQ_ITEMS = [
  "1. 你容易疲倦吗？",
  "2. 你需要更多的休息吗？",
  "3. 你感到困倦或昏昏欲睡吗？",
  "4. 你觉得开始做事情有困难吗？",
  "5. 你觉得精力不足吗？",
  "6. 你觉得体力下降吗？",
  "7. 你觉得自己虚弱吗？",
  "8. 你集中注意力有困难吗？",
  "9. 你说话时找词有困难吗？",
  "10. 你觉得记忆力不如平时吗？",
  "11. 你做事时容易出错吗？",
];

const CFQ_SCALE = [
  { value: 0, label: "比平时少" },
  { value: 1, label: "与平时差不多" },
  { value: 2, label: "比平时多" },
  { value: 3, label: "比平时多很多" },
];

let currentUser = null;
let currentStep = 1;
const state = {
  consent: { voluntary: false, randomization: false, independent: false },
  fields: {},
  ai_attitude: Array(10).fill(null),
  cfq_fatigue: Array(11).fill(null),
};

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

function draftKey() {
  return `thyromentor:baseline-draft:${currentUser?.id || "anon"}`;
}

function saveDraft() {
  try {
    localStorage.setItem(draftKey(), JSON.stringify({ step: currentStep, ...state }));
  } catch {
    // ignore quota / private mode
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

function showFeedback(step, msg, kind = "error") {
  const el = $(`step${step}-feedback`);
  if (!el) return;
  el.textContent = msg || "";
  el.dataset.kind = msg ? kind : "";
}

function clearFieldErrors() {
  document.querySelectorAll(".is-missing").forEach((el) => el.classList.remove("is-missing"));
}

function markMissing(el, step, msg) {
  clearFieldErrors();
  showFeedback(step, msg, "error");
  if (el) {
    el.classList.add("is-missing");
    el.scrollIntoView({ behavior: "smooth", block: "center" });
  }
}

function goStep(step) {
  currentStep = step;
  document.querySelectorAll(".baseline-step").forEach((sec) => {
    sec.classList.toggle("hidden", Number(sec.dataset.step) !== step);
  });
  document.querySelectorAll("[data-step-indicator]").forEach((li) => {
    const n = Number(li.dataset.stepIndicator);
    li.classList.toggle("is-active", n === step);
    li.classList.toggle("is-done", n < step);
  });
  saveDraft();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function syncConsentUI() {
  const keys = ["voluntary", "randomization", "independent"];
  keys.forEach((k) => {
    const cb = $(`consent-${k}`);
    if (!cb) return;
    cb.checked = Boolean(state.consent[k]);
    cb.closest(".consent-check-card")?.classList.toggle("is-checked", cb.checked);
  });
  const allOk = keys.every((k) => Boolean(state.consent[k]));
  const btn = $("step1-next-btn");
  if (btn) btn.disabled = !allOk;
}

function syncConditionals() {
  const showMajorOther = state.fields.major === "其他";
  $("major-other-wrap")?.classList.toggle("hidden", !showMajorOther);
  if (!showMajorOther) {
    state.fields.major_other = "";
    if ($("b-major-other")) $("b-major-other").value = "";
  }

  const showPathScore = state.fields.pathology_status === "已修完";
  $("pathology-score-wrap")?.classList.toggle("hidden", !showPathScore);
  if (!showPathScore) {
    state.fields.pathology_score = "";
    document.querySelectorAll('[data-radio-group="pathology_score"] .bq-pill').forEach((p) => {
      p.classList.remove("is-selected");
      p.setAttribute("aria-checked", "false");
    });
  }

  const hidePurpose = state.fields.ai_usage_freq === "从未使用";
  $("ai-purpose-wrap")?.classList.toggle("hidden", hidePurpose);
  if (hidePurpose) {
    state.fields.ai_main_purpose = "";
    document.querySelectorAll('[data-radio-group="ai_main_purpose"] .bq-pill').forEach((p) => {
      p.classList.remove("is-selected");
      p.setAttribute("aria-checked", "false");
    });
  }
}

function renderRadioGroups() {
  document.querySelectorAll("[data-radio-group]").forEach((container) => {
    const name = container.dataset.radioGroup;
    const options = RADIO_OPTIONS[name] || [];
    const current = state.fields[name] || "";
    container.setAttribute("role", "radiogroup");
    container.innerHTML = options.map((opt) => {
      const selected = current === opt;
      return `
        <button type="button" class="bq-pill ${selected ? "is-selected" : ""}"
          role="radio" aria-checked="${selected}" data-value="${escapeHtml(opt)}">
          ${escapeHtml(opt)}
        </button>`;
    }).join("");
    container.querySelectorAll(".bq-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.fields[name] = btn.dataset.value;
        container.querySelectorAll(".bq-pill").forEach((b) => {
          const on = b === btn;
          b.classList.toggle("is-selected", on);
          b.setAttribute("aria-checked", String(on));
        });
        btn.closest(".is-missing")?.classList.remove("is-missing");
        syncConditionals();
        saveDraft();
      });
    });
  });
}

function updateScaleCounters() {
  const attDone = state.ai_attitude.filter((v) => v !== null && v !== undefined).length;
  const cfqDone = state.cfq_fatigue.filter((v) => v !== null && v !== undefined).length;
  const attEl = $("ai-att-progress");
  if (attEl) {
    attEl.textContent = `已评定 ${attDone} / 10`;
    attEl.className = `chip ${attDone === 10 ? "chip-success" : "chip-muted"}`;
  }
  const cfqEl = $("cfq-progress");
  if (cfqEl) {
    cfqEl.textContent = `已评定 ${cfqDone} / 11`;
    cfqEl.className = `chip ${cfqDone === 11 ? "chip-success" : "chip-muted"}`;
  }
}

function renderAiAttitudeMatrix() {
  const root = $("ai-attitude-root");
  if (!root) return;
  const headerCols = AI_ATTITUDE_SCALE.map(
    (s) => `<th><span class="mx-num">${s.short}</span><small>${escapeHtml(s.label)}</small></th>`,
  ).join("");
  const bodyRows = AI_ATTITUDE_DIMENSIONS.map((dim) => {
    const dimRow = `<tr class="mx-dim-row"><td colspan="6">${escapeHtml(dim.title)}</td></tr>`;
    const itemRows = dim.items.map((item) => {
      const picked = state.ai_attitude[item.idx];
      const cells = AI_ATTITUDE_SCALE.map((s) => {
        const on = picked === s.value;
        return `
          <td class="mx-cell">
            <button type="button" class="mx-choice ${on ? "is-selected" : ""}"
              role="radio" aria-checked="${on}"
              data-scale="ai" data-idx="${item.idx}" data-val="${s.value}"
              aria-label="${escapeHtml(item.text)}：${escapeHtml(s.label)}">
              <span class="mx-dot" aria-hidden="true"></span>
              <span class="mx-mobile-label">${s.short} ${escapeHtml(s.label)}</span>
            </button>
          </td>`;
      }).join("");
      return `<tr class="mx-item-row ${picked !== null ? "is-answered" : ""}" data-scale-row="ai-${item.idx}"><td class="mx-stem">${escapeHtml(item.text)}</td>${cells}</tr>`;
    }).join("");
    return dimRow + itemRows;
  }).join("");

  root.innerHTML = `
    <table class="baseline-matrix matrix-5">
      <thead><tr><th class="mx-stem-col">陈述</th>${headerCols}</tr></thead>
      <tbody>${bodyRows}</tbody>
    </table>`;

  root.querySelectorAll('button[data-scale="ai"]').forEach((btn) => {
    btn.addEventListener("click", () => {
      const idx = Number(btn.dataset.idx);
      const val = Number(btn.dataset.val);
      state.ai_attitude[idx] = val;
      const row = btn.closest("tr");
      row.classList.add("is-answered");
      row.classList.remove("is-missing");
      row.querySelectorAll(".mx-choice").forEach((b) => {
        const on = b === btn;
        b.classList.toggle("is-selected", on);
        b.setAttribute("aria-checked", String(on));
      });
      updateScaleCounters();
      saveDraft();
    });
  });
}

function renderCfqMatrix() {
  const root = $("cfq-fatigue-root");
  if (!root) return;
  const headerCols = CFQ_SCALE.map(
    (s) => `<th><small>${escapeHtml(s.label)}</small></th>`,
  ).join("");
  const bodyRows = CFQ_ITEMS.map((text, idx) => {
    const picked = state.cfq_fatigue[idx];
    const cells = CFQ_SCALE.map((s) => {
      const on = picked === s.value;
      return `
        <td class="mx-cell">
          <button type="button" class="mx-choice ${on ? "is-selected" : ""}"
            role="radio" aria-checked="${on}"
            data-scale="cfq" data-idx="${idx}" data-val="${s.value}"
            aria-label="${escapeHtml(text)}：${escapeHtml(s.label)}">
            <span class="mx-dot" aria-hidden="true"></span>
            <span class="mx-mobile-label">${escapeHtml(s.label)}</span>
          </button>
        </td>`;
    }).join("");
    return `<tr class="mx-item-row ${picked !== null ? "is-answered" : ""}" data-scale-row="cfq-${idx}"><td class="mx-stem">${escapeHtml(text)}</td>${cells}</tr>`;
  }).join("");

  root.innerHTML = `
    <table class="baseline-matrix matrix-4">
      <thead><tr><th class="mx-stem-col">描述</th>${headerCols}</tr></thead>
      <tbody>${bodyRows}</tbody>
    </table>`;

  root.querySelectorAll('button[data-scale="cfq"]').forEach((btn) => {
    btn.addEventListener("click", () => {
      const idx = Number(btn.dataset.idx);
      const val = Number(btn.dataset.val);
      state.cfq_fatigue[idx] = val;
      const row = btn.closest("tr");
      row.classList.add("is-answered");
      row.classList.remove("is-missing");
      row.querySelectorAll(".mx-choice").forEach((b) => {
        const on = b === btn;
        b.classList.toggle("is-selected", on);
        b.setAttribute("aria-checked", String(on));
      });
      updateScaleCounters();
      saveDraft();
    });
  });
}

function syncTextInputsFromState() {
  const map = {
    "b-name": "name",
    "b-school": "school",
    "b-age": "age",
    "b-major-other": "major_other",
    "b-class": "class_name",
  };
  for (const [id, key] of Object.entries(map)) {
    const el = $(id);
    if (!el) continue;
    el.value = state.fields[key] ?? "";
    el.addEventListener("input", () => {
      state.fields[key] = el.value;
      el.closest(".is-missing")?.classList.remove("is-missing");
      saveDraft();
    });
  }
}

function validateStep2() {
  showFeedback(2, "");
  clearFieldErrors();
  const required = [
    ["name", "请填写姓名"],
    ["school", "请填写就读院校"],
    ["gender", "请选择性别"],
    ["age", "请填写有效年龄（14–80 周岁）"],
    ["hukou", "请选择户籍"],
    ["grade", "请选择年级"],
    ["major", "请选择专业"],
  ];
  for (const [key, msg] of required) {
    const val = String(state.fields[key] ?? "").trim();
    if (!val) {
      markMissing(document.querySelector(`[data-field="${key}"]`), 2, msg);
      return false;
    }
    if (key === "age") {
      const ageNum = Number(val);
      if (!Number.isInteger(ageNum) || ageNum < 14 || ageNum > 80) {
        markMissing(document.querySelector('[data-field="age"]'), 2, msg);
        return false;
      }
    }
  }
  if (state.fields.major === "其他" && !String(state.fields.major_other ?? "").trim()) {
    markMissing($("major-other-wrap"), 2, "选择「其他」专业时请填写具体专业名称");
    return false;
  }
  const rest = [
    ["class_name", "请填写具体班级"],
    ["pathology_status", "请选择病理学修读状态"],
    ["imaging_status", "请选择医学影像学 / 超声诊断学修读状态"],
    ["thyroid_learning", "请选择甲状腺 / 内分泌内容学习程度"],
    ["stats_ebm_status", "请选择医学统计学 / 循证医学修读状态"],
    ["academic_rank", "请选择学习成绩在专业中的大致位置"],
    ["thyroid_fna_slides_viewed", "请选择既往甲状腺 FNA 涂片阅片量"],
    ["ptc_features_familiarity", "请选择对甲状腺乳头状癌典型镜下特征的认识程度"],
    ["microscope_experience", "请选择是否在显微镜下看过病理切片"],
    ["research_experience", "请选择是否参加过科研项目 / 大创 / 学科竞赛"],
    ["eye_condition", "请选择眼睛情况"],
  ];
  for (const [key, msg] of rest) {
    if (key === "imaging_status" && state.fields.pathology_status === "已修完" && !state.fields.pathology_score) {
      markMissing($("pathology-score-wrap"), 2, "病理学已修完者请选择成绩大致档位");
      return false;
    }
    const val = String(state.fields[key] ?? "").trim();
    if (!val) {
      markMissing(document.querySelector(`[data-field="${key}"]`), 2, msg);
      return false;
    }
  }
  return true;
}

function validateStep3() {
  showFeedback(3, "");
  clearFieldErrors();
  if (!state.fields.ai_usage_freq) {
    markMissing(document.querySelector('[data-field="ai_usage_freq"]'), 3, "请选择 AI 工具使用频率");
    return false;
  }
  if (!state.fields.used_medical_imaging_ai) {
    markMissing(document.querySelector('[data-field="used_medical_imaging_ai"]'), 3, "请选择是否用过医学影像 AI 辅助系统");
    return false;
  }
  if (state.fields.ai_usage_freq !== "从未使用" && !state.fields.ai_main_purpose) {
    markMissing(document.querySelector('[data-field="ai_main_purpose"]'), 3, "请选择使用 AI 工具的主要用途");
    return false;
  }
  const missingAi = state.ai_attitude.findIndex((v) => v === null || v === undefined);
  if (missingAi >= 0) {
    markMissing(
      document.querySelector(`[data-scale-row="ai-${missingAi}"]`),
      3,
      `人工智能使用态度量表第 ${missingAi + 1} 题尚未作答，请完成全部 10 题`,
    );
    return false;
  }
  const missingCfq = state.cfq_fatigue.findIndex((v) => v === null || v === undefined);
  if (missingCfq >= 0) {
    markMissing(
      document.querySelector(`[data-scale-row="cfq-${missingCfq}"]`),
      3,
      `最近一周疲劳情况量表第 ${missingCfq + 1} 题尚未作答，请完成全部 11 题`,
    );
    return false;
  }
  return true;
}

async function handleSubmit(e) {
  e.preventDefault();
  if (!validateStep3()) return;
  const btn = $("baseline-submit-btn");
  btn.disabled = true;
  btn.textContent = "正在提交…";
  showFeedback(3, "");

  const payload = {
    consent: { ...state.consent },
    name: String(state.fields.name || "").trim(),
    school: String(state.fields.school || "").trim(),
    gender: state.fields.gender,
    age: Number(state.fields.age),
    hukou: state.fields.hukou,
    grade: state.fields.grade,
    major: state.fields.major,
    major_other: state.fields.major === "其他" ? String(state.fields.major_other || "").trim() : null,
    class_name: String(state.fields.class_name || "").trim(),
    pathology_status: state.fields.pathology_status,
    pathology_score: state.fields.pathology_status === "已修完" ? state.fields.pathology_score : null,
    imaging_status: state.fields.imaging_status,
    thyroid_learning: state.fields.thyroid_learning,
    stats_ebm_status: state.fields.stats_ebm_status,
    ai_usage_freq: state.fields.ai_usage_freq,
    used_medical_imaging_ai: state.fields.used_medical_imaging_ai,
    ai_main_purpose: state.fields.ai_usage_freq === "从未使用" ? null : state.fields.ai_main_purpose,
    ai_attitude: state.ai_attitude.map(Number),
    academic_rank: state.fields.academic_rank,
    thyroid_fna_slides_viewed: state.fields.thyroid_fna_slides_viewed,
    ptc_features_familiarity: state.fields.ptc_features_familiarity,
    microscope_experience: state.fields.microscope_experience,
    research_experience: state.fields.research_experience,
    eye_condition: state.fields.eye_condition,
    cfq_fatigue: state.cfq_fatigue.map(Number),
  };

  try {
    await apiPost("/api/teach/baseline", payload);
    clearDraft();
    showFeedback(3, "提交成功，正在进入阅片教学…", "success");
    window.location.replace("/teach/guide");
  } catch (err) {
    showFeedback(3, err.message || "提交失败，请检查网络后重试", "error");
    btn.disabled = false;
    btn.textContent = "提交基线信息，进入阅片教学";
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

  try {
    const existing = await apiGet("/api/teach/baseline");
    if (existing?.completed) {
      $("baseline-stepper")?.classList.add("hidden");
      $("baseline-already-done")?.classList.remove("hidden");
      if (existing.completed_at && $("baseline-done-meta")) {
        const dt = new Date(existing.completed_at).toLocaleString("zh-CN", { hour12: false });
        $("baseline-done-meta").textContent = `已于 ${dt} 完成知情同意与基线信息填写，现在可以直接进入图像判读工作台。`;
      }
      return;
    }
  } catch (e) {
    if (e.status === 404) {
      window.location.href = "/";
      return;
    }
  }

  // 从注册资料预填姓名与院校（跳过精简注册占位值），再叠加本机未提交草稿
  state.fields.name = me.display_name && me.display_name !== me.username ? me.display_name : "";
  state.fields.school = me.work_hospital && me.work_hospital !== "待基线表填写" ? me.work_hospital : "";
  const draft = loadDraft();
  if (draft) {
    if (draft.consent) Object.assign(state.consent, draft.consent);
    if (draft.fields) Object.assign(state.fields, draft.fields);
    // The old HE item cannot establish prior FNA experience.
    delete state.fields.thyroid_slides_viewed;
    if (Array.isArray(draft.ai_attitude) && draft.ai_attitude.length === 10) {
      state.ai_attitude = draft.ai_attitude;
    }
    if (Array.isArray(draft.cfq_fatigue) && draft.cfq_fatigue.length === 11) {
      state.cfq_fatigue = draft.cfq_fatigue;
    }
    if (draft.step && [1, 2, 3].includes(Number(draft.step)) && state.consent.voluntary && state.consent.randomization && state.consent.independent) {
      currentStep = Number(draft.step);
      if (currentStep === 3 && !state.fields.thyroid_fna_slides_viewed) currentStep = 2;
    }
  }

  ["voluntary", "randomization", "independent"].forEach((k) => {
    $(`consent-${k}`)?.addEventListener("change", (e) => {
      state.consent[k] = e.target.checked;
      syncConsentUI();
      saveDraft();
    });
  });

  syncConsentUI();
  renderRadioGroups();
  syncTextInputsFromState();
  syncConditionals();
  renderAiAttitudeMatrix();
  renderCfqMatrix();
  updateScaleCounters();

  $("step1-next-btn")?.addEventListener("click", () => goStep(2));
  $("step2-prev-btn")?.addEventListener("click", () => goStep(1));
  $("step2-next-btn")?.addEventListener("click", () => {
    if (validateStep2()) goStep(3);
  });
  $("step3-prev-btn")?.addEventListener("click", () => goStep(2));
  $("baseline-form")?.addEventListener("submit", handleSubmit);
  $("baseline-form")?.classList.remove("hidden");
  goStep(currentStep);
}

init().catch((err) => {
  const shell = $("baseline-shell");
  if (shell) {
    shell.innerHTML = `<section class="panel"><h2>加载失败</h2><p class="brand-copy">${escapeHtml(err?.message || err)}</p></section>`;
  }
});

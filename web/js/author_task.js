// 研究/教学任务图像集与题目存储管理：上传图像（SHA-256 去重）+ 参考标准 + 离线 AI 建议导入与分页检索
import { apiGet, apiPatch, apiPut, apiDelete } from "./api.js";
import { requireLoggedInWithProfile } from "./profile.js";
import { applyTeachingSiteChrome } from "./site_brand.js";
import {
  MAX_PENDING_PREVIEW_ROWS,
  clearPendingItems,
  createPendingItem,
  nextUploadChunk,
  pendingPreviewHtml,
  revokePendingItem,
  uploadQuestionChunk,
} from "./upload_batches.js";

const code = decodeURIComponent(location.pathname.split("/").filter(Boolean).pop() || "");
const $ = (id) => document.getElementById(id);
const PAGE_SIZE = 40;

let isTeaching = false;
let task = null;
let questions = [];
let aiMap = new Map(); // question_id -> AiSuggestionAdminItem
const pending = new Map();
let pendingSeq = 0;
let isUploading = false;
let currentPage = 1;

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

function setFeedback(id, text, kind = "error") {
  const el = $(id);
  if (!el) return;
  el.textContent = text || "";
  el.dataset.kind = kind;
}

function clearPending() {
  clearPendingItems(pending.values());
  pending.clear();
}

async function ensureAuthor() {
  const me = await requireLoggedInWithProfile();
  if (!me) return null;
  if (me.role !== "author" && me.role !== "admin") {
    document.querySelector("main").innerHTML = `<section class="panel"><h2>权限不足</h2></section>`;
    return null;
  }
  return me;
}

async function loadTask() {
  task = await apiGet(`/api/tasks/${encodeURIComponent(code)}/admin`);
  if ($("task-name")) $("task-name").textContent = task.name;
  if ($("task-meta")) {
    $("task-meta").innerHTML = `编码 <code>${escapeHtml(task.code)}</code> · 共 ${task.n_questions} 张图像（${task.n_batches || 1} 批） · 判读选项 ${task.answer_options.map(escapeHtml).join(" / ")}`;
  }
  const chip = $("publish-chip");
  chip.textContent = task.is_published ? "已发布" : "草稿";
  chip.className = "chip " + (task.is_published ? "chip-success" : "chip-muted");
}

async function loadAiStorage() {
  if (!isTeaching) return;
  const panel = $("teach-ai-storage-panel");
  panel?.classList.remove("hidden");
  $("q-filter-ai-wrap")?.classList.remove("hidden");
  const exportLink = $("ai-export-json-link");
  if (exportLink) {
    exportLink.href = `/api/teach/tasks/${encodeURIComponent(code)}/ai-suggestions/export.json`;
    exportLink.download = `${code}-ai-suggestions.json`;
  }
  try {
    const [cov, items] = await Promise.all([
      apiGet(`/api/teach/tasks/${encodeURIComponent(code)}/ai-suggestions`),
      apiGet(`/api/teach/tasks/${encodeURIComponent(code)}/ai-suggestions/items`),
    ]);
    aiMap = new Map((items || []).map((item) => [item.question_id, item]));
    const chip = $("ai-coverage-chip");
    if (chip) {
      chip.textContent = `已存 AI ${cov.with_ai} / ${cov.total} 题`;
      chip.className = `chip ${cov.with_ai >= cov.total && cov.total > 0 ? "chip-ai" : "chip-muted"}`;
    }
    const desc = $("ai-coverage-desc");
    if (desc) {
      const models = cov.model_names?.length ? cov.model_names.join(", ") : "尚未导入";
      const versions = cov.prompt_versions?.length ? `（版本：${cov.prompt_versions.join(", ")}）` : "";
      desc.textContent = `模型：${models}${versions} · 已存储 ${cov.with_ai}/${cov.total} 题 · 已被学员查看并锁定防篡改 ${cov.locked || 0} 题。`;
    }
  } catch (e) {
    setFeedback("ai-import-feedback", `读取 AI 存储状态失败：${e.message || e}`);
  }
}

function populateQuestionFilters() {
  const batchSelect = $("q-filter-batch");
  const gtSelect = $("q-filter-gt");
  if (batchSelect) {
    const prev = batchSelect.value || "all";
    const batches = [...new Set(questions.map((q) => Number(q.batch_index || 0)))].sort((a, b) => a - b);
    batchSelect.innerHTML = `<option value="all">全部批次 (${batches.length || 1})</option>`
      + batches.map((b) => `<option value="${b}">第 ${b + 1} 批</option>`).join("");
    if ([...batchSelect.options].some((o) => o.value === prev)) batchSelect.value = prev;
  }
  if (gtSelect && task) {
    const prev = gtSelect.value || "all";
    gtSelect.innerHTML = `<option value="all">全部标准</option>`
      + task.answer_options.map((o) => `<option value="${escapeHtml(o)}">${escapeHtml(o)}</option>`).join("");
    if ([...gtSelect.options].some((o) => o.value === prev)) gtSelect.value = prev;
  }
}

function getFilteredQuestions() {
  const batchVal = $("q-filter-batch")?.value || "all";
  const gtVal = $("q-filter-gt")?.value || "all";
  const aiVal = $("q-filter-ai")?.value || "all";
  const query = ($("q-filter-query")?.value || "").trim().toLowerCase();

  return questions.filter((q) => {
    if (batchVal !== "all" && Number(q.batch_index || 0) !== Number(batchVal)) return false;
    if (gtVal !== "all" && q.ground_truth !== gtVal) return false;
    if (isTeaching && aiVal !== "all") {
      const ai = aiMap.get(q.id);
      if (aiVal === "has_ai" && !ai) return false;
      if (aiVal === "no_ai" && ai) return false;
      if (aiVal === "locked" && !ai?.locked) return false;
    }
    if (query) {
      const hay = `${q.id} #${q.order_index + 1} ${q.note || ""} ${q.image_sha256 || ""}`.toLowerCase();
      if (!hay.includes(query)) return false;
    }
    return true;
  });
}

function renderPager(elId, totalFiltered, totalPages) {
  const el = $(elId);
  if (!el) return;
  if (totalFiltered <= PAGE_SIZE) {
    el.innerHTML = totalFiltered
      ? `<span class="pager-info">当前匹配 ${totalFiltered} 张图像</span>`
      : "";
    return;
  }
  const start = (currentPage - 1) * PAGE_SIZE + 1;
  const end = Math.min(totalFiltered, currentPage * PAGE_SIZE);
  el.innerHTML = `
    <span class="pager-info">显示第 ${start}–${end} / 共 ${totalFiltered} 张（第 ${currentPage}/${totalPages} 页）</span>
    <div class="actions">
      <button type="button" class="btn" data-page="${currentPage - 1}" ${currentPage <= 1 ? "disabled" : ""}>上一页</button>
      <button type="button" class="btn" data-page="${currentPage + 1}" ${currentPage >= totalPages ? "disabled" : ""}>下一页</button>
    </div>`;
  el.querySelectorAll("button[data-page]").forEach((btn) => {
    btn.addEventListener("click", () => {
      currentPage = Number(btn.dataset.page);
      renderQuestionsView();
    });
  });
}

function renderAiBadgeForQuestion(q) {
  if (!isTeaching) return "";
  const ai = aiMap.get(q.id);
  if (!ai) {
    return `<p class="q-ai-status is-missing">AI 建议：未导入</p>`;
  }
  const lockText = ai.locked ? "已读锁定" : "可更新";
  return `
    <div class="q-ai-status is-ready">
      <span>AI：<strong>${escapeHtml(ai.suggested_label)}</strong></span>
      <small>${lockText}</small>
    </div>`;
}

function renderQuestionsView() {
  $("q-count").textContent = String(questions.length);
  if (!questions.length) {
    $("questions-pager-top").innerHTML = "";
    $("questions-pager-bottom").innerHTML = "";
    $("questions-list").innerHTML = `<p class="brand-copy">还没有图像，先在上方上传一些图像吧。</p>`;
    return;
  }

  const filtered = getFilteredQuestions();
  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  if (currentPage > totalPages) currentPage = totalPages;
  if (currentPage < 1) currentPage = 1;

  renderPager("questions-pager-top", filtered.length, totalPages);
  renderPager("questions-pager-bottom", filtered.length, totalPages);

  if (!filtered.length) {
    $("questions-list").innerHTML = `<p class="brand-copy">当前筛选条件下无匹配题目。</p>`;
    return;
  }

  const slice = filtered.slice((currentPage - 1) * PAGE_SIZE, currentPage * PAGE_SIZE);
  const opts = task.answer_options;
  $("questions-list").innerHTML = slice.map((q) => `
    <article class="question-card" data-id="${q.id}">
      <img src="${escapeHtml(q.image_url)}" loading="lazy" alt="题目图像">
      <div class="question-card-body">
        <div class="q-card-meta">
          <p class="eyebrow">第 ${q.order_index + 1} 题 · 批次 ${(q.batch_index || 0) + 1}</p>
          <button type="button" class="sha-chip" data-sha="${escapeHtml(q.image_sha256)}" title="点击复制完整 SHA-256 哈希">SHA ${escapeHtml((q.image_sha256 || "").slice(0, 8))}…</button>
        </div>
        ${renderAiBadgeForQuestion(q)}
        <label class="field">
          <span>参考标准</span>
          <select data-role="gt">
            ${opts.map((o) => `<option value="${escapeHtml(o)}" ${o === q.ground_truth ? "selected" : ""}>${escapeHtml(o)}</option>`).join("")}
          </select>
        </label>
        <label class="field">
          <span>序号</span>
          <input type="number" data-role="order" value="${q.order_index}">
        </label>
        <label class="field">
          <span>备注</span>
          <input type="text" data-role="note" value="${escapeHtml(q.note ?? "")}">
        </label>
        <div class="actions">
          <button class="btn" data-role="save">保存</button>
          <button class="btn btn-danger" data-role="del">删除</button>
        </div>
        <p class="feedback" data-role="feedback"></p>
      </div>
    </article>`).join("");

  $("questions-list").querySelectorAll(".sha-chip").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(btn.dataset.sha);
        const orig = btn.textContent;
        btn.textContent = "已复制哈希";
        setTimeout(() => { btn.textContent = orig; }, 1200);
      } catch {
        // clipboard unavailable
      }
    });
  });

  $("questions-list").querySelectorAll(".question-card").forEach((card) => {
    const id = Number(card.dataset.id);
    const fb = card.querySelector('[data-role="feedback"]');
    card.querySelector('[data-role="save"]').addEventListener("click", async () => {
      fb.textContent = "";
      try {
        const updated = await apiPatch(`/api/questions/${id}`, {
          ground_truth: card.querySelector('[data-role="gt"]').value,
          order_index: Number(card.querySelector('[data-role="order"]').value),
          note: card.querySelector('[data-role="note"]').value,
        });
        const idx = questions.findIndex((item) => item.id === id);
        if (idx >= 0 && updated) questions[idx] = updated;
        fb.dataset.kind = "success";
        fb.textContent = "已保存";
      } catch (e) { fb.dataset.kind = "error"; fb.textContent = e.message; }
    });
    card.querySelector('[data-role="del"]').addEventListener("click", async () => {
      if (!confirm("确认移除此图像？（软删除不会破坏历史提交记录）")) return;
      try {
        await apiDelete(`/api/questions/${id}`);
        await loadQuestions();
        await loadAiStorage();
      } catch (e) { fb.dataset.kind = "error"; fb.textContent = e.message; }
    });
  });
}

async function loadQuestions() {
  questions = await apiGet(`/api/tasks/${encodeURIComponent(code)}/questions`);
  populateQuestionFilters();
  renderQuestionsView();
}

function renderPending() {
  if (!task) return;
  const opts = task.answer_options;
  const root = $("pending-list");
  if (!pending.size) {
    root.innerHTML = "";
    $("upload-btn").disabled = true;
    $("clear-btn").disabled = true;
    return;
  }
  const entries = [...pending.entries()];
  root.innerHTML = entries.map(([key, item], index) => `
    <div class="pending-row" data-key="${key}">
      ${pendingPreviewHtml(item, index)}
      <div class="pending-row-body">
        <strong>${escapeHtml(item.file.name)}</strong>
        <span class="brand-copy">${(item.file.size / 1024).toFixed(1)} KB</span>
        <select data-role="gt">
          ${opts.map((o) => `<option value="${escapeHtml(o)}" ${o === item.gt ? "selected" : ""}>${escapeHtml(o)}</option>`).join("")}
        </select>
      </div>
      <button class="btn" data-role="rm">移除</button>
    </div>
  `).join("") + (entries.length > MAX_PENDING_PREVIEW_ROWS
    ? `<p class="brand-copy">已选择 ${entries.length} 张图像；为保持页面流畅，仅前 ${MAX_PENDING_PREVIEW_ROWS} 张显示缩略图。</p>`
    : "");
  root.querySelectorAll(".pending-row").forEach((row) => {
    const key = row.dataset.key;
    row.querySelector('[data-role="gt"]').addEventListener("change", (e) => {
      pending.get(key).gt = e.target.value;
    });
    row.querySelector('[data-role="rm"]').addEventListener("click", () => {
      const item = pending.get(key);
      revokePendingItem(item);
      pending.delete(key);
      renderPending();
    });
  });
  $("upload-btn").disabled = isUploading;
  $("clear-btn").disabled = isUploading;
}

function addFiles(fileList) {
  if (!task) return;
  const defaultOpt = task.answer_options[0];
  for (const f of fileList) {
    if (!f.type.startsWith("image/")) continue;
    pending.set(`p${++pendingSeq}`, createPendingItem(f, defaultOpt));
  }
  renderPending();
}

async function submitAiSuggestionsJson(rawText) {
  setFeedback("ai-import-feedback", "正在校验并导入 AI 建议…", "muted");
  let payload;
  try {
    payload = JSON.parse(rawText);
  } catch (err) {
    setFeedback("ai-import-feedback", `JSON 格式有误：${err.message}`);
    return;
  }
  try {
    const res = await apiPut(`/api/teach/tasks/${encodeURIComponent(code)}/ai-suggestions`, payload);
    const parts = [`新增 ${res.created} 条`, `更新 ${res.updated} 条`];
    if (res.locked?.length) parts.push(`已读防篡改跳过 ${res.locked.length} 条`);
    if (res.not_found?.length) parts.push(`未匹配题目 ${res.not_found.length} 条`);
    setFeedback("ai-import-feedback", `导入完成：${parts.join(" · ")}`, "success");
    await loadAiStorage();
    renderQuestionsView();
  } catch (err) {
    setFeedback("ai-import-feedback", err.message || "导入失败");
  }
}

function downloadAiTemplate() {
  const sampleQ = questions[0];
  const firstOpt = task?.answer_options?.[0] || "倾向不是癌";
  const probs = task?.answer_options?.length
    ? Object.fromEntries(task.answer_options.map((opt, idx) => [
      opt,
      idx === 0 ? 0.6 : Number((0.4 / Math.max(1, task.answer_options.length - 1)).toFixed(4)),
    ]))
    : undefined;
  const template = {
    model_name: "ThyroMentor",
    source_kind: "classifier",
    prompt_version: "v1",
    items: [
      {
        ...(sampleQ ? { question_id: sampleQ.id, image_sha256: sampleQ.image_sha256 } : { question_id: 1 }),
        suggested_label: firstOpt,
        confidence_level: "medium",
        features: ["细胞单层平铺排列", "未见典型核内假包涵体"],
        rationale: "整体核异型性轻微，倾向良性滤泡上皮病变。",
        ...(probs ? { probabilities: probs } : {}),
      },
    ],
  };
  const blob = new Blob([JSON.stringify(template, null, 2)], { type: "application/json;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${code}-ai-template.json`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1200);
}

function bindControls() {
  const zone = $("drop-zone");
  $("pick-btn").addEventListener("click", () => $("file-input").click());
  $("file-input").addEventListener("change", (e) => addFiles(e.target.files));
  zone.addEventListener("dragover", (e) => { e.preventDefault(); zone.classList.add("drag-over"); });
  zone.addEventListener("dragleave", () => zone.classList.remove("drag-over"));
  zone.addEventListener("drop", (e) => {
    e.preventDefault();
    zone.classList.remove("drag-over");
    addFiles(e.dataTransfer.files);
  });
  $("clear-btn").addEventListener("click", () => { clearPending(); renderPending(); });
  $("upload-btn").addEventListener("click", doUpload);
  $("toggle-publish-btn").addEventListener("click", togglePublish);

  ["q-filter-batch", "q-filter-gt", "q-filter-ai"].forEach((id) => {
    $(id)?.addEventListener("change", () => {
      currentPage = 1;
      renderQuestionsView();
    });
  });
  $("q-filter-query")?.addEventListener("input", () => {
    currentPage = 1;
    renderQuestionsView();
  });

  $("ai-import-file-btn")?.addEventListener("click", () => $("ai-json-file")?.click());
  $("ai-json-file")?.addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    e.target.value = "";
    await submitAiSuggestionsJson(text);
  });
  $("ai-toggle-paste-btn")?.addEventListener("click", () => {
    $("ai-paste-box")?.classList.toggle("hidden");
  });
  $("ai-paste-submit-btn")?.addEventListener("click", () => {
    const raw = $("ai-json-textarea")?.value.trim();
    if (!raw) {
      setFeedback("ai-import-feedback", "请先粘贴 JSON 内容");
      return;
    }
    submitAiSuggestionsJson(raw);
  });
  $("ai-template-btn")?.addEventListener("click", downloadAiTemplate);
}

async function doUpload() {
  setFeedback("upload-feedback", "");
  if (!pending.size) return;
  const total = pending.size;
  let uploaded = 0;
  isUploading = true;
  renderPending();
  try {
    while (pending.size) {
      const chunk = nextUploadChunk(pending);
      setFeedback(
        "upload-feedback",
        `正在上传 ${uploaded + 1}-${uploaded + chunk.length} / ${total} 张图像…`,
        "success",
      );
      await uploadQuestionChunk(code, chunk);
      for (const [key, item] of chunk) {
        revokePendingItem(item);
        pending.delete(key);
      }
      uploaded += chunk.length;
      renderPending();
    }
    setFeedback("upload-feedback", `图像上传完成，共 ${uploaded} 张（自动完成 SHA-256 校验存储）`, "success");
    await loadTask();
    await loadAiStorage();
    await loadQuestions();
  } catch (err) {
    if (uploaded > 0) {
      await loadTask();
      await loadAiStorage();
      await loadQuestions();
    }
    setFeedback(
      "upload-feedback",
      `已上传 ${uploaded} / ${total} 张，剩余 ${pending.size} 张可重试。${err.message || "上传失败"}`,
    );
  } finally {
    isUploading = false;
    renderPending();
  }
}

async function togglePublish() {
  try {
    await apiPatch(`/api/tasks/${encodeURIComponent(code)}`, { is_published: !task.is_published });
    await loadTask();
  } catch (e) { alert(e.message); }
}

(async function init() {
  isTeaching = await applyTeachingSiteChrome({ page: "author_task" });
  if (!(await ensureAuthor())) return;
  try {
    await loadTask();
    bindControls();
    await loadAiStorage();
    await loadQuestions();
  } catch (e) {
    document.querySelector("main").innerHTML = `<section class="panel"><h2>加载失败</h2><p>${escapeHtml(e.message)}</p></section>`;
  }
})();

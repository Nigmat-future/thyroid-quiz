// 教学站作答页：左侧任务进度栏可折叠成窄栏，把宽度让给答题区。默认折叠，记住学员的选择。
// 只在多栏布局（> 1000px）生效；单列布局下进度栏是底部抽屉，由 teach_sheet.js 管。
const KEY = "thyromentor.sideCollapsed";
const shell = document.getElementById("quiz-shell");
const rail = document.getElementById("side-rail");
const collapseBtn = document.getElementById("side-collapse");

function readPref() {
  try {
    const v = localStorage.getItem(KEY);
    return v === null ? true : v === "1";
  } catch {
    return true;
  }
}

function writePref(collapsed) {
  try {
    localStorage.setItem(KEY, collapsed ? "1" : "0");
  } catch {
    // 隐私模式等情况下存不了，就只在本页生效
  }
}

function apply(collapsed) {
  if (!shell) return;
  shell.classList.toggle("side-collapsed", collapsed);
  rail?.setAttribute("aria-expanded", collapsed ? "false" : "true");
  collapseBtn?.setAttribute("aria-expanded", collapsed ? "false" : "true");
}

function setCollapsed(collapsed) {
  apply(collapsed);
  writePref(collapsed);
}

function isTyping(target) {
  const tag = target?.tagName?.toLowerCase();
  if (tag === "input" && ["radio", "checkbox"].includes(String(target.type).toLowerCase())) return false;
  return tag === "input" || tag === "textarea" || tag === "select" || target?.isContentEditable;
}

apply(readPref());

// 单列布局（手机/平板竖屏）：五档选项挪进底部操作条（拇指区），图片与选项同屏，不用来回滑动。
const narrow = window.matchMedia?.("(max-width: 1000px)");
const dockSlot = document.getElementById("dock-answer-slot");
const answerBlock = document.querySelector(".answer-block");

function placeAnswerOptions() {
  const options = document.getElementById("answer-options");
  if (!options || !dockSlot || !answerBlock) return;
  const target = narrow?.matches ? dockSlot : answerBlock;
  if (options.parentElement !== target) target.appendChild(options);
  document.body.classList.toggle("dock-answers", Boolean(narrow?.matches));
}

placeAnswerOptions();
narrow?.addEventListener?.("change", placeAnswerOptions);
rail?.addEventListener("click", () => setCollapsed(false));
collapseBtn?.addEventListener("click", () => setCollapsed(true));
document.addEventListener("keydown", (e) => {
  if (e.key !== "[" || e.altKey || e.ctrlKey || e.metaKey || isTyping(e.target)) return;
  if (document.querySelector(".modal:not(.hidden), .lightbox:not(.hidden), dialog[open]")) return;
  if (window.matchMedia?.("(max-width: 1000px)").matches) return;
  e.preventDefault();
  setCollapsed(!shell?.classList.contains("side-collapsed"));
});

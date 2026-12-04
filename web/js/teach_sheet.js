// 单列布局（手机、窄屏）下，“任务进度与题目导航”收进底部抽屉；三栏时它就是左侧栏，这里什么都不做。
const sheet = document.getElementById("quiz-sidebar");
const toggle = document.getElementById("nav-toggle");
const backdrop = document.getElementById("sheet-backdrop");
const grabber = document.getElementById("sheet-grabber");

function isOpen() {
  return document.body.classList.contains("sheet-open");
}

function setOpen(open) {
  if (open === isOpen()) return;
  document.body.classList.toggle("sheet-open", open);
  if (sheet) sheet.style.transform = "";
  toggle?.setAttribute("aria-expanded", String(open));
  if (open) {
    sheet?.focus({ preventScroll: true });
    const activePill = sheet?.querySelector(".nav-pill.active");
    activePill?.scrollIntoView?.({ block: "nearest" });
  } else {
    toggle?.focus({ preventScroll: true });
  }
}

toggle?.addEventListener("click", () => setOpen(!isOpen()));
backdrop?.addEventListener("click", () => setOpen(false));
document.getElementById("sheet-close")?.addEventListener("click", () => setOpen(false));

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && isOpen()) setOpen(false);
});

// 在抽屉里点了题号就是要去那道题：跳过去并收起。
sheet?.addEventListener("click", (event) => {
  if (event.target.closest(".nav-pill")) setOpen(false);
});

// 抽屉里的“立即保存 / 提交”是操作条上同名按钮的替身（那两个按钮在单列布局下不显示）。
document.querySelectorAll("[data-proxy]").forEach((button) => {
  button.addEventListener("click", () => {
    setOpen(false);
    document.getElementById(button.dataset.proxy)?.click();
  });
});

// 手机端顶部把手下滑收起抽屉
let dragStartY = null;
grabber?.addEventListener("pointerdown", (e) => {
  if (!isOpen()) return;
  dragStartY = e.clientY;
  grabber.setPointerCapture?.(e.pointerId);
});
grabber?.addEventListener("pointermove", (e) => {
  if (dragStartY === null || !sheet) return;
  const dy = Math.max(0, e.clientY - dragStartY);
  sheet.style.transform = dy > 0 ? `translateY(${dy}px)` : "";
});
function endSheetDrag(e) {
  if (dragStartY === null || !sheet) return;
  const dy = e.clientY - dragStartY;
  dragStartY = null;
  sheet.style.transform = "";
  if (dy > 68) setOpen(false);
}
grabber?.addEventListener("pointerup", endSheetDrag);
grabber?.addEventListener("pointercancel", () => {
  dragStartY = null;
  if (sheet) sheet.style.transform = "";
});

// 屏幕变宽回到多栏布局时，抽屉状态没有意义了。
window.matchMedia?.("(min-width: 1001px)").addEventListener?.("change", (event) => {
  if (event.matches) setOpen(false);
});

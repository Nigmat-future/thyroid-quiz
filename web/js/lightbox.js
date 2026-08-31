// 超声图灯箱：拖拽平移、滚轮缩放、双指缩放。
// 答题页曾把第二次拖拽的 Y 起点写成 lightboxDragStart.y，导致松手后再拖会跳。

export const MIN_SCALE = 0.1;
export const MAX_SCALE = 6;

export function clampScale(scale) {
  return Math.min(MAX_SCALE, Math.max(MIN_SCALE, scale));
}

export function dragOrigin(clientX, clientY, offset) {
  return { x: clientX - offset.x, y: clientY - offset.y };
}

export function panTo(clientX, clientY, origin) {
  return { x: clientX - origin.x, y: clientY - origin.y };
}

export function pointerDistance(a, b) {
  return Math.hypot(a.x - b.x, a.y - b.y);
}

export function midpoint(a, b) {
  return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
}

export function zoomToward({ scale, offset, nextScale, focusX, focusY }) {
  const clamped = clampScale(nextScale);
  if (!(scale > 0)) return { scale: clamped, offset: { x: 0, y: 0 } };
  const factor = clamped / scale;
  return {
    scale: clamped,
    offset: {
      x: focusX - (focusX - offset.x) * factor,
      y: focusY - (focusY - offset.y) * factor,
    },
  };
}

/**
 * 双指：缩放绕起始中点上的图像点，并跟随当前中点平移。
 * startMid / currentMid 是相对舞台中心的坐标。
 */
export function pinchTransform({
  startScale,
  startOffset,
  startMid,
  currentMid,
  startDistance,
  currentDistance,
}) {
  const ratio = startDistance > 0 ? currentDistance / startDistance : 1;
  const nextScale = clampScale(startScale * ratio);
  if (!(startScale > 0)) {
    return { scale: nextScale, offset: { x: startOffset.x, y: startOffset.y } };
  }
  const localX = (startMid.x - startOffset.x) / startScale;
  const localY = (startMid.y - startOffset.y) / startScale;
  return {
    scale: nextScale,
    offset: {
      x: currentMid.x - localX * nextScale,
      y: currentMid.y - localY * nextScale,
    },
  };
}

export function createLightbox({
  overlay,
  stage,
  image,
  closeBtn,
  fitBtn,
  actualBtn,
  zoomInBtn,
  zoomOutBtn,
  getViewport = () => ({ width: window.innerWidth, height: window.innerHeight }),
} = {}) {
  let scale = 1;
  let fitScale = 1;
  let offset = { x: 0, y: 0 };
  let pointers = new Map();
  let dragStart = { x: 0, y: 0 };
  let pinchStart = null;

  function apply() {
    image.style.transform = `translate(${offset.x}px, ${offset.y}px) scale(${scale})`;
    stage.classList.toggle("is-draggable", scale > fitScale + 0.02);
  }

  function focusFromClient(clientX, clientY) {
    const rect = stage.getBoundingClientRect();
    return {
      x: clientX - (rect.left + rect.width / 2),
      y: clientY - (rect.top + rect.height / 2),
    };
  }

  function pointerList() {
    return Array.from(pointers.values());
  }

  function fit() {
    if (!image.naturalWidth || !image.naturalHeight) return;
    const view = getViewport();
    const maxW = view.width * 0.92;
    const maxH = view.height * 0.82;
    fitScale = Math.min(maxW / image.naturalWidth, maxH / image.naturalHeight, 1);
    scale = fitScale;
    offset = { x: 0, y: 0 };
    image.style.width = `${image.naturalWidth}px`;
    image.style.height = `${image.naturalHeight}px`;
    apply();
  }

  function setActualSize() {
    scale = 1;
    offset = { x: 0, y: 0 };
    apply();
  }

  function zoomBy(delta, focus = { x: 0, y: 0 }) {
    const next = zoomToward({
      scale,
      offset,
      nextScale: scale + delta,
      focusX: focus.x,
      focusY: focus.y,
    });
    scale = next.scale;
    offset = next.offset;
    apply();
  }

  function resetPointers() {
    pointers = new Map();
    pinchStart = null;
    dragStart = { x: 0, y: 0 };
  }

  function open(url) {
    resetPointers();
    image.src = url;
    overlay.classList.remove("hidden");
    overlay.setAttribute("aria-hidden", "false");
    if (image.complete) fit();
  }

  function close() {
    resetPointers();
    overlay.classList.add("hidden");
    overlay.setAttribute("aria-hidden", "true");
  }

  function onPointerDown(event) {
    event.preventDefault();
    pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    try {
      stage.setPointerCapture(event.pointerId);
    } catch {
      // 测试桩或已释放的指针
    }
    const pts = pointerList();
    if (pts.length >= 2) {
      const [a, b] = pts;
      pinchStart = {
        scale,
        offset: { ...offset },
        mid: focusFromClient(midpoint(a, b).x, midpoint(a, b).y),
        distance: pointerDistance(a, b),
      };
      return;
    }
    pinchStart = null;
    dragStart = dragOrigin(event.clientX, event.clientY, offset);
  }

  function onPointerMove(event) {
    if (!pointers.has(event.pointerId)) return;
    pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    const pts = pointerList();
    if (pts.length >= 2) {
      const [a, b] = pts;
      const currentMid = focusFromClient(midpoint(a, b).x, midpoint(a, b).y);
      const start = pinchStart || {
        scale,
        offset: { ...offset },
        mid: currentMid,
        distance: pointerDistance(a, b),
      };
      if (!pinchStart) pinchStart = start;
      const next = pinchTransform({
        startScale: start.scale,
        startOffset: start.offset,
        startMid: start.mid,
        currentMid,
        startDistance: start.distance,
        currentDistance: pointerDistance(a, b),
      });
      scale = next.scale;
      offset = next.offset;
      apply();
      return;
    }
    if (pinchStart) return;
    offset = panTo(event.clientX, event.clientY, dragStart);
    apply();
  }

  function onPointerUp(event) {
    pointers.delete(event.pointerId);
    try {
      stage.releasePointerCapture(event.pointerId);
    } catch {
      // 已释放
    }
    const pts = pointerList();
    if (pts.length < 2) pinchStart = null;
    if (pts.length === 1) {
      const p = pts[0];
      dragStart = dragOrigin(p.x, p.y, offset);
    }
  }

  image.addEventListener("load", fit);
  closeBtn?.addEventListener("click", close);
  fitBtn?.addEventListener("click", fit);
  actualBtn?.addEventListener("click", setActualSize);
  zoomInBtn?.addEventListener("click", () => zoomBy(0.2));
  zoomOutBtn?.addEventListener("click", () => zoomBy(-0.2));
  overlay.addEventListener("click", (event) => {
    if (event.target === overlay) close();
  });
  stage.addEventListener("wheel", (event) => {
    event.preventDefault();
    zoomBy(event.deltaY > 0 ? -0.16 : 0.16, focusFromClient(event.clientX, event.clientY));
  }, { passive: false });
  stage.addEventListener("pointerdown", onPointerDown);
  stage.addEventListener("pointermove", onPointerMove);
  stage.addEventListener("pointerup", onPointerUp);
  stage.addEventListener("pointercancel", onPointerUp);
  window.addEventListener("resize", () => {
    if (!overlay.classList.contains("hidden")) fit();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !overlay.classList.contains("hidden")) close();
  });

  return { open, close, fit };
}

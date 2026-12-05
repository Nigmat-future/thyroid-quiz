// 超声/细胞学图灯箱：拖拽平移、滚轮缩放、双指缩放、手机双击放大与缩放倍率显示。
// 答题页曾把第二次拖拽的 Y 起点写成 lightboxDragStart.y，导致松手后再拖会跳。

export const MIN_SCALE = 0.1;
export const MAX_SCALE = 6;
const DOUBLE_TAP_MS = 300;
const DOUBLE_TAP_DISTANCE = 28;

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
  prevBtn,
  nextBtn,
  onPrev,
  onNext,
  scaleLabel,
  captionEl,
  getViewport = () => ({ width: window.innerWidth, height: window.innerHeight }),
} = {}) {
  let scale = 1;
  let fitScale = 1;
  let offset = { x: 0, y: 0 };
  let pointers = new Map();
  let dragStart = { x: 0, y: 0 };
  let pinchStart = null;
  let downPoint = null;
  let movedSignificantly = false;
  let lastTap = null;
  let currentBaseUrl = "";
  let lightboxRetryCount = 0;
  let lightboxRetryTimer = null;

  function updateScaleLabel() {
    if (!scaleLabel) return;
    scaleLabel.textContent = `${Math.round(scale * 100)}%`;
  }

  function apply() {
    image.style.transform = `translate(${offset.x}px, ${offset.y}px) scale(${scale})`;
    stage.classList.toggle("is-draggable", scale > fitScale + 0.02);
    updateScaleLabel();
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
    const maxW = view.width * 0.94;
    const maxH = view.height * 0.80;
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

  function toggleDoubleTapZoom(clientX, clientY) {
    if (scale > fitScale * 1.15) {
      fit();
      return;
    }
    const targetScale = clampScale(Math.max(fitScale * 2.4, 1.25));
    const focus = focusFromClient(clientX, clientY);
    const next = zoomToward({
      scale,
      offset,
      nextScale: targetScale,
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
    downPoint = null;
    movedSignificantly = false;
  }

  function setCaption(text = "") {
    if (!captionEl) return;
    captionEl.textContent = text || "";
    captionEl.classList.toggle("hidden", !text);
  }

  function setNavState({ canPrev = true, canNext = true } = {}) {
    if (prevBtn) prevBtn.disabled = !canPrev;
    if (nextBtn) nextBtn.disabled = !canNext;
  }

  function open(url, options = {}) {
    resetPointers();
    if (lightboxRetryTimer) {
      clearTimeout(lightboxRetryTimer);
      lightboxRetryTimer = null;
    }
    currentBaseUrl = url || "";
    lightboxRetryCount = 0;
    lastTap = null;
    setCaption(options.caption || "");
    if (options.canPrev !== undefined || options.canNext !== undefined) {
      setNavState({
        canPrev: options.canPrev !== false,
        canNext: options.canNext !== false,
      });
    }
    image.src = url;
    overlay.classList.remove("hidden");
    overlay.setAttribute("aria-hidden", "false");
    if (image.complete && image.naturalWidth > 0) fit();
  }

  function close() {
    if (lightboxRetryTimer) {
      clearTimeout(lightboxRetryTimer);
      lightboxRetryTimer = null;
    }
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
      movedSignificantly = true;
      lastTap = null;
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
    downPoint = { x: event.clientX, y: event.clientY };
    movedSignificantly = false;
    dragStart = dragOrigin(event.clientX, event.clientY, offset);
  }

  function onPointerMove(event) {
    if (!pointers.has(event.pointerId)) return;
    pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    const pts = pointerList();
    if (pts.length >= 2) {
      movedSignificantly = true;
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
    if (downPoint && pointerDistance(downPoint, { x: event.clientX, y: event.clientY }) > 8) {
      movedSignificantly = true;
    }
    offset = panTo(event.clientX, event.clientY, dragStart);
    apply();
  }

  function onPointerUp(event) {
    const wasSingleTap = pointers.size === 1 && !pinchStart && !movedSignificantly;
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
    if (wasSingleTap) {
      const now = Date.now();
      const pt = { x: event.clientX, y: event.clientY, time: now };
      if (
        lastTap
        && now - lastTap.time <= DOUBLE_TAP_MS
        && pointerDistance(lastTap, pt) <= DOUBLE_TAP_DISTANCE
      ) {
        lastTap = null;
        toggleDoubleTapZoom(event.clientX, event.clientY);
      } else {
        lastTap = pt;
      }
    }
  }

  image.draggable = false;
  image.addEventListener("contextmenu", (event) => event.preventDefault());
  image.addEventListener("dragstart", (event) => event.preventDefault());
  stage.addEventListener("contextmenu", (event) => event.preventDefault());
  image.addEventListener("load", () => {
    lightboxRetryCount = 0;
    fit();
  });
  image.addEventListener("error", () => {
    if (overlay.classList.contains("hidden") || !currentBaseUrl || lightboxRetryCount >= 2) return;
    lightboxRetryCount += 1;
    const glue = currentBaseUrl.includes("?") ? "&" : "?";
    const delay = lightboxRetryCount * 800;
    lightboxRetryTimer = setTimeout(() => {
      lightboxRetryTimer = null;
      if (!overlay.classList.contains("hidden") && currentBaseUrl) {
        image.src = `${currentBaseUrl}${glue}_lbr=${lightboxRetryCount}&_t=${Date.now()}`;
      }
    }, delay);
  });
  closeBtn?.addEventListener("click", close);
  prevBtn?.addEventListener("click", () => onPrev?.());
  nextBtn?.addEventListener("click", () => onNext?.());
  fitBtn?.addEventListener("click", fit);
  actualBtn?.addEventListener("click", setActualSize);
  zoomInBtn?.addEventListener("click", () => zoomBy(0.25));
  zoomOutBtn?.addEventListener("click", () => zoomBy(-0.25));
  overlay.addEventListener("click", (event) => {
    if (event.target === overlay) close();
  });
  stage.addEventListener("wheel", (event) => {
    event.preventDefault();
    zoomBy(event.deltaY > 0 ? -0.18 : 0.18, focusFromClient(event.clientX, event.clientY));
  }, { passive: false });
  stage.addEventListener("pointerdown", onPointerDown);
  stage.addEventListener("pointermove", onPointerMove);
  stage.addEventListener("pointerup", onPointerUp);
  stage.addEventListener("pointercancel", onPointerUp);
  window.addEventListener("resize", () => {
    if (!overlay.classList.contains("hidden")) fit();
  });
  document.addEventListener("keydown", (event) => {
    if (overlay.classList.contains("hidden")) return;
    if (event.key === "Escape") close();
    else if (event.key === "ArrowLeft" && onPrev) {
      event.preventDefault();
      onPrev();
    } else if (event.key === "ArrowRight" && onNext) {
      event.preventDefault();
      onNext();
    }
    else if (event.key === "+" || event.key === "=") zoomBy(0.25);
    else if (event.key === "-") zoomBy(-0.25);
    else if (event.key === "0") fit();
  });

  return { open, close, fit, setCaption, setNavState };
}

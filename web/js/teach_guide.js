import { createLightbox } from "./lightbox.js?v=20261222b";
import { slides, groups, comparisonFor } from "./teach_guide_data.js?v=20261222b";

const number = slide => String(slide.id).padStart(2, "0");
const imageUrl = slide => `/api/teach/guide/images/${slide.id}`;
const groupOf = slide => groups.find(group => group.kind === slide.kind);
const labelOf = slide => `图 ${number(slide)}，${groupOf(slide).label}，${slide.title}`;
const icons = {
  prev: '<path d="m15 5-7 7 7 7"/>',
  next: '<path d="m9 5 7 7-7 7"/>',
  arrow: '<path d="M4 12h16m-7-7 7 7-7 7"/>',
  back: '<path d="M4 10h11a5 5 0 0 1 0 10h-4M10 4l-6 6 6 6"/>',
  compare: '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="M12 4v16M6 9v6m12-6v6"/>',
  grid: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  eye: '<path d="M2 12q10-15 20 0-10 15-20 0Z"/><circle cx="12" cy="12" r="3"/>',
  expand: '<path d="M9 4H4v5m11-5h5v5M4 15v5h5m6 0h5v-5"/>',
  close: '<path d="m6 6 12 12M6 18 18 6"/>',
  minus: '<path d="M5 12h14"/>',
  plus: '<path d="M5 12h14M12 5v14"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v.2"/>',
};
const icon = name => `<svg class="guide-icon" viewBox="0 0 24 24" aria-hidden="true">${icons[name]}</svg>`;

function photoButton() {
  return `<button type="button" class="guide-image">
    <img alt="" draggable="false">
    <span class="guide-expand">${icon("expand")}放大</span>
    <span class="guide-status"></span>
  </button>`;
}

function filmstrip({ kind, label, items }) {
  return `<section data-kind="${kind}">
    <h3>${label}<span>${items.length} 张</span></h3>
    <div class="guide-thumbs">
      ${items.map(s => `<button type="button" data-id="${s.id}" aria-label="${labelOf(s)}">
        <span class="guide-thumb"><img src="${imageUrl(s)}" alt="" draggable="false"><b>${number(s)}</b></span>
        <span>${s.name}</span>
      </button>`).join("")}
    </div>
  </section>`;
}

function comparisonPane({ kind, label }) {
  return `<section class="guide-pane" data-kind="${kind}">
    <header>
      <b class="guide-badge">${label}</b>
      <h2></h2>
      <button type="button" data-delta="-1" aria-label="上一张${label}图">${icon("prev")}</button>
      <span class="guide-position"></span>
      <button type="button" data-delta="1" aria-label="下一张${label}图">${icon("next")}</button>
    </header>
    ${photoButton()}
    <p></p>
  </section>`;
}

function template(review) {
  return `
    <div class="guide">
      <header class="guide-top">
        <div class="guide-wrap">
          <svg class="teach-mark" viewBox="0 0 32 32" aria-hidden="true">
            <path d="M5 6c5 0 9 4 9 10s-3 10-7 10c-3 0-4-4-4-9S3 6 5 6ZM27 6c-5 0-9 4-9 10s3 10 7 10c3 0 4-4 4-9S29 6 27 6ZM13 14h6v5h-6z"/>
          </svg>
          <strong>ThyroMentor</strong>
          <h1>甲状腺 FNA 阅片教学</h1>
          ${review ? `<button type="button" class="btn" id="guide-return" autofocus>${icon("back")}返回答题</button>`
            : `<a class="btn" href="/">进入病例作答${icon("arrow")}</a>`}
        </div>
      </header>
      <div class="guide-wrap guide-body">
        <div class="guide-tools">
          <nav class="guide-modes" aria-label="阅片方式">
            ${groups.map(g => `<button type="button" data-kind="${g.kind}">${g.label}<span>示例</span><b>${g.items.length}</b></button>`).join("")}
            <button type="button" id="guide-pair">${icon("compare")}良恶对照</button>
          </nav>
          <button type="button" id="guide-catalog" aria-controls="guide-index" aria-expanded="false">${icon("grid")}选图</button>
        </div>
        <nav id="guide-index" class="guide-index" aria-label="教学图目录">
          ${groups.map(filmstrip).join("")}
        </nav>
        <div class="guide-single">
          ${photoButton()}
          <section class="guide-copy">
            <div class="guide-category"><b class="guide-badge"></b><span></span></div>
            <h2></h2>
            <p class="guide-look">${icon("eye")}<span></span></p>
            <dl></dl>
            <button type="button" class="guide-compare">
              <img alt="" draggable="false">
              <span><b></b><strong></strong></span>
              ${icon("compare")}对照查看
            </button>
          </section>
        </div>
        <div class="guide-panes" hidden>${groups.map(comparisonPane).join("")}</div>
        <div class="guide-controls">
          <button type="button" id="guide-prev">${icon("prev")}上一张</button>
          <span id="guide-count"><b></b> / ${slides.length}</span>
          <button type="button" id="guide-next"></button>
        </div>
        <button type="button" id="guide-solo" hidden>${icon("back")}返回单图</button>
        <p class="guide-caution">${icon("info")}<span>恶性组展示甲状腺乳头状癌的形态特征。请结合细胞排列、核特征和背景综合判读。</span></p>
        <span class="sr-only" role="status" id="guide-announcement"></span>
      </div>
    </div>
    <div class="lightbox hidden guide-zoom" aria-hidden="true" role="dialog" aria-label="放大查看教学图">
      <div class="lightbox-toolbar">
        <button type="button" class="lightbox-tool" id="guide-minus" aria-label="缩小">${icon("minus")}</button>
        <span class="lightbox-scale"></span>
        <button type="button" class="lightbox-tool" id="guide-plus" aria-label="放大">${icon("plus")}</button>
        <button type="button" class="lightbox-tool" id="guide-fit">适应窗口</button>
        <button type="button" class="lightbox-close">${icon("close")}关闭</button>
      </div>
      <div class="lightbox-stage"><img alt=""></div>
      <div class="guide-zoom-nav">
        <button type="button" aria-label="上一张教学图">${icon("prev")}</button>
        <div aria-live="polite"><b class="guide-badge"></b><span></span></div>
        <button type="button" aria-label="下一张教学图">${icon("next")}</button>
      </div>
    </div>`;
}

// 原生触摸结束时区分轻点和横扫；竖向滚动和多指操作交给浏览器。
function bindPhoto(button, step, inspect) {
  let start;
  button.addEventListener("touchstart", e => {
    start = e.touches.length === 1 ? e.touches[0] : null;
  }, { passive: true });
  button.addEventListener("touchend", e => {
    if (!start || e.touches.length) return;
    const touch = e.changedTouches[0];
    const dx = touch.clientX - start.clientX;
    const dy = touch.clientY - start.clientY;
    start = null;
    if (e.cancelable) e.preventDefault();
    if (Math.abs(dx) >= 46 && Math.abs(dx) > Math.abs(dy) * 1.5) step(dx < 0 ? 1 : -1);
    else if (Math.hypot(dx, dy) < 10) inspect(touch);
  }, { passive: false });
  button.onclick = event => inspect(event.detail ? event : null);
}

// 等新图就绪再显示，慢网快切时不能让上一张图配上下一张的标签。
function showPhoto(button, slide) {
  button.setAttribute("aria-label", "放大" + labelOf(slide));
  const image = button.querySelector("img");
  const url = imageUrl(slide);
  const status = button.querySelector(".guide-status");
  if (button.dataset.state === "ready" && image.getAttribute("src") === url) return;
  const retry = button.dataset.state === "error";
  button.dataset.state = "loading";
  status.textContent = "正在加载…";
  image.alt = labelOf(slide);
  image.onload = () => {
    button.dataset.state = "ready";
    const thumb = button.closest(".guide").querySelector(`[data-id="${slide.id}"] img`);
    if (thumb.complete && !thumb.naturalWidth) thumb.src = image.src;
  };
  image.onerror = () => {
    button.dataset.state = "error";
    status.textContent = "图片加载失败，点此重试";
    button.setAttribute("aria-label", "重新加载" + labelOf(slide));
  };
  image.src = retry ? url + "?retry=" + Date.now() : url;
}

// 主图以 contain 显示，换算点击位置时排除两侧或上下留白。
function inspectionPoint(button, event) {
  const image = button.querySelector("img");
  const rect = image.getBoundingClientRect();
  const scale = Math.min(rect.width / image.naturalWidth, rect.height / image.naturalHeight);
  if (!event) return;
  const x = (event.clientX - rect.left - rect.width / 2) / scale;
  const y = (event.clientY - rect.top - rect.height / 2) / scale;
  const inside = !event.target.closest(".guide-expand")
    && Math.abs(x) <= image.naturalWidth / 2 && Math.abs(y) <= image.naturalHeight / 2;
  return { x: inside ? x : 0, y: inside ? y : 0, scale: scale * 1.8 };
}

// 放大时沿用答题页的缩放手势。对照模式下只在选中的两张图之间切换。
function setupZoom(root, onSwitch) {
  const overlay = root.querySelector(".guide-zoom");
  const find = selector => overlay.querySelector(selector);
  const stage = find(".lightbox-stage");
  const image = stage.querySelector("img");
  const close = find(".lightbox-close");
  const body = root.querySelector(".guide");
  let options;
  let index;
  let opener;
  const zoom = createLightbox({
    overlay, stage, image, closeBtn: close, fitToStage: true,
    onClose: () => {
      body.inert = false;
      if (history.state?.guideZoom) history.back();
      opener?.focus({ preventScroll: true });
    },
    fitBtn: find("#guide-fit"), zoomInBtn: find("#guide-plus"), zoomOutBtn: find("#guide-minus"),
    scaleLabel: find(".lightbox-scale"),
    prevBtn: find(".guide-zoom-nav button:first-child"),
    nextBtn: find(".guide-zoom-nav button:last-child"),
    onPrev: () => step(-1), onNext: () => step(1),
  });

  function display(slide, initialView) {
    const group = groupOf(slide);
    index = options.indexOf(slide);
    overlay.dataset.kind = group.kind;
    find(".guide-badge").textContent = group.label;
    find(".guide-zoom-nav span").textContent = `图 ${number(slide)} · ${slide.title}`;
    image.alt = labelOf(slide);
    image.style.visibility = "hidden";
    zoom.open(imageUrl(slide), { initialView, canPrev: index > 0, canNext: index < options.length - 1 });
    if (!overlay.contains(document.activeElement)) close.focus({ preventScroll: true });
  }

  function step(delta) {
    const slide = options[index + delta];
    if (!slide) return;
    if (options === slides) onSwitch(slide);
    display(slide);
  }

  image.addEventListener("load", () => { image.style.visibility = ""; });
  image.addEventListener("error", () => { image.style.visibility = ""; });
  const isOpen = () => !overlay.classList.contains("hidden");
  window.addEventListener("popstate", () => {
    if (isOpen() && !history.state?.guideZoom) zoom.close();
  });
  root.addEventListener("close", () => { if (isOpen()) zoom.close(); });

  function open(button, event, slide, list) {
    if (isOpen()) return;
    if (button.dataset.state !== "ready") {
      if (button.dataset.state === "error") showPhoto(button, slide);
      return;
    }
    const initialView = inspectionPoint(button, event);
    options = list;
    opener = button;
    body.inert = true;
    history.pushState({ ...history.state, guideZoom: true }, "");
    display(slide, initialView);
  }
  return { isOpen, open };
}

export function mountGuide(root) {
  const review = root.tagName === "DIALOG";
  root.innerHTML = template(review);
  const find = selector => root.querySelector(selector);
  const body = find(".guide-body");
  const single = find(".guide-single");
  const panes = find(".guide-panes");
  const next = find("#guide-next");
  const prev = find("#guide-prev");
  const catalog = find("#guide-catalog");
  const pairButton = find("#guide-pair");
  const solo = find("#guide-solo");
  const compare = find(".guide-compare");
  const photo = single.querySelector(".guide-image");
  const thumbs = [...find(".guide-index").querySelectorAll("button")];
  const zoom = setupZoom(root, show);
  const exit = () => review ? root.close() : location.assign("/");
  const announce = label => { find("#guide-announcement").textContent = label; };
  const modeButton = kind => find(`.guide-modes [data-kind="${kind}"]`);
  let current = slides[0];
  let pair = null;

  function setCatalog(open) {
    body.classList.toggle("selecting", open);
    catalog.setAttribute("aria-expanded", String(open));
    catalog.innerHTML = open ? icon("close") + "收起" : icon("grid") + "选图";
  }

  function syncControls() {
    const split = Boolean(pair);
    const changedMode = split !== single.hidden || body.classList.contains("selecting");
    setCatalog(false);
    single.hidden = split;
    panes.hidden = solo.hidden = !split;
    find(".guide-controls").hidden = split;
    pairButton.setAttribute("aria-pressed", String(split));
    for (const g of groups) {
      modeButton(g.kind).setAttribute("aria-pressed", String(!split && current.kind === g.kind));
    }
    // 窄屏上从页面下方打开对照时，把两张图和各自的类别一起带回视野。
    if (!zoom.isOpen()) {
      const rect = (split ? panes : single).getBoundingClientRect();
      const scroll = review ? root : document.scrollingElement;
      if (changedMode || rect.top < 0) {
        const bottom = rect.bottom + scroll.scrollTop;
        const footer = split && getComputedStyle(solo).position === "sticky" ? solo.offsetHeight : 0;
        const needsSpace = footer && bottom + footer > innerHeight;
        scroll.scrollTop = needsSpace ? find(".guide-top").offsetHeight : 0;
      }
    }
    thumbs.forEach((button, i) => {
      const s = slides[i];
      button.setAttribute("aria-pressed", String(s === (pair ? pair[s.kind] : current)));
    });
  }

  function show(slide) {
    if (!slide) return;
    current = slide;
    pair = null;
    const { kind, title, cue, points } = slide;
    const group = groupOf(slide);
    const other = slides.find(s => s.id === slide.reference);
    single.dataset.kind = kind;
    showPhoto(photo, slide);
    find(".guide-category b").textContent = group.label;
    find(".guide-category span").textContent = group.detail;
    single.querySelector("h2").textContent = title;
    find(".guide-look span").textContent = cue;
    find(".guide-copy dl").innerHTML = points.map(([label, text]) =>
      `<div><dt>${label}</dt><dd>${text}</dd></div>`).join("");
    compare.dataset.kind = other.kind;
    const preview = compare.querySelector("img");
    if (preview.getAttribute("src") !== imageUrl(other)) {
      preview.style.visibility = "hidden";
      preview.onload = () => { preview.style.visibility = ""; };
      preview.src = imageUrl(other);
    }
    compare.querySelector("b").textContent = `${groupOf(other).label} · 图 ${number(other)}`;
    compare.querySelector("strong").textContent = other.name;
    prev.disabled = slide === slides[0];
    next.innerHTML = slide === slides.at(-1)
      ? (review ? "返回答题" : "进入作答") + icon("arrow")
      : "下一张" + icon("next");
    find("#guide-count b").textContent = number(slide);
    syncControls();
    announce(labelOf(slide));
  }

  function step(delta) {
    show(slides[slides.indexOf(current) + delta]);
  }

  function showPair(selection) {
    pair = selection;
    for (const pane of panes.children) {
      const slide = pair[pane.dataset.kind];
      pane.querySelector("h2").textContent = slide.name;
      pane.querySelector(".guide-position").textContent = `图 ${number(slide)}`;
      pane.querySelector("p").textContent = slide.summary;
      showPhoto(pane.querySelector(".guide-image"), slide);
    }
    syncControls();
    announce(`良恶对照，${labelOf(pair.benign)}；${labelOf(pair.malignant)}`);
  }

  function stepPane(kind, delta) {
    const { items } = groupOf(pair[kind]);
    const position = (items.indexOf(pair[kind]) + delta + items.length) % items.length;
    showPair({ ...pair, [kind]: items[position] });
  }

  for (const group of groups) {
    const { kind, items } = group;
    modeButton(kind).onclick = () => show(pair?.[kind] ?? (kind === current.kind ? current : items[0]));
    const pane = panes.querySelector(`[data-kind="${kind}"]`);
    for (const button of pane.querySelectorAll("[data-delta]")) {
      button.onclick = () => stepPane(kind, Number(button.dataset.delta));
    }
    const button = pane.querySelector(".guide-image");
    bindPhoto(button, delta => stepPane(kind, delta), point =>
      zoom.open(button, point, pair[kind], [pair.benign, pair.malignant]));
  }
  thumbs.forEach((button, i) => {
    const slide = slides[i];
    button.onclick = () => {
      const fromCatalog = body.classList.contains("selecting");
      if (pair) showPair({ ...pair, [slide.kind]: slide });
      else show(slide);
      if (fromCatalog) catalog.focus({ preventScroll: true });
    };
  });
  bindPhoto(photo, step, point => zoom.open(photo, point, current, slides));
  find("#guide-return")?.addEventListener("click", exit);
  catalog.onclick = () => setCatalog(!body.classList.contains("selecting"));
  prev.onclick = () => step(-1);
  next.onclick = () => current === slides.at(-1) ? exit() : step(1);
  compare.onclick = () => showPair(comparisonFor(current));
  pairButton.onclick = () => pair ? show(current) : showPair(comparisonFor(current));
  solo.onclick = () => show(current);
  root.oncontextmenu = e => { if (e.target.closest(".guide-image, .guide-index, .guide-compare")) e.preventDefault(); };
  document.addEventListener("keydown", e => {
    if ((review && !root.open) || e.altKey || e.ctrlKey || e.metaKey) return;
    if (zoom.isOpen()) {
      if (e.key === "Escape") e.preventDefault();
      return;
    }
    if (e.key === "Escape" && (body.classList.contains("selecting") || pair)) {
      e.preventDefault();
      if (body.classList.contains("selecting")) setCatalog(false);
      else show(current);
    }
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
      e.preventDefault();
      const delta = e.key === "ArrowLeft" ? -1 : 1;
      if (pair) stepPane(e.target.closest("[data-kind]")?.dataset.kind || "malignant", delta);
      else step(delta);
    }
  }, { capture: true });
  show(current);
}

const page = document.getElementById("reading-guide");
if (page) mountGuide(page);

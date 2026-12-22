import { createLightbox } from "./lightbox.js?v=20261219a";

// 编号沿用教学材料内嵌图序，不关联题库或学员的作答。
const slides = [
  {
    title: "单层蜂窝状排列",
    look: "先看中央的细胞群，再沿边缘观察相邻细胞之间的距离。",
    notes: ["细胞单层平铺，呈蜂窝状，彼此重叠少。", "细胞核圆，轮廓光滑，大小较一致。良性涂片的背景中常可见胶质。"],
    compare: 8,
  },
  {
    title: "核形规则，染色均匀",
    look: "放大上方的细胞群，比较几个相邻细胞核的颜色和轮廓。",
    notes: ["染色质呈均匀细颗粒状，染色偏深，未见毛玻璃样改变。", "核仁小或不明显，未见贴边微核仁、核沟或核内假包涵体。"],
    compare: 5,
  },
  {
    title: "乳头状结构",
    look: "沿红色箭头从末端向上看，追踪细胞团的分枝。",
    notes: ["乳头状结构以纤维血管为轴心，表面被覆单层或复层立方细胞。", "可呈长直状、短棒状或分枝状。"],
    compare: 1,
  },
  {
    title: "核沟",
    look: "先找方框内的细胞核，再对照右侧放大图中的红色箭头。",
    notes: ["核膜向内凹陷，形成纵向的沟纹。", "观察沟纹的走向，再结合其他核特征判断。"],
    compare: 2,
  },
  {
    title: "毛玻璃样核（透明核）",
    look: "看下方虚线箭头所指的细胞核，比较核中央和边缘的染色深浅。",
    notes: ["细胞核增大，核膜增厚，染色质苍白并向边缘聚集，呈空泡状或毛玻璃样。", "图中还标出了核仁边集和核内假包涵体。"],
    compare: 2,
  },
  {
    title: "核内假包涵体",
    look: "看两支红色箭头指向的圆形结构，沿其边界观察一圈。",
    notes: ["细胞质内陷至核内，形成球状的假包涵体，可呈嗜酸性。", "同时留意核膜轮廓是否规则。"],
    compare: 5,
  },
  {
    title: "核重叠与漩涡状排列",
    look: "从细胞团外缘向中心看，观察细胞核排列方向的变化。",
    notes: ["细胞核增大、拉长，彼此拥挤、重叠。", "本图中细胞核围绕中心排列，呈漩涡状或洋葱皮样。"],
    compare: 8,
  },
  {
    title: "核拥挤与重叠",
    look: "比较细胞团中央和两侧的核间距，看相邻细胞核的边界是否重叠。",
    notes: ["增大的细胞核可呈类圆形或拉长。", "本图可见核拥挤、重叠，但没有形成明显的漩涡状图案。"],
    compare: 1,
  },
  {
    title: "微核仁与核膜增厚",
    look: "先看左下角的正常对照，再分别观察白色和黄色箭头。",
    notes: ["白色箭头指向细小的核仁。微核仁可有多个，常偏位、贴近核膜。", "黄色箭头指向增厚的核膜。"],
    compare: 2,
  },
  {
    title: "砂粒体",
    look: "沿三支绿色箭头寻找深染的圆形结构，放大观察轮廓。",
    notes: ["比较左下方和右侧的砂粒体，留意层状纹理。", "回看整张涂片，将背景所见与细胞排列、核形态联系起来。"],
    compare: 3,
  },
];
const number = i => String(i + 1).padStart(2, "0");
const imageUrl = i => `/api/teach/guide/images/${i + 1}`;

export function mountGuide(root) {
  const review = root.tagName === "DIALOG";
  root.innerHTML = `
    <div class="guide">
      <header class="guide-top">
        <h1>甲状腺 FNA 阅片教学</h1>
        ${review ? '<button type="button" class="btn" id="guide-return" autofocus>返回答题</button>'
          : '<a class="btn" href="/">进入病例作答 →</a>'}
      </header>
      <div class="guide-view">
        <button type="button" class="guide-image" aria-label="放大教学图">
          <img alt="" draggable="false">
          <span><svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="8" cy="8" r="6"/><path d="M13 13l5 5M5 8h6M8 5v6"/></svg>放大</span>
        </button>
        <section class="guide-copy">
          <div aria-live="polite" aria-atomic="true">
            <div class="guide-category"></div>
            <h2></h2>
            <p class="guide-look"></p>
            <ul></ul>
          </div>
          <button type="button" class="guide-compare"></button>
        </section>
      </div>
      <nav class="guide-index" aria-label="教学图目录">
        ${slides.map(({title}, i) => `<button type="button" title="${title}" aria-label="图 ${i+1}，${title}">
          <img src="${imageUrl(i)}" alt="" draggable="false"><span>${number(i)}</span></button>`).join("")}
      </nav>
      <footer class="guide-controls">
        <button type="button" class="btn" id="guide-prev">← 上一张</button>
        <span id="guide-count"></span>
        <button type="button" class="btn btn-primary" id="guide-next"></button>
      </footer>
      <p class="guide-caution">示例用于学习形态特征。判读时需综合观察细胞排列、核特征和背景，避免仅凭单一征象判断良恶性。</p>
    </div>
    <div class="lightbox hidden" aria-hidden="true" role="dialog" aria-label="教学图放大查看">
      <div class="lightbox-toolbar">
        <span class="lightbox-scale"></span>
        <button type="button" class="lightbox-tool" id="guide-minus" aria-label="缩小">−</button>
        <button type="button" class="lightbox-tool" id="guide-plus" aria-label="放大">＋</button>
        <button type="button" class="lightbox-tool" id="guide-fit">适应</button>
        <button type="button" class="lightbox-close">关闭 ✕</button>
      </div>
      <div class="lightbox-stage"><img alt=""></div>
      <p class="lightbox-caption"></p>
    </div>`;

  const find = selector => root.querySelector(selector);
  const thumbs = [...root.querySelectorAll(".guide-index button")];
  const image = find(".guide-image img");
  const photo = find(".guide-image");
  const prev = find("#guide-prev");
  const next = find("#guide-next");
  const overlay = find(".lightbox");
  const zoom = createLightbox({
    overlay, stage: find(".lightbox-stage"), image: find(".lightbox-stage img"),
    closeBtn: find(".lightbox-close"), fitBtn: find("#guide-fit"),
    zoomInBtn: find("#guide-plus"), zoomOutBtn: find("#guide-minus"),
    scaleLabel: find(".lightbox-scale"), captionEl: find(".lightbox-caption"),
  });
  let index = 0;
  function show(i) {
    if (i < 0 || i >= slides.length) return;
    index = i;
    const { title, look, notes, compare } = slides[i];
    image.alt = title;
    image.src = imageUrl(i);
    find(".guide-category").textContent = i < 2 ? "良性甲状腺细胞" : "甲状腺乳头状癌相关特征";
    find("h2").textContent = title;
    find(".guide-look").textContent = look;
    find("ul").replaceChildren(...notes.map(text => Object.assign(document.createElement("li"), { textContent: text })));
    find(".guide-compare").textContent = `对照图 ${number(compare - 1)} · ${slides[compare - 1].title} ↗`;
    prev.disabled = i === 0;
    next.textContent = i + 1 < slides.length ? "下一张 →" : review ? "返回答题" : "进入病例作答";
    find("#guide-count").textContent = `${number(i)} / ${slides.length}`;
    thumbs.forEach((button, j) => button.setAttribute("aria-current", String(j === i)));
    const strip = find(".guide-index");
    strip.scrollLeft = thumbs[i].offsetLeft - (strip.clientWidth - thumbs[i].offsetWidth) / 2;
  }
  const exit = () => review ? root.close() : location.assign("/");
  find("#guide-return")?.addEventListener("click", exit);
  thumbs.forEach((button, i) => button.addEventListener("click", () => show(i)));
  find(".guide-compare").onclick = () => show(slides[index].compare - 1);
  prev.onclick = () => show(index - 1);
  next.onclick = () => index === slides.length - 1 ? exit() : show(index + 1);

  image.onerror = () => {
    photo.querySelector("span").textContent = "加载失败，点击重试";
  };
  const zoomLabel = photo.querySelector("span").innerHTML;
  image.onload = () => { photo.querySelector("span").innerHTML = zoomLabel; };
  root.oncontextmenu = e => { if (e.target.closest(".guide-image, .guide-index")) e.preventDefault(); };
  photo.onclick = () => {
    if (!image.naturalWidth) {
      image.src = imageUrl(index) + "?retry=" + Date.now();
      return;
    }
    zoom.open(image.src, { caption: `图 ${number(index)} · ${image.alt}` });
    find(".guide").inert = true;
    find(".lightbox-close").focus();
  };
  const isZoomed = () => !overlay.classList.contains("hidden");
  new MutationObserver(() => {
    if (!isZoomed()) {
      find(".guide").inert = false;
      photo.focus({ preventScroll: true });
    }
  }).observe(overlay, { attributes: true, attributeFilter: ["class"] });
  root.addEventListener("close", () => { if (isZoomed()) zoom.close(); });
  document.addEventListener("keydown", e => {
    if ((review && !root.open) || e.altKey || e.ctrlKey || e.metaKey) return;
    if (isZoomed()) {
      if (e.key === "Escape") e.preventDefault();
      return;
    }
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
      e.preventDefault();
      show(index + (e.key === "ArrowLeft" ? -1 : 1));
    }
  }, { capture: true });
  show(0);
}

const page = document.getElementById("reading-guide");
if (page) mountGuide(page);

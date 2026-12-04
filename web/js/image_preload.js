export const PRELOAD_AHEAD = 5;
const MAX_PRELOAD_CACHE = 16;
const preloadedImages = new Map();

function trimPreloadCache() {
  while (preloadedImages.size > MAX_PRELOAD_CACHE) {
    const [oldestUrl] = preloadedImages.keys();
    preloadedImages.delete(oldestUrl);
  }
}

export function clearImagePreloadCache() {
  preloadedImages.clear();
}

export function invalidatePreloadedImage(url) {
  if (!url) return;
  preloadedImages.delete(url);
}

export function getPreloadedImageUrls() {
  return Array.from(preloadedImages.keys());
}

export function preloadImage(url, imageFactory = () => new Image()) {
  if (!url || preloadedImages.has(url)) return false;

  const img = imageFactory();
  img.decoding = "async";
  try {
    img.fetchPriority = "low";
  } catch {
    // older browsers / test stubs
  }
  img.onerror = () => {
    if (preloadedImages.get(url) === img) {
      preloadedImages.delete(url);
    }
  };
  img.onload = () => {
    if (typeof img.decode === "function") {
      img.decode().catch(() => {});
    }
  };
  img.src = url;
  preloadedImages.set(url, img);
  trimPreloadCache();
  return true;
}

export function preloadUpcomingQuestionImages(
  questions,
  currentIndex,
  count = PRELOAD_AHEAD,
  imageFactory,
) {
  let started = 0;
  for (let step = 1; step <= count; step += 1) {
    const next = questions?.[currentIndex + step];
    if (preloadImage(next?.image_url, imageFactory)) started += 1;
  }
  return started;
}

export function preloadNextQuestionImage(questions, currentIndex, imageFactory) {
  return preloadUpcomingQuestionImages(questions, currentIndex, 1, imageFactory) > 0;
}

<script lang="ts">
import { ref } from "vue";
import api from "@/utils/api";

// All report readers in this workspace use the same relative scale.
const storageKey = "weekly-report.reader-scale";
const minScale = 0.25;
const maxScale = 3;
function savedScale() {
  try {
    const value = Number(localStorage.getItem(storageKey));
    if (Number.isFinite(value) && value >= minScale && value <= maxScale) return value;
  } catch { /* Storage can be unavailable in an embedded browser. */ }
  return 1;
}
const scale = ref(savedScale());

interface CachedFirstPage {
  url: string;
  count: number;
  width: number;
  height: number;
}
// 组会来回切换成员时直接命中首页缓存，避免重复请求与闪烁
const firstPageCache = new Map<string, CachedFirstPage>();
const mountedDocRefs = new Map<string, number>();
const maxCachedDocs = 60;
const maxWarmedImages = 240;
const warmedImageUrls = new Set<string>();

function retainDoc(id: string) {
  mountedDocRefs.set(id, (mountedDocRefs.get(id) ?? 0) + 1);
}
function releaseDoc(id: string) {
  const next = (mountedDocRefs.get(id) ?? 0) - 1;
  if (next <= 0) mountedDocRefs.delete(id);
  else mountedDocRefs.set(id, next);
}
function evictUnusedCacheEntry(keepId?: string) {
  if (firstPageCache.size <= maxCachedDocs) return;
  for (const key of firstPageCache.keys()) {
    if (key === keepId || (mountedDocRefs.get(key) ?? 0) > 0) continue;
    URL.revokeObjectURL(firstPageCache.get(key)!.url);
    firstPageCache.delete(key);
    if (firstPageCache.size <= maxCachedDocs) break;
  }
}
if (typeof window !== "undefined") {
  window.addEventListener("weekly:logout", () => {
    for (const entry of firstPageCache.values()) {
      URL.revokeObjectURL(entry.url);
    }
    firstPageCache.clear();
    warmedImageUrls.clear();
  });
}

function preloadImageUrl(url: string): Promise<void> {
  if (warmedImageUrls.has(url)) return Promise.resolve();
  return new Promise(resolve => {
    const img = new Image();
    const done = () => resolve();
    img.onload = () => {
      if (warmedImageUrls.size >= maxWarmedImages) {
        const oldest = warmedImageUrls.values().next().value;
        if (oldest) warmedImageUrls.delete(oldest);
      }
      warmedImageUrls.add(url);
      resolve();
    };
    img.onerror = done;
    img.src = url;
  });
}

export async function prefetchPresentationFirstPage(attachmentId: string | null) {
  if (!attachmentId || firstPageCache.has(attachmentId)) return;
  try {
    const { data, headers } = await api.get<Blob>(`/attachments/${attachmentId}/presentation-pages/1?fmt=webp`, {
      responseType: "blob",
    });
    const count = Number(headers["x-page-count"]);
    if (!Number.isInteger(count) || count < 1 || !data.type.startsWith("image/")) return;
    if (firstPageCache.has(attachmentId)) return;
    const entry: CachedFirstPage = {
      url: URL.createObjectURL(data),
      count,
      width: Number(headers["x-page-width"]) || 1,
      height: Number(headers["x-page-height"]) || 1,
    };
    firstPageCache.set(attachmentId, entry);
    evictUnusedCacheEntry(attachmentId);
  } catch {
    // 预加载失败静默忽略，切到该成员时按正常流程加载
  }
}

export async function prefetchPresentationPages(attachmentId: string | null, extraPages = 2) {
  if (!attachmentId) return;
  await prefetchPresentationFirstPage(attachmentId);
  const cached = firstPageCache.get(attachmentId);
  if (!cached || cached.count <= 1 || extraPages <= 0) return;
  const lastPage = Math.min(cached.count, 1 + extraPages);
  for (let p = 2; p <= lastPage; p++) {
    await preloadImageUrl(`/api/v1/attachments/${attachmentId}/presentation-pages/${p}?fmt=webp`);
  }
}
</script>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, watch } from "vue";
import ReportContent from "./ReportContent.vue";

const props = defineProps<{
  attachmentId: string | null;
  content: Record<string, unknown>;
  author: string;
  meeting?: boolean;
}>();
const firstPage = ref("");
const pageCount = ref(0);
const width = ref(1);
const height = ref(1);
const visible = ref(0);
const loading = ref(false);
const failed = ref(false);
const failedPages = ref<number[]>([]);
const pageRetryCounts = ref<Record<number, number>>({});
const retry = ref(0);
const tail = ref<HTMLElement>();
const viewport = ref<HTMLElement>();
const pageAspects = ref<Record<number, number>>({});
const original = computed(() => "/api/v1/attachments/" + props.attachmentId + "/preview-content");
function rememberPage(page: number, event: Event) {
  const image = event.currentTarget as HTMLImageElement;
  if (image.naturalHeight) pageAspects.value[page] = image.naturalWidth / image.naturalHeight;
}
const pageRetryTimers = new Map<number, number>();
function clearPageRetryTimers() {
  for (const timer of pageRetryTimers.values()) {
    window.clearTimeout(timer);
  }
  pageRetryTimers.clear();
}
onBeforeUnmount(clearPageRetryTimers);
function onPageImageError(page: number) {
  const tried = pageRetryCounts.value[page] ?? 0;
  if (tried < 1) {
    // 弱网偶发超时自动静默重试 1 次
    const prevTimer = pageRetryTimers.get(page);
    if (prevTimer) window.clearTimeout(prevTimer);
    const timer = window.setTimeout(() => {
      pageRetryTimers.delete(page);
      pageRetryCounts.value = { ...pageRetryCounts.value, [page]: tried + 1 };
    }, 800);
    pageRetryTimers.set(page, timer);
    return;
  }
  if (!failedPages.value.includes(page)) {
    failedPages.value.push(page);
  }
}
async function zoomWithWheel(event: WheelEvent) {
  if (!event.ctrlKey) return;
  event.preventDefault();
  const reader = viewport.value;
  if (!reader || !event.deltaY || loading.value) return;

  // A wheel can report pixels, lines, or pages. Limit large bursts on fast wheels.
  const unit = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? reader.clientHeight : 1;
  const delta = Math.max(-180, Math.min(180, event.deltaY * unit));
  const next = Math.min(maxScale, Math.max(minScale, scale.value * Math.exp(-delta / 650)));
  if (next === scale.value) return;

  const pages = Array.from(reader.querySelectorAll<HTMLElement>(".sheet, .text-paper"));
  const page = pages.find(p => p.getBoundingClientRect().bottom >= event.clientY) ?? pages.at(-1);
  if (!page) return;
  const before = page.getBoundingClientRect();
  if (!before.width || !before.height) return;
  const x = Math.max(0, Math.min(1, (event.clientX - before.left) / before.width));
  const y = Math.max(0, Math.min(1, (event.clientY - before.top) / before.height));
  scale.value = next;
  try { localStorage.setItem(storageKey, String(next)); } catch { /* In-memory zoom still applies. */ }
  await nextTick();
  if (!page.isConnected) return;
  const after = page.getBoundingClientRect();
  reader.scrollLeft += after.left - before.left + x * (after.width - before.width);
  reader.scrollTop += after.top - before.top + y * (after.height - before.height);
}
watch(viewport, (reader, _, cleanup) => {
  if (!reader) return;
  reader.addEventListener("wheel", zoomWithWheel, { passive: false });
  cleanup(() => reader.removeEventListener("wheel", zoomWithWheel));
}, { flush: "post" });
function pagePath(page: number) {
  const retryCount = pageRetryCounts.value[page] ?? 0;
  return "/attachments/" + props.attachmentId + "/presentation-pages/" + page + "?fmt=webp" + (retryCount > 0 ? "&_r=" + retryCount : "");
}
watch(() => [props.attachmentId, retry.value] as const, ([id], _, cleanup) => {
  const request = new AbortController();
  clearPageRetryTimers();
  if (id) retainDoc(id);
  cleanup(() => {
    request.abort();
    clearPageRetryTimers();
    if (id) releaseDoc(id);
  });
  firstPage.value = "";
  pageCount.value = 0;
  visible.value = 0;
  pageAspects.value = {};
  viewport.value?.scrollTo(0, 0);
  failedPages.value = [];
  pageRetryCounts.value = {};
  failed.value = false;
  if (!id) {
    loading.value = false;
    return;
  }
  const cached = retry.value === 0 ? firstPageCache.get(id) : undefined;
  if (cached) {
    pageCount.value = cached.count;
    width.value = cached.width;
    height.value = cached.height;
    visible.value = Math.min(cached.count, 3);
    firstPage.value = cached.url;
    loading.value = false;
    return;
  }
  loading.value = true;
  async function load(attempt = 0) {
    try {
      const {data, headers} = await api.get<Blob>(pagePath(1), { responseType: "blob", signal: request.signal });
      if (request.signal.aborted) return;
      const count = Number(headers["x-page-count"]);
      if (!Number.isInteger(count) || count < 1 || !data.type.startsWith("image/")) throw Error();
      const entry: CachedFirstPage = {
        url: URL.createObjectURL(data),
        count,
        width: Number(headers["x-page-width"]) || 1,
        height: Number(headers["x-page-height"]) || 1,
      };
      const prev = firstPageCache.get(id!);
      if (prev && (mountedDocRefs.get(id!) ?? 0) <= 1) URL.revokeObjectURL(prev.url);
      firstPageCache.set(id!, entry);
      evictUnusedCacheEntry(id!);
      pageCount.value = entry.count;
      width.value = entry.width;
      height.value = entry.height;
      visible.value = Math.min(entry.count, 3);
      firstPage.value = entry.url;
    } catch {
      if (request.signal.aborted) return;
      if (attempt < 1) {
        await new Promise(resolve => window.setTimeout(resolve, 800));
        if (!request.signal.aborted) return load(attempt + 1);
      }
      if (!request.signal.aborted) failed.value = true;
    } finally {
      if (!request.signal.aborted) loading.value = false;
    }
  }
  void load();
}, { immediate: true });

watch(tail, (element, _, cleanup) => {
  if (!element) return;
  const observer = new IntersectionObserver(entries => {
    if (entries.some(entry => entry.isIntersecting)) visible.value = Math.min(pageCount.value, visible.value + 4);
  }, { root: viewport.value, rootMargin: "1800px" });
  observer.observe(element);
  cleanup(() => observer.disconnect());
}, { flush: "post" });
</script>

<template>
  <div class="document-view" :class="{ meeting, 'text-only': !attachmentId }" :style="{ '--factor': scale }">
    <div ref="viewport" class="document-viewport" tabindex="0" role="region" aria-label="周报阅读区"
      aria-description="按住 Ctrl 并滚动鼠标滚轮可放大或缩小周报">
      <p v-if="loading" class="reader-message" role="status">正在打开周报…</p>
      <div v-else-if="firstPage" class="paper-stack">
        <div v-for="n in visible" :key="n" class="sheet" :style="{ '--aspect': pageAspects[n] || width / height }">
          <p v-if="failedPages.includes(n)" class="reader-message">第 {{ n }} 页加载失败。<button class="link-button" @click="retry++">重新加载</button> · <a :href="original" target="_blank" rel="noopener">打开 PDF</a></p>
          <img v-else :src="n === 1 ? firstPage : '/api/v1'+pagePath(n)" :alt="author+'的周报，第 '+n+' 页，共 '+pageCount+' 页'"
            :width="width" :height="height" :loading="n===1 ? 'eager' : 'lazy'" @load="rememberPage(n, $event)" @error="onPageImageError(n)" />
        </div>
        <div v-if="visible<pageCount" :key="'tail-'+visible" ref="tail" aria-hidden="true"></div>
      </div>
      <article v-else class="text-paper">
        <p v-if="failed" class="reader-message">附件预览加载失败。<button class="link-button" @click="retry++">重试</button> · <a :href="original" target="_blank" rel="noopener">打开 PDF</a></p>
        <h1>{{ author }}的周报</h1>
        <ReportContent :content="content"><p class="muted">{{ failed ? '这版周报没有另外填写的正文。' : '这版周报暂无可展示的正文或附件。' }}</p></ReportContent>
      </article>
    </div>
  </div>
</template>

<style scoped>
.document-view { min-width: 0; }
.document-view.meeting { display: flex; flex: 1; min-height: 0; }
.document-viewport {
  width: 100%;
  height: min(74dvh, 880px);
  overflow: auto;
  overflow-anchor: none;
  container-type: size;
  background: #e9eeeb;
  padding: clamp(8px, 1.4vw, 22px);
  scrollbar-gutter: stable both-edges;
}
.meeting .document-viewport { flex: 1; min-width: 0; min-height: 0; height: auto; overscroll-behavior: contain; }
.document-view.text-only:not(.meeting) .document-viewport { height: auto; max-height: 74dvh; container-type: inline-size; }
.document-viewport:focus-visible { outline: 2px solid var(--teal); outline-offset: -2px; }
.sheet, .text-paper { margin-inline: auto; background: white; box-shadow: 0 2px 9px #182e2214; }
.sheet { width: calc(min(100cqw, 100cqh * var(--aspect)) * var(--factor)); }
.sheet + .sheet { margin-top: 12px; }
.sheet img { display: block; width: 100%; height: auto; }
.text-paper {
  width: calc(min(100cqw, 48rem) * var(--factor));
  padding: calc(clamp(14px, 3vw, 36px) * var(--factor));
  font-size: calc(16px * var(--factor));
  line-height: 1.7;
  overflow-wrap: anywhere;
}
.text-paper h1 { font-size: 1.45em; margin: 0 0 1em; }
.text-paper :deep(.el-descriptions__cell) { font-size: calc(16px * var(--factor)); line-height: 1.7; }
.text-paper :deep(.el-descriptions__label) { white-space: nowrap; }
.reader-message { padding: 22px; color: var(--muted); font-size: 14px; }
.text-paper .reader-message { padding: 0 0 12px; }
@media (max-width: 600px) { .document-viewport { scrollbar-gutter: auto; } }
</style>

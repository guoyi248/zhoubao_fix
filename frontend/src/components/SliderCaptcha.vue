<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Check, ChevronsRight, RefreshCw } from "lucide-vue-next";

export interface SliderCaptchaPayload {
  captcha_id: string;
  type: "slider";
  bg_image: string;
  piece_image: string;
  width: number;
  height: number;
  piece_size: number;
  y: number;
  expires_in: number;
}

const props = defineProps<{
  payload: SliderCaptchaPayload | null;
  loading: boolean;
  disabled?: boolean;
}>();

const emit = defineEmits<{
  refresh: [];
  "update:offset": [value: string];
  complete: [value: string];
}>();

const trackRef = ref<HTMLElement>();
const dragging = ref(false);
const settled = ref(false);
const progress = ref(0); // 0..1
let startClientX = 0;
let startProgress = 0;
const THUMB_WIDTH = 42;

const logicalX = computed(() => {
  if (!props.payload) return 0;
  const maxX = Math.max(0, props.payload.width - props.payload.piece_size);
  return progress.value * maxX;
});

const pieceStyle = computed(() => {
  if (!props.payload) return {};
  return {
    left: `${(logicalX.value / props.payload.width) * 100}%`,
    top: `${(props.payload.y / props.payload.height) * 100}%`,
    width: `${(props.payload.piece_size / props.payload.width) * 100}%`,
  };
});

const thumbLeftStyle = computed(() => `calc(${progress.value} * (100% - ${THUMB_WIDTH}px))`);
const fillWidthStyle = computed(() => `calc(${progress.value} * (100% - ${THUMB_WIDTH}px) + ${THUMB_WIDTH / 2}px)`);

watch(() => props.payload?.captcha_id, () => {
  dragging.value = false;
  settled.value = false;
  progress.value = 0;
  emit("update:offset", "");
});

function onPointerDown(event: PointerEvent) {
  if (props.disabled || props.loading || !props.payload || !trackRef.value) return;
  dragging.value = true;
  settled.value = false;
  startClientX = event.clientX;
  startProgress = progress.value;
  (event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
}

function onPointerMove(event: PointerEvent) {
  if (!dragging.value || !trackRef.value) return;
  const maxTravel = Math.max(1, trackRef.value.clientWidth - THUMB_WIDTH);
  const next = startProgress + (event.clientX - startClientX) / maxTravel;
  progress.value = Math.max(0, Math.min(1, next));
}

function onPointerUp(event: PointerEvent) {
  if (!dragging.value) return;
  dragging.value = false;
  try {
    (event.currentTarget as HTMLElement).releasePointerCapture(event.pointerId);
  } catch { /* ignore */ }
  const offset = Math.round(logicalX.value);
  if (offset < 12) {
    progress.value = 0;
    settled.value = false;
    emit("update:offset", "");
    return;
  }
  settled.value = true;
  const value = String(offset);
  emit("update:offset", value);
  emit("complete", value);
}
</script>

<template>
  <div class="slider-captcha" :class="{ dragging, settled }">
    <div class="puzzle-stage" :style="payload ? { aspectRatio: `${payload.width} / ${payload.height}` } : undefined">
      <template v-if="payload">
        <img class="puzzle-bg" :src="payload.bg_image" alt="拼图验证背景" draggable="false" />
        <img class="puzzle-piece" :src="payload.piece_image" :style="pieceStyle" alt="" draggable="false" />
      </template>
      <div v-else class="puzzle-placeholder">
        {{ loading ? "正在加载拼图…" : "拼图加载失败，请点击刷新" }}
      </div>
      <button
        type="button"
        class="puzzle-refresh"
        :disabled="loading || disabled"
        title="换一张拼图"
        aria-label="刷新拼图验证"
        @click="emit('refresh')"
      >
        <RefreshCw :size="14" />
      </button>
    </div>

    <div ref="trackRef" class="slider-track" role="group" aria-label="安全验证滑块">
      <div class="slider-fill" :style="{ width: progress > 0 ? fillWidthStyle : '0px' }"></div>
      <span class="slider-label">
        {{ settled ? "已对齐，松手或点击登录" : "向右拖动滑块完成拼图" }}
      </span>
      <button
        type="button"
        class="slider-thumb"
        :style="{ left: thumbLeftStyle }"
        :disabled="loading || disabled || !payload"
        aria-label="向右拖动滑块对齐拼图"
        @pointerdown="onPointerDown"
        @pointermove="onPointerMove"
        @pointerup="onPointerUp"
        @pointercancel="onPointerUp"
      >
        <Check v-if="settled" :size="16" />
        <ChevronsRight v-else :size="16" />
      </button>
    </div>
  </div>
</template>

<style scoped>
.slider-captcha {
  width: 100%;
  display: grid;
  gap: 8px;
  user-select: none;
  touch-action: none;
}
.puzzle-stage {
  position: relative;
  width: 100%;
  aspect-ratio: 300 / 136;
  border-radius: 12px;
  overflow: hidden;
  border: 1px solid rgb(24 58 43 / 16%);
  background: #e6efe8;
  box-shadow: inset 0 1px 2px rgb(14 36 27 / 6%);
}
.puzzle-bg {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
  pointer-events: none;
}
.puzzle-piece {
  position: absolute;
  height: auto;
  pointer-events: none;
  filter: drop-shadow(0 2px 6px rgb(12 34 24 / 42%));
}
.puzzle-placeholder {
  display: grid;
  place-items: center;
  width: 100%;
  height: 100%;
  color: var(--muted);
  font-size: 13px;
}
.puzzle-refresh {
  position: absolute;
  top: 7px;
  right: 7px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: rgb(255 255 255 / 82%);
  color: #1f4d3b;
  cursor: pointer;
  box-shadow: 0 1px 4px rgb(0 0 0 / 15%);
  transition: background 0.15s ease, transform 0.15s ease;
}
.puzzle-refresh:hover:not(:disabled) {
  background: #fff;
  transform: rotate(35deg);
}
.puzzle-refresh:disabled {
  opacity: 0.6;
  cursor: wait;
}
.slider-track {
  position: relative;
  height: 42px;
  border-radius: 11px;
  border: 1px solid rgb(24 58 43 / 18%);
  background: rgb(238 245 241 / 92%);
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: inset 0 1px 2px rgb(14 36 27 / 5%);
}
.slider-fill {
  position: absolute;
  top: 0;
  bottom: 0;
  left: 0;
  background: rgb(29 100 73 / 18%);
  pointer-events: none;
}
.slider-captcha.settled .slider-fill {
  background: rgb(29 100 73 / 28%);
}
.slider-label {
  position: relative;
  z-index: 1;
  font-size: 12.5px;
  font-weight: 500;
  color: #435e50;
  pointer-events: none;
}
.slider-thumb {
  position: absolute;
  top: 3px;
  bottom: 3px;
  z-index: 2;
  width: 42px;
  padding: 0;
  border: 1px solid rgb(29 100 73 / 28%);
  border-radius: 8px;
  background: #ffffff;
  color: #1d6449;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: grab;
  box-shadow: 0 2px 6px rgb(15 40 30 / 16%);
  transition: background-color 0.16s var(--ease-out), color 0.16s var(--ease-out), border-color 0.16s var(--ease-out), box-shadow 0.16s var(--ease-out);
}
.slider-captcha.dragging .slider-thumb {
  cursor: grabbing;
  background: #1f6e58;
  border-color: #1f6e58;
  color: #ffffff;
}
.slider-captcha.settled .slider-thumb {
  background: #23785a;
  border-color: #23785a;
  color: #ffffff;
}
.slider-thumb:disabled {
  cursor: not-allowed;
  opacity: 0.6;
}
</style>

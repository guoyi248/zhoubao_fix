<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import idlePose from "@/assets/pet/idle-pose.webp";
import { PET_ANIMATIONS, type PetAnimKey } from "@/components/whalePetActions";

const props = defineProps<{
  anim: PetAnimKey;
  facingLeft?: boolean;
  tiltDeg?: number;
  squash?: "none" | "click" | "land" | "drag";
}>();

const emit = defineEmits<{ ended: [anim: PetAnimKey] }>();

// Safari 不支持 VP9 Alpha 透明 WebM，自动降级静态形象
const isSafari = /^((?!chrome|android|crios|fxios|edg).)*safari/i.test(navigator.userAgent);
const videoFailed = ref(false);
const useVideo = computed(() => !isSafari && !videoFailed.value);

// 双缓冲 <video> 槽位：新动画首帧就绪后再无缝切换，彻底消除闪烁、黑帧与旧图串场
const slots = ref<Array<{ src: string; loop: boolean; anim: PetAnimKey }>>([
  { src: PET_ANIMATIONS.idle.src, loop: true, anim: "idle" },
  { src: "", loop: true, anim: "idle" },
]);
const activeSlot = ref<0 | 1>(0);
const videoEls = ref<Array<HTMLVideoElement | null>>([null, null]);

function setVideoRef(index: 0 | 1, el: unknown) {
  videoEls.value[index] = el instanceof HTMLVideoElement ? el : null;
}

function playSlot(index: 0 | 1) {
  const el = videoEls.value[index];
  if (!el) return;
  try { el.currentTime = 0; } catch { /* ignore */ }
  void el.play().catch(() => { /* autoplay policy */ });
}

watch(() => props.anim, (nextAnim) => {
  if (!useVideo.value) return;
  const spec = PET_ANIMATIONS[nextAnim] || PET_ANIMATIONS.idle;
  const current = slots.value[activeSlot.value]!;
  const standby: 0 | 1 = activeSlot.value === 0 ? 1 : 0;
  if (current.src === spec.src) {
    // 清理尚未加载完成的备用槽位，防止旧过渡动画随后 loadeddata 反向覆盖当前状态
    slots.value[standby] = { src: "", loop: true, anim: nextAnim };
    current.anim = nextAnim;
    current.loop = spec.loop;
    playSlot(activeSlot.value);
    return;
  }
  slots.value[standby] = { src: spec.src, loop: spec.loop, anim: nextAnim };
});

function onLoadedData(index: 0 | 1) {
  if (index !== activeSlot.value && slots.value[index]!.src) {
    activeSlot.value = index;
    const prev: 0 | 1 = index === 0 ? 1 : 0;
    videoEls.value[prev]?.pause();
  }
  playSlot(index);
}

function onEnded(index: 0 | 1) {
  if (index !== activeSlot.value) return;
  const slot = slots.value[index]!;
  if (!slot.loop) {
    emit("ended", slot.anim);
  }
}

function onError(index: 0 | 1) {
  const slot = slots.value[index];
  if (!slot) return;
  if (index === activeSlot.value && slot.src === PET_ANIMATIONS.idle.src) {
    videoFailed.value = true;
  } else if (!slot.loop) {
    emit("ended", slot.anim);
  }
}

onMounted(() => {
  if (useVideo.value) playSlot(0);
});

const poseStyle = computed(() => {
  const parts: string[] = [];
  if (props.facingLeft) parts.push("scaleX(-1)");
  if (props.tiltDeg) parts.push(`rotate(${props.tiltDeg.toFixed(1)}deg)`);
  return parts.length ? { transform: parts.join(" ") } : undefined;
});
</script>

<template>
  <div class="pet-pose-layer" :style="poseStyle">
    <div class="pet-squash-layer" :class="squash && squash !== 'none' ? `squash-${squash}` : ''">
      <template v-if="useVideo">
        <video
          v-for="idx in ([0, 1] as const)"
          :key="idx"
          :ref="el => setVideoRef(idx, el)"
          class="pet-media"
          :class="{ 'is-active': activeSlot === idx }"
          :src="slots[idx]!.src || undefined"
          :loop="slots[idx]!.loop"
          muted
          playsinline
          disablepictureinpicture
          preload="auto"
          @loadeddata="onLoadedData(idx)"
          @ended="onEnded(idx)"
          @error="onError(idx)"
        ></video>
      </template>
      <img v-else class="pet-media is-active" :src="idlePose" alt="大肥鱼桌宠" draggable="false" />
    </div>
  </div>
</template>

<style scoped>
.pet-pose-layer {
  width: 100%;
  height: 100%;
  transform-origin: center bottom;
  transition: transform 0.14s cubic-bezier(0.22, 1, 0.36, 1);
  pointer-events: none;
}
.pet-squash-layer {
  position: relative;
  width: 100%;
  height: 100%;
  transform-origin: center bottom;
  pointer-events: none;
}
.pet-media {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: contain;
  display: block;
  pointer-events: none;
  user-select: none;
  opacity: 0;
  filter: drop-shadow(0 6px 12px rgb(16 42 32 / 18%));
}
.pet-media.is-active {
  opacity: 1;
}
.squash-click {
  animation: pet-bounce 0.34s cubic-bezier(0.22, 1, 0.36, 1);
}
.squash-land {
  animation: pet-land 0.3s cubic-bezier(0.22, 1, 0.36, 1);
}
.squash-drag {
  animation: pet-stretch 0.22s ease-out forwards;
}
@keyframes pet-bounce {
  0% { transform: scale(1, 1); }
  30% { transform: scale(1.09, 0.91); }
  62% { transform: scale(0.96, 1.05); }
  100% { transform: scale(1, 1); }
}
@keyframes pet-land {
  0% { transform: scale(0.97, 1.03); }
  40% { transform: scale(1.1, 0.9); }
  75% { transform: scale(0.98, 1.02); }
  100% { transform: scale(1, 1); }
}
@keyframes pet-stretch {
  0% { transform: scale(1, 1); }
  100% { transform: scale(0.95, 1.05); }
}
</style>

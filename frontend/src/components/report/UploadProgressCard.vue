<script setup lang="ts">
import { computed } from "vue";
import { Loader2, UploadCloud } from "lucide-vue-next";
import { formatBytes, type UploadProgress } from "@/utils/reportUpload";

const props = defineProps<{ progress: UploadProgress }>();

const isProcessing = computed(() => props.progress.stage === "processing");
const statusText = computed(() =>
  isProcessing.value ? "文件已传输，正在安全扫描并生成预览…" : `正在上传 ${props.progress.percent}%`,
);
</script>

<template>
  <div class="upload-progress-card" role="status" aria-live="polite">
    <div class="up-head">
      <span class="up-icon" :class="{ spinning: isProcessing }" aria-hidden="true">
        <Loader2 v-if="isProcessing" :size="16" :stroke-width="2" />
        <UploadCloud v-else :size="16" :stroke-width="1.9" />
      </span>
      <div class="up-meta">
        <strong class="up-name" :title="progress.filename">{{ progress.filename }}</strong>
        <small class="up-sub">
          <span>{{ statusText }}</span>
          <span class="num-font">
            {{ formatBytes(progress.loaded) }} / {{ formatBytes(progress.total) }}
          </span>
        </small>
      </div>
      <span class="up-pct num-font">{{ isProcessing ? "处理中" : progress.percent + "%" }}</span>
    </div>
    <div
      class="up-track"
      role="progressbar"
      :aria-valuenow="progress.percent"
      aria-valuemin="0"
      aria-valuemax="100"
    >
      <div
        class="up-fill"
        :class="{ processing: isProcessing }"
        :style="{ width: Math.max(progress.percent, 4) + '%' }"
      ></div>
    </div>
  </div>
</template>

<style scoped>
.upload-progress-card {
  padding: 14px 16px;
  border-radius: 13px;
  border: 1px solid rgb(26 94 69 / 22%);
  background: linear-gradient(155deg, rgb(255 255 255 / 92%) 0%, rgb(235 246 239 / 84%) 100%);
  box-shadow: 0 6px 20px -12px rgb(20 72 51 / 28%);
}
.up-head {
  display: flex;
  align-items: center;
  gap: 11px;
  margin-bottom: 10px;
}
.up-icon {
  display: inline-grid;
  place-items: center;
  width: 32px;
  height: 32px;
  flex: none;
  border-radius: 9px;
  background: var(--soft);
  color: var(--teal);
}
.up-icon.spinning svg {
  animation: up-spin 1s linear infinite;
}
@keyframes up-spin {
  to { transform: rotate(360deg); }
}
.up-meta {
  flex: 1;
  min-width: 0;
}
.up-name {
  display: block;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--ink);
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.up-sub {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 4px 12px;
  margin-top: 2px;
  color: var(--muted);
  font-size: 12px;
}
.up-pct {
  flex: none;
  font-size: 13px;
  font-weight: 700;
  color: var(--teal);
}
.up-track {
  height: 7px;
  border-radius: var(--radius-pill);
  background: rgb(20 48 36 / 10%);
  overflow: hidden;
}
.up-fill {
  position: relative;
  height: 100%;
  border-radius: var(--radius-pill);
  background: linear-gradient(90deg, var(--teal) 0%, #2f8b68 100%);
  transition: width 160ms var(--ease-out);
}
.up-fill.processing::after {
  content: "";
  position: absolute;
  inset: 0;
  background: linear-gradient(
    90deg,
    transparent 0%,
    rgb(255 255 255 / 45%) 50%,
    transparent 100%
  );
  animation: up-shimmer 1.2s ease-in-out infinite;
}
@keyframes up-shimmer {
  from { transform: translateX(-100%); }
  to { transform: translateX(100%); }
}
@media (prefers-reduced-motion: reduce) {
  .up-icon.spinning svg,
  .up-fill.processing::after {
    animation: none;
  }
}
</style>

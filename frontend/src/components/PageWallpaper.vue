<script setup lang="ts">
import { ref, watch } from "vue";
import { useBrandingStore } from "@/stores/branding";
import forest from "@/assets/wallpapers/forest.webp";

const branding = useBrandingStore();
const fallback = ref(false);
watch(() => branding.wallpaperUrl, () => { fallback.value = false; });
</script>

<template>
  <div class="page-wallpaper" :data-scene="branding.wallpaperMode" aria-hidden="true">
    <img :src="fallback ? forest : branding.wallpaperUrl" alt="" @error="fallback = true" />
  </div>
</template>

<style scoped>
.page-wallpaper {
  position: fixed;
  z-index: -1;
  inset: 0;
  pointer-events: none;
  background: #e6eee8;
}
.page-wallpaper img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
  filter: saturate(0.86) contrast(0.94);
  transform: scale(1.01);
}
/* 轻雾柔化层：保留壁纸意境，同时压制高反差暗影与杂色，避免前景卡片产生脏斑 */
.page-wallpaper::after {
  content: "";
  position: absolute;
  inset: 0;
  background: linear-gradient(
    180deg,
    rgb(245 249 246 / 52%) 0%,
    rgb(241 246 243 / 42%) 48%,
    rgb(244 248 245 / 56%) 100%
  );
  -webkit-backdrop-filter: blur(3px);
  backdrop-filter: blur(3px);
}
</style>

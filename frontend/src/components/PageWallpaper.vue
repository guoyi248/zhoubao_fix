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
.page-wallpaper { position:fixed; z-index:-1; inset:0; pointer-events:none; background:#d3e0d0; }
.page-wallpaper img { position:absolute; inset:0; width:100%; height:100%; object-fit:cover; }
</style>

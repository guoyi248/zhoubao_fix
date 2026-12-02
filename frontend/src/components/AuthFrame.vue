<script setup lang="ts">
import { computed, onMounted } from "vue";
import { useBrandingStore } from "@/stores/branding";

const branding = useBrandingStore();
const bgStyle = computed(() => ({
  backgroundImage: `url("${branding.wallpaperUrl}")`,
}));
onMounted(() => { void branding.load(); });
</script>

<template>
  <main class="auth-bg" :style="bgStyle">
    <section class="auth-shell" aria-labelledby="auth-title">
      <header class="auth-brand">
        <span class="brand-mark" aria-hidden="true"></span>
        <span class="brand-title">{{ branding.siteName }}</span>
      </header>
      <div class="auth-form"><slot /></div>
    </section>
  </main>
</template>

<style scoped>
.auth-bg {
  position: relative;
  min-height: 100dvh;
  display: grid;
  place-items: center;
  padding: clamp(20px, 4vw, 44px);
  background-color: #dce9df;
  background-position: center;
  background-size: cover;
  background-repeat: no-repeat;
  isolation: isolate;
}
/* 柔和边缘暗角，让居中登录卡片自然聚焦，同时保留静态壁纸质感 */
.auth-bg::before {
  content: "";
  position: fixed;
  inset: 0;
  z-index: -1;
  background: radial-gradient(circle at 50% 42%, rgb(16 36 27 / 8%) 0%, rgb(12 28 21 / 34%) 100%);
  pointer-events: none;
}

.auth-shell {
  width: min(424px, 100%);
  min-width: 0;
  padding: clamp(28px, 4vw, 40px) clamp(24px, 4vw, 38px) clamp(26px, 3.6vw, 34px);
  border: 1px solid rgb(255 255 255 / 82%);
  border-radius: 22px;
  background: rgb(250 253 251 / 92%);
  box-shadow:
    inset 0 1px 0 rgb(255 255 255 / 90%),
    0 2px 6px rgb(12 34 25 / 8%),
    0 24px 60px -16px rgb(10 30 22 / 38%);
}
@supports ((backdrop-filter: blur(1px)) or (-webkit-backdrop-filter: blur(1px))) {
  .auth-shell {
    background: rgb(249 253 250 / 84%);
    -webkit-backdrop-filter: blur(26px) saturate(135%);
    backdrop-filter: blur(26px) saturate(135%);
  }
}

.auth-brand {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}
.brand-title {
  color: var(--ink);
  font-family: var(--font-display);
  font-size: 19px;
  font-weight: 600;
  letter-spacing: 0.04em;
}

.auth-form :deep(h1) {
  margin: 24px 0 8px;
  color: var(--ink);
  font-family: var(--font-display);
  font-size: 32px;
  font-weight: 600;
  letter-spacing: 0.03em;
  line-height: 1.24;
}
.auth-form :deep(.auth-lead) {
  margin: 0 0 22px;
  color: #4d6458;
  font-size: 13.5px;
  line-height: 1.5;
}
.auth-form :deep(.el-form-item) { margin-bottom: 16px; }
.auth-form :deep(.el-form-item__label) {
  padding-bottom: 6px;
  color: #213d31;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.3;
}
.auth-form :deep(.el-input__wrapper) {
  min-height: 44px;
  padding: 2px 13px;
  border-radius: 11px;
  background: rgb(255 255 255 / 92%);
  box-shadow: 0 0 0 1px rgb(24 58 43 / 16%) inset, 0 1px 2px rgb(16 38 28 / 4%);
  transition: box-shadow 0.16s var(--ease-out), background-color 0.16s var(--ease-out);
}
.auth-form :deep(.el-input__wrapper:hover) {
  box-shadow: 0 0 0 1px rgb(24 58 43 / 30%) inset;
}
.auth-form :deep(.el-input__wrapper.is-focus) {
  background: #ffffff;
  box-shadow: 0 0 0 1.5px var(--teal) inset, 0 0 0 3.5px rgb(29 100 73 / 14%);
}
.auth-form :deep(.el-button--primary) {
  width: 100%;
  height: 44px;
  border-radius: 11px;
  font-size: 15px;
  font-weight: 650;
  letter-spacing: 0.02em;
  background: linear-gradient(180deg, #227254 0%, #1a5c43 100%);
  border-color: #18573f;
}
.auth-form :deep(.el-button--primary:hover:not(.is-disabled)) {
  background: linear-gradient(180deg, #267d5c 0%, #1d664a 100%);
}
.auth-form :deep(.el-button--primary.is-disabled) {
  background: #c7d9ce;
  border-color: #c7d9ce;
  color: #ffffff;
  box-shadow: none;
}
.auth-form :deep(.el-form-item:last-child) { margin: 18px 0 0; }
.auth-form :deep(.el-alert) { margin: 12px 0 4px; border-radius: 10px; }

@media (max-width: 620px) {
  .auth-bg { background-position: 78% center; padding: 16px; }
  .auth-shell { padding: 24px 20px; border-radius: 18px; }
}
@media (prefers-reduced-transparency: reduce) {
  .auth-shell { background: #f8fbf9; -webkit-backdrop-filter: none; backdrop-filter: none; }
}
</style>

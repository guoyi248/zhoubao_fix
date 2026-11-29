<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { Refresh } from "@element-plus/icons-vue";
import AuthFrame from "@/components/AuthFrame.vue";
import { useUserStore } from "@/stores/user";
import api from "@/utils/api";

interface CaptchaPayload {
  captcha_id: string;
  image: string;
  expires_in: number;
}

const router = useRouter();
const route = useRoute();
const userStore = useUserStore();
const form = ref({ username: "", password: "", captcha_code: "" });
const captchaId = ref("");
const captchaImage = ref("");
const captchaLoading = ref(false);
const loading = ref(false);
const error = ref("");

async function loadCaptcha() {
  if (captchaLoading.value) return;
  captchaLoading.value = true;
  try {
    const { data } = await api.get<CaptchaPayload>("/auth/captcha");
    captchaId.value = data.captcha_id;
    captchaImage.value = data.image;
    form.value.captcha_code = "";
  } catch (e: any) {
    error.value = e.response?.data?.message || e.message || "图形验证码加载失败，请点击重试";
  } finally {
    captchaLoading.value = false;
  }
}

async function handleLogin() {
  if (loading.value || !form.value.username || !form.value.password || !form.value.captcha_code.trim()) return;
  loading.value = true;
  error.value = "";
  try {
    await userStore.login(
      form.value.username,
      form.value.password,
      undefined,
      captchaId.value,
      form.value.captcha_code.trim(),
    );
    const next = typeof route.query.next === "string" ? route.query.next : "/";
    const dest = next.startsWith("/") && !next.startsWith("//") && !next.includes("\\") ? router.resolve(next) : null;
    await router.replace(dest?.matched.length && !["login", "activate"].includes(String(dest.name)) ? dest.fullPath : "/");
  } catch (e: any) {
    error.value = e.response?.data?.message || e.message || "登录失败，请重试";
    // 验证码为一次性挑战，无论密码还是验证码失败均立即刷新
    const status = e.response?.status;
    if (status !== 429) {
      await loadCaptcha();
    } else {
      form.value.captcha_code = "";
    }
  } finally {
    loading.value = false;
  }
}

onMounted(loadCaptcha);
</script>

<template>
  <AuthFrame>
    <h1 id="auth-title">登录工作区</h1>
    <el-form label-position="top" @submit.prevent="handleLogin">
      <el-form-item label="账号">
        <el-input v-model="form.username" autocomplete="username" placeholder="工号或用户名" />
      </el-form-item>
      <el-form-item label="密码">
        <el-input v-model="form.password" autocomplete="current-password" type="password" show-password placeholder="请输入密码" />
      </el-form-item>
      <el-form-item label="验证码">
        <div class="captcha-row">
          <el-input
            v-model="form.captcha_code"
            maxlength="4"
            autocomplete="off"
            spellcheck="false"
            placeholder="请输入验证码"
            aria-label="图形验证码"
          />
          <button
            type="button"
            class="captcha-box"
            :disabled="captchaLoading"
            title="点击刷新验证码"
            aria-label="刷新图形验证码"
            @click="loadCaptcha"
          >
            <img v-if="captchaImage" :src="captchaImage" alt="图形验证码" />
            <span v-else class="captcha-fallback">
              <el-icon><Refresh /></el-icon>
              {{ captchaLoading ? "加载中" : "获取" }}
            </span>
          </button>
        </div>
      </el-form-item>
      <el-alert v-if="error" type="error" :closable="false" :title="error" show-icon />
      <el-form-item>
        <el-button
          type="primary"
          native-type="submit"
          :loading="loading"
          :disabled="!form.username || !form.password || !form.captcha_code.trim() || !captchaId"
        >登录</el-button>
      </el-form-item>
    </el-form>
  </AuthFrame>
</template>

<style scoped>
.captcha-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 140px;
  gap: 10px;
  width: 100%;
  align-items: stretch;
}
.captcha-box {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 140px;
  height: 40px;
  padding: 0;
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--glass-field);
  cursor: pointer;
  transition: border-color 0.15s ease, opacity 0.15s ease;
}
.captcha-box:hover:not(:disabled) {
  border-color: var(--teal);
}
.captcha-box:disabled {
  opacity: 0.65;
  cursor: wait;
}
.captcha-box img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
  user-select: none;
}
.captcha-fallback {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--muted);
  font-size: 12px;
}
.captcha-hint {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  margin-top: 4px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.4;
}
.captcha-refresh {
  padding: 0;
  font-size: 12px;
}
</style>

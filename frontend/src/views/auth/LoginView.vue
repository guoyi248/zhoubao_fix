<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import AuthFrame from "@/components/AuthFrame.vue";
import SliderCaptcha, { type SliderCaptchaPayload } from "@/components/SliderCaptcha.vue";
import { useUserStore } from "@/stores/user";
import api from "@/utils/api";

const router = useRouter();
const route = useRoute();
const userStore = useUserStore();
const form = ref({ username: "", password: "", captcha_code: "" });
const captcha = ref<SliderCaptchaPayload | null>(null);
const captchaLoading = ref(false);
const loading = ref(false);
const error = ref("");

async function loadCaptcha() {
  if (captchaLoading.value) return;
  captchaLoading.value = true;
  try {
    const { data } = await api.get<SliderCaptchaPayload>("/auth/captcha");
    captcha.value = data;
    form.value.captcha_code = "";
  } catch (e: any) {
    captcha.value = null;
    error.value = e.response?.data?.message || e.message || "拼图验证加载失败，请点击刷新";
  } finally {
    captchaLoading.value = false;
  }
}

async function handleLogin() {
  if (loading.value || !form.value.username || !form.value.password || !form.value.captcha_code || !captcha.value) return;
  loading.value = true;
  error.value = "";
  try {
    await userStore.login(
      form.value.username,
      form.value.password,
      undefined,
      captcha.value.captcha_id,
      form.value.captcha_code,
    );
    const next = typeof route.query.next === "string" ? route.query.next : "/";
    const dest = next.startsWith("/") && !next.startsWith("//") && !next.includes("\\") ? router.resolve(next) : null;
    await router.replace(
      dest?.matched.length && !["login", "activate", "forgot-password", "reset-password"].includes(String(dest.name))
        ? dest.fullPath
        : "/",
    );
  } catch (e: any) {
    error.value = e.response?.data?.message || e.message || "登录失败，请重试";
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

function onSliderComplete(offset: string) {
  form.value.captcha_code = offset;
  if (form.value.username.trim() && form.value.password) {
    void handleLogin();
  }
}

onMounted(loadCaptcha);
</script>

<template>
  <AuthFrame>
    <h1 id="auth-title">登录工作区</h1>
    <p class="auth-lead">输入账号密码并拖动拼图，快速进入本周周报空间</p>
    <el-form label-position="top" @submit.prevent="handleLogin">
      <el-form-item label="账号">
        <el-input v-model="form.username" autocomplete="username" placeholder="工号或用户名" />
      </el-form-item>
      <el-form-item>
        <template #label>
          <span class="pwd-label-row">
            <span>密码</span>
            <router-link to="/forgot-password" class="forgot-link">忘记密码？</router-link>
          </span>
        </template>
        <el-input v-model="form.password" autocomplete="current-password" type="password" show-password placeholder="请输入密码" />
      </el-form-item>
      <el-form-item label="安全验证">
        <SliderCaptcha
          :payload="captcha"
          :loading="captchaLoading"
          :disabled="loading"
          @refresh="loadCaptcha"
          @update:offset="form.captcha_code = $event"
          @complete="onSliderComplete"
        />
      </el-form-item>
      <el-alert v-if="error" type="error" :closable="false" :title="error" show-icon />
      <el-form-item>
        <el-button
          type="primary"
          native-type="submit"
          :loading="loading"
          :disabled="!form.username || !form.password || !form.captcha_code || !captcha"
        >登录</el-button>
      </el-form-item>
    </el-form>
  </AuthFrame>
</template>

<style scoped>
.pwd-label-row {
  display: inline-flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
}
:deep(.el-form-item__label) {
  width: 100%;
}
.forgot-link {
  font-size: 12.5px;
  font-weight: 500;
  color: var(--teal);
  text-decoration: none;
}
.forgot-link:hover {
  text-decoration: underline;
}
</style>

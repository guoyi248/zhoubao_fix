<script setup lang="ts">
import { onMounted, ref } from "vue";
import AuthFrame from "@/components/AuthFrame.vue";
import SliderCaptcha, { type SliderCaptchaPayload } from "@/components/SliderCaptcha.vue";
import api from "@/utils/api";

const identifier = ref("");
const captcha = ref<SliderCaptchaPayload | null>(null);
const captchaCode = ref("");
const captchaLoading = ref(false);
const loading = ref(false);
const error = ref("");
const successMessage = ref("");

async function loadCaptcha() {
  if (captchaLoading.value) return;
  captchaLoading.value = true;
  try {
    const { data } = await api.get<SliderCaptchaPayload>("/auth/captcha");
    captcha.value = data;
    captchaCode.value = "";
  } catch (e: any) {
    captcha.value = null;
    error.value = e.response?.data?.message || e.message || "拼图验证加载失败，请点击刷新";
  } finally {
    captchaLoading.value = false;
  }
}

async function handleSubmit() {
  if (loading.value || !identifier.value.trim() || !captchaCode.value || !captcha.value) return;
  loading.value = true;
  error.value = "";
  try {
    const { data } = await api.post<{ detail: string }>("/auth/password-reset/request", {
      identifier: identifier.value.trim(),
      captcha_id: captcha.value.captcha_id,
      captcha_code: captchaCode.value,
    });
    successMessage.value = data.detail || "重置密码邮件已发送，请查收邮箱。";
  } catch (e: any) {
    error.value = e.response?.data?.message || e.message || "发送失败，请稍后重试";
    if (e.response?.status !== 429) {
      await loadCaptcha();
    } else {
      captchaCode.value = "";
    }
  } finally {
    loading.value = false;
  }
}

function onSliderComplete(offset: string) {
  captchaCode.value = offset;
  if (identifier.value.trim()) {
    void handleSubmit();
  }
}

function resetAgain() {
  successMessage.value = "";
  error.value = "";
  void loadCaptcha();
}

onMounted(loadCaptcha);
</script>

<template>
  <AuthFrame>
    <h1 id="auth-title">找回密码</h1>
    <p class="auth-lead">输入你的账号或已绑定邮箱，系统将向对应邮箱发送一次性重置链接</p>

    <div v-if="successMessage" class="sent-box">
      <el-alert type="success" :closable="false" show-icon :title="successMessage" />
      <p class="sent-tip">如果未绑定邮箱或无法收到邮件，请联系管理员在「用户管理」中为你重置密码。</p>
      <div class="sent-actions">
        <router-link to="/login" class="back-primary">返回登录</router-link>
        <button type="button" class="link-button" @click="resetAgain">重新发送</button>
      </div>
    </div>

    <el-form v-else label-position="top" @submit.prevent="handleSubmit">
      <el-form-item label="账号或绑定邮箱">
        <el-input
          v-model="identifier"
          autocomplete="username"
          placeholder="请输入工号、用户名或邮箱"
          :disabled="loading"
        />
      </el-form-item>
      <el-form-item label="安全验证">
        <SliderCaptcha
          :payload="captcha"
          :loading="captchaLoading"
          :disabled="loading"
          @refresh="loadCaptcha"
          @update:offset="captchaCode = $event"
          @complete="onSliderComplete"
        />
      </el-form-item>
      <el-alert v-if="error" type="error" :closable="false" :title="error" show-icon />
      <el-form-item>
        <el-button
          type="primary"
          native-type="submit"
          :loading="loading"
          :disabled="!identifier.trim() || !captchaCode || !captcha"
        >发送重置链接</el-button>
      </el-form-item>
      <div class="auth-foot">
        <router-link to="/login" class="link-button">想起密码了？返回登录</router-link>
      </div>
    </el-form>
  </AuthFrame>
</template>

<style scoped>
.sent-box {
  display: grid;
  gap: 14px;
}
.sent-tip {
  color: var(--muted);
  font-size: 13px;
  line-height: 1.65;
}
.sent-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 6px;
}
.back-primary {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 40px;
  padding: 0 20px;
  border-radius: 10px;
  background: linear-gradient(180deg, #227254 0%, #1a5c43 100%);
  color: #ffffff;
  font-size: 14px;
  font-weight: 600;
  text-decoration: none;
}
.back-primary:hover {
  color: #ffffff;
  background: linear-gradient(180deg, #267d5c 0%, #1d664a 100%);
}
.auth-foot {
  display: flex;
  justify-content: center;
  margin-top: 14px;
}
</style>

<script setup lang="ts">
import { computed, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import AuthFrame from "@/components/AuthFrame.vue";
import api from "@/utils/api";

const route = useRoute();
const router = useRouter();

const token = ref(typeof route.query.token === "string" ? route.query.token : "");
const newPassword = ref("");
const confirmPassword = ref("");
const loading = ref(false);
const error = ref("");

const canSubmit = computed(
  () => !loading.value && !!token.value && newPassword.value.length >= 8 && confirmPassword.value.length > 0,
);

async function handleReset() {
  if (!canSubmit.value) return;
  error.value = "";
  if (newPassword.value.length < 8) {
    error.value = "新密码长度不能少于 8 位。";
    return;
  }
  if (newPassword.value !== confirmPassword.value) {
    error.value = "两次输入的新密码不一致。";
    return;
  }
  loading.value = true;
  try {
    await api.post("/auth/password-reset/confirm", {
      token: token.value,
      new_password: newPassword.value,
    });
    ElMessage.success("密码已重置，请使用新密码登录");
    await router.replace("/login");
  } catch (e: any) {
    error.value = e.response?.data?.message || e.message || "重置失败，链接可能已失效";
  } finally {
    loading.value = false;
  }
}
</script>

<template>
  <AuthFrame>
    <h1 id="auth-title">重置密码</h1>
    <p class="auth-lead">设置一个新的登录密码，完成后其他设备的登录状态将自动失效</p>
    <el-form label-position="top" @submit.prevent="handleReset">
      <el-alert
        v-if="!token"
        type="warning"
        :closable="false"
        show-icon
        title="未检测到有效的重置令牌，请从重置邮件中的完整链接进入。"
      />
      <el-form-item label="新密码">
        <el-input
          v-model="newPassword"
          type="password"
          autocomplete="new-password"
          show-password
          placeholder="至少 8 位，建议包含字母与数字"
          :disabled="!token || loading"
        />
      </el-form-item>
      <el-form-item label="确认新密码">
        <el-input
          v-model="confirmPassword"
          type="password"
          autocomplete="new-password"
          show-password
          placeholder="请再次输入新密码"
          :disabled="!token || loading"
        />
      </el-form-item>
      <el-alert v-if="error" type="error" :closable="false" :title="error" show-icon />
      <el-form-item>
        <el-button type="primary" native-type="submit" :disabled="!canSubmit" :loading="loading">
          确认重置密码
        </el-button>
      </el-form-item>
      <div class="auth-foot">
        <router-link to="/forgot-password" class="link-button">重新获取链接</router-link>
        <router-link to="/login" class="link-button">返回登录</router-link>
      </div>
    </el-form>
  </AuthFrame>
</template>

<style scoped>
.auth-foot {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-top: 14px;
}
</style>

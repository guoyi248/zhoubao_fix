<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { ElMessage } from "element-plus";
import api from "@/utils/api";

const props = defineProps<{ modelValue: boolean }>();
const emit = defineEmits<{ (e: "update:modelValue", value: boolean): void }>();

const visible = computed({
  get: () => props.modelValue,
  set: (v: boolean) => emit("update:modelValue", v),
});

const form = reactive({
  old_password: "",
  new_password: "",
  confirm_password: "",
});
const saving = ref(false);
const error = ref("");

watch(visible, (open) => {
  if (open) {
    form.old_password = "";
    form.new_password = "";
    form.confirm_password = "";
    error.value = "";
  }
});

const canSubmit = computed(
  () =>
    !saving.value &&
    form.old_password.length > 0 &&
    form.new_password.length >= 8 &&
    form.confirm_password.length > 0,
);

function parseError(cause: any): string {
  const data = cause?.response?.data;
  if (data && typeof data === "object") {
    if (typeof data.message === "string" && data.message) return data.message;
    if (typeof data.detail === "string" && data.detail) return data.detail;
    const first = Object.values(data).find(Array.isArray) as string[] | undefined;
    if (first?.length) return first.join(" ");
  }
  return cause?.message || "密码修改失败，请重试";
}

async function submit() {
  if (saving.value) return;
  error.value = "";
  if (form.new_password.length < 8) {
    error.value = "新密码长度不能少于 8 位。";
    return;
  }
  if (form.new_password !== form.confirm_password) {
    error.value = "两次输入的新密码不一致。";
    return;
  }
  if (form.new_password === form.old_password) {
    error.value = "新密码不能与当前密码相同。";
    return;
  }
  saving.value = true;
  try {
    await api.post("/auth/change-password", {
      old_password: form.old_password,
      new_password: form.new_password,
    });
    ElMessage.success("密码已修改，其他登录设备已自动下线");
    visible.value = false;
  } catch (cause) {
    error.value = parseError(cause);
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <el-dialog
    v-model="visible"
    title="修改密码"
    width="min(420px, 92vw)"
    :close-on-click-modal="false"
    :show-close="!saving"
    :close-on-press-escape="!saving"
    append-to-body
  >
    <p class="pwd-lead">修改成功后，当前设备保持登录，其他设备将自动退出。</p>
    <el-form label-position="top" @submit.prevent="submit">
      <el-form-item label="当前密码">
        <el-input
          v-model="form.old_password"
          type="password"
          show-password
          autocomplete="current-password"
          placeholder="请输入当前密码"
          :disabled="saving"
        />
      </el-form-item>
      <el-form-item label="新密码">
        <el-input
          v-model="form.new_password"
          type="password"
          show-password
          autocomplete="new-password"
          placeholder="至少 8 位，建议包含字母与数字"
          :disabled="saving"
        />
      </el-form-item>
      <el-form-item label="确认新密码">
        <el-input
          v-model="form.confirm_password"
          type="password"
          show-password
          autocomplete="new-password"
          placeholder="请再次输入新密码"
          :disabled="saving"
        />
      </el-form-item>
      <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon class="pwd-error" />
    </el-form>
    <template #footer>
      <el-button :disabled="saving" @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" :disabled="!canSubmit" @click="submit">确认修改</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.pwd-lead {
  margin: -6px 0 18px;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.6;
}
.pwd-error {
  margin-top: 4px;
  border-radius: 10px;
}
</style>

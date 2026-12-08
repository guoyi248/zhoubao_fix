/**
 * 用户状态管理（Pinia）。
 * 仅保存会话 UI 状态，不缓存敏感数据到持久化存储。
 */
import { defineStore } from "pinia";
import { ref, computed } from "vue";
import api from "@/utils/api";

export interface UserInfo {
  id: number;
  username: string;
  display_name: string;
  role: "member" | "admin";
  department_name: string;
  totp_enabled: boolean;
}

export const useUserStore = defineStore("user", () => {
  const user = ref<UserInfo | null>(null);
  const loading = ref(false);
  let lastVerifiedAt = 0;
  let inFlightMe: Promise<UserInfo | null> | null = null;

  const isAuthenticated = computed(() => user.value !== null);
  const isAdmin = computed(() => user.value?.role === "admin");

  function isSessionFresh(ttlMs = 60_000) {
    return user.value !== null && Date.now() - lastVerifiedAt < ttlMs;
  }

  async function fetchMe() {
    if (inFlightMe) return inFlightMe;
    loading.value = true;
    inFlightMe = (async () => {
      try {
        const { data } = await api.get<UserInfo>("/me/");
        user.value = data;
        lastVerifiedAt = Date.now();
        return data;
      } catch (err: any) {
        const status = err?.response?.status;
        // 仅在首次未登录或明确 401/403 鉴权失败时清空会话，避免短暂网络波动误踢出登录
        if (!user.value || status === 401 || status === 403) {
          user.value = null;
          lastVerifiedAt = 0;
        }
        return user.value;
      } finally {
        loading.value = false;
        inFlightMe = null;
      }
    })();
    return inFlightMe;
  }

  async function login(
    username: string,
    password: string,
    totpCode?: string,
    captchaId?: string,
    captchaCode?: string,
  ) {
    const { data } = await api.post<UserInfo>("/auth/login", {
      username,
      password,
      totp_code: totpCode,
      captcha_id: captchaId || undefined,
      captcha_code: captchaCode || "",
    });
    user.value = data;
    lastVerifiedAt = Date.now();
    return data;
  }

  async function logout() {
    try {
      await api.post("/auth/logout");
    } finally {
      user.value = null;
      lastVerifiedAt = 0;
      window.dispatchEvent(new Event("weekly:logout"));
    }
  }

  function clearUser() {
    user.value = null;
    lastVerifiedAt = 0;
  }

  return {
    user,
    loading,
    isAuthenticated,
    isAdmin,
    isSessionFresh,
    fetchMe,
    login,
    logout,
    clearUser,
  };
});

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { ElMessage } from "element-plus";
import api from "@/utils/api";

interface GitHubCfg {
  org_login: string;
  org_title: string;
  api_base_url: string;
  proxy_url: string;
  has_token: boolean;
  last_synced_at: string | null;
}

const form = ref<GitHubCfg>({
  org_login: "hubu-mdzhang",
  org_title: "湖大地理信息服务与AI研究小组",
  api_base_url: "https://api.github.com",
  proxy_url: "",
  has_token: false,
  last_synced_at: null,
});
const newToken = ref("");
const clearToken = ref(false);
const loading = ref(true);
const saving = ref(false);
const testing = ref(false);
const syncing = ref(false);
const message = ref("");
const error = ref("");

async function load() {
  loading.value = true;
  error.value = "";
  try {
    const { data } = await api.get<GitHubCfg>("/achievements/github-config");
    form.value = data;
    newToken.value = "";
    clearToken.value = false;
  } catch (e: any) {
    error.value = e.message || "GitHub 配置加载失败";
  } finally {
    loading.value = false;
  }
}

async function save() {
  if (saving.value) return;
  saving.value = true;
  error.value = "";
  message.value = "";
  try {
    const payload: Record<string, unknown> = {
      org_login: form.value.org_login.trim(),
      org_title: form.value.org_title.trim(),
      api_base_url: form.value.api_base_url.trim() || "https://api.github.com",
      proxy_url: form.value.proxy_url.trim(),
    };
    if (clearToken.value) {
      payload.clear_token = true;
    } else if (newToken.value.trim()) {
      payload.token = newToken.value.trim();
    }
    const { data } = await api.patch<GitHubCfg>("/achievements/github-config", payload);
    form.value = data;
    newToken.value = "";
    clearToken.value = false;
    ElMessage.success("GitHub 仓库配置已保存");
  } catch (e: any) {
    error.value = e.message || "配置保存失败";
  } finally {
    saving.value = false;
  }
}

async function testConnection() {
  if (testing.value) return;
  testing.value = true;
  error.value = "";
  message.value = "";
  try {
    const { data } = await api.post<{
      org_login: string;
      org_name: string;
      total_repos: number;
      private_repos: number;
      public_repos: number;
    }>("/achievements/github-config/test");
    message.value = `连接成功：${data.org_name}（${data.org_login}），共检测到 ${data.total_repos} 个仓库（公开 ${data.public_repos} / 私有 ${data.private_repos}）。`;
  } catch (e: any) {
    error.value = e.message || "连通性测试失败";
  } finally {
    testing.value = false;
  }
}

async function syncNow() {
  if (syncing.value) return;
  syncing.value = true;
  error.value = "";
  message.value = "";
  try {
    const { data } = await api.post<{ synced_count: number; synced_at: string }>("/achievements/repos/sync");
    form.value.last_synced_at = data.synced_at;
    message.value = `同步完成，已更新 ${data.synced_count} 个团队仓库到本地缓存。`;
    ElMessage.success(`已同步 ${data.synced_count} 个仓库`);
  } catch (e: any) {
    error.value = e.message || "仓库同步失败";
  } finally {
    syncing.value = false;
  }
}

onMounted(load);
</script>

<template>
  <section class="panel gh-settings" v-loading="loading">
    <header class="panel-head">
      <h2>GitHub 仓库配置</h2>
      <router-link to="/achievements" class="link-button">团队成果 →</router-link>
    </header>

    <form class="gh-form" @submit.prevent="save">
      <div class="field-grid">
        <label>
          GitHub 组织 / 账号名
          <input v-model.trim="form.org_login" required placeholder="例如 hubu-mdzhang" />
        </label>
        <label>
          团队展示名称
          <input v-model.trim="form.org_title" required placeholder="例如 湖大地理信息服务与AI研究小组" />
        </label>
        <label>
          GitHub API 地址
          <input v-model.trim="form.api_base_url" type="url" placeholder="https://api.github.com" />
        </label>
        <label>
          HTTP / SOCKS 代理（选填）
          <input v-model.trim="form.proxy_url" placeholder="例如 http://127.0.0.1:7890（直连不通时填写）" />
        </label>
      </div>

      <div class="token-box">
        <div class="token-head">
          <label for="gh-pat">只读访问令牌（Personal Access Token，读取私有仓库必填）</label>
          <span class="pill" :class="form.has_token && !clearToken ? 'good' : ''">
            {{ clearToken ? '保存后清除' : form.has_token ? '已加密配置' : '未配置（仅公开仓库）' }}
          </span>
        </div>
        <div class="token-row">
          <input
            id="gh-pat"
            v-model="newToken"
            type="password"
            autocomplete="new-password"
            :disabled="clearToken"
            :placeholder="form.has_token ? '留空将保留已加密的令牌，输入新令牌可覆盖' : '粘贴 github_pat_... 或 ghp_...（只需只读权限）'"
          />
          <el-button v-if="form.has_token" @click="clearToken = !clearToken; newToken = ''">
            {{ clearToken ? '撤销清除' : '清除令牌' }}
          </el-button>
        </div>
        <p class="hint">
          私有仓库需配置 <strong>Fine-grained PAT</strong>（仅授予 <code>Contents</code> 与 <code>Metadata</code> 只读权限），令牌后端加密存储。
        </p>
      </div>

      <el-alert v-if="error" type="error" :closable="false" show-icon :title="error" />
      <el-alert v-if="message" type="success" :closable="false" show-icon :title="message" />

      <div class="gh-actions">
        <el-button type="primary" native-type="submit" :loading="saving">保存配置</el-button>
        <el-button :loading="testing" :disabled="saving || syncing" @click="testConnection">测试连通性</el-button>
        <el-button :loading="syncing" :disabled="saving || testing" @click="syncNow">立即同步全部仓库</el-button>
      </div>
    </form>
  </section>
</template>

<style scoped>
.gh-settings { display: grid; gap: 18px; }
.gh-form { display: grid; gap: 18px; }
.field-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px 16px;
}
.gh-form label {
  display: grid;
  gap: 6px;
  font-size: 13px;
  font-weight: 600;
  color: var(--ink-soft);
}
.gh-form input {
  width: 100%;
  padding: 9px 12px;
  border: 1px solid var(--line-strong);
  border-radius: 10px;
  background: var(--glass-field);
  color: var(--ink);
  font-size: 14px;
  font-weight: 400;
}
.gh-form input:focus {
  outline: none;
  background: #ffffff;
  border-color: var(--teal);
  box-shadow: 0 0 0 3.5px rgb(26 94 69 / 12%);
}
.token-box {
  display: grid;
  gap: 8px;
  padding: 16px;
  border-radius: 12px;
  border: 1px solid var(--line);
  background: var(--glass-inset);
}
.token-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.token-row {
  display: flex;
  gap: 10px;
}
.token-row input { flex: 1; min-width: 0; }
.hint {
  color: var(--muted);
  font-size: 12.5px;
  line-height: 1.65;
}
.hint code {
  padding: 1px 5px;
  border-radius: 5px;
  background: rgb(20 48 36 / 7%);
  font-size: 12px;
}
.gh-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}
@media (max-width: 720px) {
  .field-grid { grid-template-columns: 1fr; }
  .token-row { flex-direction: column; }
}
</style>

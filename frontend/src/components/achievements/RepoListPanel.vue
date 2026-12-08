<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import {
  ExternalLink,
  FolderGit2,
  GitFork,
  Lock,
  Pin,
  Plus,
  RefreshCw,
  Search,
  Settings,
  Star,
} from "lucide-vue-next";
import { useUserStore } from "@/stores/user";
import api from "@/utils/api";
import { languageColor, relativeTimeZh } from "@/utils/githubColors";

export interface RepoItem {
  id: string;
  full_name: string;
  owner_login: string;
  name: string;
  description: string;
  html_url: string;
  homepage: string;
  is_private: boolean;
  is_pinned: boolean;
  default_branch: string;
  primary_language: string;
  stars_count: number;
  forks_count: number;
  watchers_count: number;
  commits_count: number;
  topics_json: string[];
  languages_json: Record<string, number>;
  source: "github" | "manual";
  pushed_at: string | null;
  synced_at: string | null;
}

interface OrgMeta {
  login: string;
  title: string;
  avatar_url: string;
  description: string;
  html_url: string;
  last_synced_at: string | null;
  has_token: boolean;
}

const router = useRouter();
const user = useUserStore();

const loading = ref(true);
const syncing = ref(false);
const error = ref("");
const org = ref<OrgMeta>({
  login: "hubu-mdzhang",
  title: "湖大地理信息服务与AI研究小组",
  avatar_url: "",
  description: "",
  html_url: "https://github.com/hubu-mdzhang",
  last_synced_at: null,
  has_token: false,
});
const repos = ref<RepoItem[]>([]);
const languages = ref<string[]>([]);
const total = ref(0);
const privateCount = ref(0);

const query = ref("");
const selectedLanguage = ref("");
const visibility = ref<"" | "public" | "private">("");

// 管理员手动登记项目弹窗
const createOpen = ref(false);
const creating = ref(false);
const createError = ref("");
const manualForm = reactive({
  name: "",
  description: "",
  html_url: "",
  homepage: "",
  primary_language: "",
  default_branch: "main",
  is_private: false,
  is_pinned: false,
  topics_text: "",
  readme_content: "",
});

const filteredRepos = computed(() => {
  const q = query.value.trim().toLowerCase();
  return repos.value.filter((repo) => {
    if (selectedLanguage.value && repo.primary_language.toLowerCase() !== selectedLanguage.value.toLowerCase()) {
      return false;
    }
    if (visibility.value === "private" && !repo.is_private) return false;
    if (visibility.value === "public" && repo.is_private) return false;
    if (!q) return true;
    return (
      repo.name.toLowerCase().includes(q)
      || repo.description.toLowerCase().includes(q)
      || repo.primary_language.toLowerCase().includes(q)
      || repo.topics_json.some((t) => t.toLowerCase().includes(q))
    );
  });
});

async function load() {
  loading.value = true;
  error.value = "";
  try {
    const { data } = await api.get("/achievements/repos");
    org.value = data.organization;
    repos.value = data.repos;
    languages.value = data.languages;
    total.value = data.total;
    privateCount.value = data.private_count;
  } catch (e: any) {
    error.value = e.message || "团队仓库加载失败";
  } finally {
    loading.value = false;
  }
}

async function syncAll() {
  if (syncing.value) return;
  syncing.value = true;
  try {
    const { data } = await api.post<{ synced_count: number }>("/achievements/repos/sync");
    ElMessage.success(`已同步 ${data.synced_count} 个 GitHub 仓库`);
    await load();
  } catch (e: any) {
    ElMessage.error(e.message || "GitHub 同步失败，请检查系统配置中的令牌或代理设置");
  } finally {
    syncing.value = false;
  }
}

function openCreate() {
  Object.assign(manualForm, {
    name: "",
    description: "",
    html_url: "",
    homepage: "",
    primary_language: "",
    default_branch: "main",
    is_private: false,
    is_pinned: false,
    topics_text: "",
    readme_content: "",
  });
  createError.value = "";
  createOpen.value = true;
}

async function submitManual() {
  if (creating.value || !manualForm.name.trim()) return;
  creating.value = true;
  createError.value = "";
  try {
    const topics = manualForm.topics_text
      .split(/[,，\s]+/)
      .map((s) => s.trim())
      .filter(Boolean);
    const { data } = await api.post<RepoItem>("/achievements/repos/manual", {
      name: manualForm.name.trim(),
      owner_login: org.value.login,
      description: manualForm.description.trim(),
      html_url: manualForm.html_url.trim(),
      homepage: manualForm.homepage.trim(),
      primary_language: manualForm.primary_language.trim(),
      default_branch: manualForm.default_branch.trim() || "main",
      is_private: manualForm.is_private,
      is_pinned: manualForm.is_pinned,
      topics_json: topics,
      readme_content: manualForm.readme_content,
    });
    createOpen.value = false;
    ElMessage.success("项目已登记");
    await load();
    void router.push(`/achievements/repos/${data.id}`);
  } catch (e: any) {
    createError.value = e.message || "登记失败";
  } finally {
    creating.value = false;
  }
}

onMounted(load);
</script>

<template>
  <div class="repo-panel stack" v-loading="loading">
    <!-- 组织概览头（仿 GitHub Org Header） -->
    <section class="org-card glass-panel">
      <div class="org-identity">
        <img v-if="org.avatar_url" :src="org.avatar_url" :alt="org.title" class="org-avatar" />
        <span v-else class="org-avatar fallback" aria-hidden="true">
          <FolderGit2 :size="24" :stroke-width="1.75" />
        </span>
        <div class="org-copy">
          <div class="org-title-row">
            <h2>{{ org.title }}</h2>
            <a :href="org.html_url" target="_blank" rel="noopener" class="org-handle">
              @{{ org.login }} <ExternalLink :size="12" />
            </a>
          </div>
          <p v-if="org.description" class="org-desc">{{ org.description }}</p>
          <div class="org-meta num-font">
            <span><strong>{{ total }}</strong> 个仓库</span>
            <span v-if="privateCount"><strong>{{ privateCount }}</strong> 私有</span>
            <span v-if="org.last_synced_at">同步于 {{ relativeTimeZh(org.last_synced_at) }}</span>
          </div>
        </div>
      </div>

      <div v-if="user.isAdmin" class="org-actions">
        <el-button type="primary" :loading="syncing" @click="syncAll">
          <RefreshCw :size="14" :class="{ spin: syncing }" style="margin-right: 6px" />
          {{ syncing ? '同步中…' : '同步 GitHub' }}
        </el-button>
        <el-button @click="openCreate">
          <Plus :size="14" style="margin-right: 5px" /> 手动登记
        </el-button>
        <router-link :to="{ path: '/admin/settings', query: { section: 'github' } }" class="icon-button" title="配置 GitHub 组织与 Token" aria-label="配置 GitHub">
          <Settings :size="16" :stroke-width="1.8" />
        </router-link>
      </div>
    </section>

    <el-alert v-if="error" type="error" :closable="false">
      <template #title>{{ error }} <button class="link-button" @click="load">重试</button></template>
    </el-alert>

    <!-- 搜索与筛选条 -->
    <section class="panel repo-directory">
      <div class="repo-toolbar">
        <label class="search-box">
          <Search :size="15" />
          <input v-model="query" type="search" placeholder="搜索仓库名、简介或标签…" aria-label="搜索仓库" />
        </label>
        <div class="filter-controls">
          <el-select v-model="selectedLanguage" clearable placeholder="所有语言" class="filter-select">
            <el-option v-for="lang in languages" :key="lang" :label="lang" :value="lang" />
          </el-select>
          <div class="seg-tabs" role="group" aria-label="可见性筛选">
            <button type="button" :class="{ chosen: visibility === '' }" @click="visibility = ''">全部</button>
            <button type="button" :class="{ chosen: visibility === 'public' }" @click="visibility = 'public'">Public</button>
            <button type="button" :class="{ chosen: visibility === 'private' }" @click="visibility = 'private'">Private</button>
          </div>
        </div>
      </div>

      <!-- 仓库列表 -->
      <div v-if="filteredRepos.length" class="repo-list">
        <article v-for="repo in filteredRepos" :key="repo.id" class="repo-row">
          <div class="repo-main">
            <div class="repo-name-line">
              <router-link :to="`/achievements/repos/${repo.id}`" class="repo-link">
                {{ repo.name }}
              </router-link>
              <span class="vis-badge" :class="{ private: repo.is_private }">
                <Lock v-if="repo.is_private" :size="11" />
                {{ repo.is_private ? 'Private' : 'Public' }}
              </span>
              <span v-if="repo.is_pinned" class="pin-badge">
                <Pin :size="11" /> 推荐
              </span>
            </div>
            <p v-if="repo.description" class="repo-desc">{{ repo.description }}</p>
            <div v-if="repo.topics_json.length" class="topic-row">
              <span v-for="t in repo.topics_json.slice(0, 6)" :key="t" class="topic-pill">{{ t }}</span>
            </div>
            <div class="repo-stats num-font">
              <span v-if="repo.primary_language" class="lang-item">
                <i class="lang-dot" :style="{ background: languageColor(repo.primary_language) }"></i>
                {{ repo.primary_language }}
              </span>
              <span class="stat-item"><Star :size="13" /> {{ repo.stars_count }}</span>
              <span class="stat-item"><GitFork :size="13" /> {{ repo.forks_count }}</span>
              <span v-if="repo.pushed_at" class="stat-muted">更新于 {{ relativeTimeZh(repo.pushed_at) }}</span>
            </div>
          </div>

          <div class="repo-end">
            <router-link :to="`/achievements/repos/${repo.id}`" class="open-repo-btn">
              查看 →
            </router-link>
          </div>
        </article>
      </div>

      <div v-else-if="!loading" class="empty-state">
        <p v-if="repos.length">没有匹配的仓库。</p>
        <p v-else>
          暂无仓库。<template v-if="user.isAdmin">
            <router-link :to="{ path: '/admin/settings', query: { section: 'github' } }">配置 GitHub</router-link>
            后点击「同步 GitHub」或「手动登记」。
          </template>
        </p>
      </div>
    </section>

    <!-- 手动登记项目弹窗 -->
    <el-dialog v-model="createOpen" title="手动登记团队项目" width="min(560px, 94vw)" :close-on-click-modal="false">
      <form id="manual-repo-form" class="dialog-form" @submit.prevent="submitManual">
        <div class="two-col">
          <label>仓库名称 *<input v-model.trim="manualForm.name" required placeholder="例如 oge-track1" /></label>
          <label>主要语言<input v-model.trim="manualForm.primary_language" placeholder="例如 Java / Vue / Python" /></label>
        </div>
        <label>项目简介<input v-model.trim="manualForm.description" placeholder="一句话介绍该项目解决的问题" /></label>
        <div class="two-col">
          <label>GitHub 地址<input v-model.trim="manualForm.html_url" type="url" :placeholder="`https://github.com/${org.login}/...`" /></label>
          <label>在线演示地址（选填）<input v-model.trim="manualForm.homepage" type="url" placeholder="https://..." /></label>
        </div>
        <label>主题标签（逗号或空格分隔）<input v-model="manualForm.topics_text" placeholder="OGE, GIS, Vue3, 遥感" /></label>
        <div class="check-row">
          <label class="inline-check"><input v-model="manualForm.is_private" type="checkbox" /> 标记为 Private 私有仓库</label>
          <label class="inline-check"><input v-model="manualForm.is_pinned" type="checkbox" /> 置顶展示</label>
        </div>
        <label>README 说明（支持 Markdown）
          <textarea v-model="manualForm.readme_content" rows="5" placeholder="# 项目名称&#10;&#10;介绍架构、运行方式与核心成果…"></textarea>
        </label>
        <el-alert v-if="createError" type="error" :closable="false" :title="createError" />
      </form>
      <template #footer>
        <el-button :disabled="creating" @click="createOpen = false">取消</el-button>
        <el-button type="primary" native-type="submit" form="manual-repo-form" :loading="creating">保存项目</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.org-card {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 16px 24px;
  padding: 20px 24px;
  border: 1px solid var(--glass-edge);
  border-radius: var(--radius-lg);
}
.org-identity {
  display: flex;
  align-items: center;
  gap: 16px;
  min-width: 0;
  flex: 1;
}
.org-avatar {
  width: 56px;
  height: 56px;
  border-radius: 14px;
  object-fit: cover;
  flex: none;
  border: 1px solid var(--line);
}
.org-avatar.fallback {
  display: grid;
  place-items: center;
  background: linear-gradient(145deg, #247858, #154e38);
  color: #ffffff;
}
.org-copy { min-width: 0; }
.org-title-row {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 8px 12px;
}
.org-title-row h2 {
  font-family: var(--font-serif);
  font-size: 19px;
  font-weight: 600;
  color: var(--ink);
}
.org-handle {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-family: var(--font-num);
  font-size: 13px;
  color: var(--teal);
  text-decoration: none;
}
.org-handle:hover { text-decoration: underline; }
.org-desc {
  margin-top: 4px;
  color: var(--muted);
  font-size: 13.5px;
}
.org-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 14px;
  margin-top: 8px;
  font-size: 12.5px;
  color: var(--muted);
}
.org-meta strong { color: var(--ink); }
.org-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.spin { animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }

.repo-directory { padding: 18px clamp(16px, 2.2vw, 26px); }
.repo-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--line);
}
.search-box {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: 1;
  min-width: 220px;
  max-width: 360px;
  padding: 7px 12px;
  border: 1px solid var(--line-strong);
  border-radius: 10px;
  background: var(--glass-field);
  color: var(--muted);
}
.search-box:focus-within {
  border-color: var(--teal);
  box-shadow: 0 0 0 3px rgb(26 94 69 / 12%);
}
.search-box input {
  flex: 1;
  min-width: 0;
  border: 0;
  outline: 0;
  background: transparent;
  color: var(--ink);
  font-size: 13.5px;
}
.filter-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
.filter-select { width: 136px; }
.seg-tabs {
  display: inline-flex;
  gap: 3px;
  padding: 3px;
  border-radius: 10px;
  background: var(--glass-inset);
  border: 1px solid var(--line);
}
.seg-tabs button {
  border: 0;
  background: transparent;
  padding: 5px 11px;
  border-radius: 7px;
  font-size: 12.5px;
  color: var(--muted);
  font-weight: 500;
}
.seg-tabs button.chosen {
  background: #ffffff;
  color: var(--teal);
  font-weight: 600;
  box-shadow: 0 1px 4px rgb(16 44 32 / 10%);
}

.repo-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 18px 8px;
  border-bottom: 1px solid var(--line);
  transition: background-color var(--dur-hover) var(--ease-out);
}
.repo-row:last-child { border-bottom: 0; }
.repo-row:hover { background: rgb(255 255 255 / 56%); border-radius: 10px; }
.repo-main { flex: 1; min-width: 0; }
.repo-name-line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.repo-link {
  font-family: var(--font-num);
  font-size: 16.5px;
  font-weight: 650;
  color: var(--teal);
  text-decoration: none;
}
.repo-link:hover { text-decoration: underline; }
.vis-badge, .pin-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: var(--radius-pill);
  font-size: 11.5px;
  font-weight: 500;
  border: 1px solid var(--line-strong);
  color: var(--muted);
  background: rgb(255 255 255 / 72%);
}
.vis-badge.private {
  border-color: rgb(148 98 22 / 28%);
  background: var(--amber-bg);
  color: var(--amber);
}
.pin-badge {
  border-color: rgb(26 94 69 / 24%);
  background: var(--soft);
  color: var(--teal);
}
.repo-desc {
  margin-top: 6px;
  font-size: 13.5px;
  color: var(--ink-soft);
  line-height: 1.55;
}
.topic-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 9px;
}
.topic-pill {
  padding: 2px 9px;
  border-radius: var(--radius-pill);
  background: var(--teal-tint);
  color: var(--teal);
  font-size: 11.5px;
  font-weight: 500;
}
.repo-stats {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 14px;
  margin-top: 10px;
  font-size: 12.5px;
  color: var(--muted);
}
.lang-item, .stat-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.lang-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  display: inline-block;
}
.open-repo-btn {
  display: inline-flex;
  align-items: center;
  padding: 7px 13px;
  border-radius: 9px;
  border: 1px solid var(--line-strong);
  background: rgb(255 255 255 / 80%);
  color: var(--ink-soft);
  font-size: 13px;
  font-weight: 500;
  text-decoration: none;
  white-space: nowrap;
  transition: border-color var(--dur-hover) var(--ease-out), color var(--dur-hover) var(--ease-out), background-color var(--dur-hover) var(--ease-out);
}
.open-repo-btn:hover {
  border-color: var(--teal);
  color: var(--teal);
  background: #ffffff;
}
.empty-state {
  padding: 40px 16px;
  text-align: center;
  color: var(--muted);
  font-size: 14px;
  line-height: 1.8;
}
.empty-hint { margin-top: 6px; font-size: 13px; }

.dialog-form { display: grid; gap: 13px; }
.two-col { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.dialog-form label { display: grid; gap: 5px; font-size: 13px; font-weight: 600; color: var(--ink-soft); }
.dialog-form input[type="text"],
.dialog-form input[type="url"],
.dialog-form input:not([type]),
.dialog-form textarea {
  width: 100%;
  padding: 8px 11px;
  border: 1px solid var(--line-strong);
  border-radius: 9px;
  background: var(--glass-field);
  color: var(--ink);
  font-weight: 400;
}
.check-row { display: flex; flex-wrap: wrap; gap: 18px; }
.inline-check { display: inline-flex !important; align-items: center; gap: 7px; font-weight: 500 !important; cursor: pointer; }
@media (max-width: 680px) {
  .repo-row { flex-direction: column; align-items: flex-start; }
  .two-col { grid-template-columns: 1fr; }
}
</style>

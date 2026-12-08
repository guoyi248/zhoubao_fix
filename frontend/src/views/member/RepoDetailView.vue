<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import {
  ArrowLeft,
  BookOpen,
  Check,
  ChevronRight,
  Code2,
  Copy,
  ExternalLink,
  Eye,
  FileCode2,
  FileText,
  Folder,
  GitBranch,
  GitCommitHorizontal,
  GitFork,
  Link2,
  Lock,
  RefreshCw,
  Star,
  Tag,
  Trash2,
} from "lucide-vue-next";
import KnowledgeMarkdown from "@/components/KnowledgeMarkdown.vue";
import { useUserStore } from "@/stores/user";
import api from "@/utils/api";
import { formatBytes } from "@/utils/reportUpload";
import { computeLanguageSlices, relativeTimeZh } from "@/utils/githubColors";

interface TreeEntry {
  name: string;
  path: string;
  type: "dir" | "file";
  size: number;
  sha: string;
  html_url?: string;
}

interface RepoDetail {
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
  open_issues_count: number;
  commits_count: number;
  topics_json: string[];
  languages_json: Record<string, number>;
  branches_json: string[];
  tags_json: string[];
  releases_json: Array<{ tag_name: string; name: string; published_at?: string; html_url?: string }>;
  contributors_json: Array<{ login: string; avatar_url?: string; html_url?: string; contributions: number }>;
  latest_commit_json: {
    sha?: string;
    message?: string;
    author?: string;
    avatar_url?: string;
    date?: string;
    html_url?: string;
  };
  root_tree_json: TreeEntry[];
  readme_filename: string;
  readme_content: string;
  source: "github" | "manual";
  pushed_at: string | null;
  synced_at: string | null;
}

interface BlobPreview {
  ref: string;
  path: string;
  name: string;
  size: number;
  is_binary: boolean;
  too_large?: boolean;
  content: string;
  html_url?: string;
  download_url?: string;
}

const route = useRoute();
const router = useRouter();
const user = useUserStore();

const repo = ref<RepoDetail>();
const loading = ref(true);
const syncing = ref(false);
const error = ref("");

const currentRef = ref("main");
const currentPath = ref("");
const treeEntries = ref<TreeEntry[]>([]);
const treeLoading = ref(false);
const treeError = ref("");

const activeBlob = ref<BlobPreview | null>(null);
const blobLoading = ref(false);
const blobError = ref("");

const codeMenuOpen = ref(false);
const copiedKey = ref("");
let copyTimer: ReturnType<typeof setTimeout> | undefined;
let repoReqId = 0;
let treeReqId = 0;
let blobReqId = 0;

const branches = computed(() => {
  const list = repo.value?.branches_json?.length ? repo.value.branches_json : [repo.value?.default_branch || "main"];
  return Array.from(new Set(list));
});
const languageSlices = computed(() => computeLanguageSlices(repo.value?.languages_json));
const pathSegments = computed(() => (currentPath.value ? currentPath.value.split("/").filter(Boolean) : []));
const isMarkdownBlob = computed(() => /\.(md|markdown)$/i.test(activeBlob.value?.name || ""));
const blobLines = computed(() => (activeBlob.value?.content ? activeBlob.value.content.split(/\r?\n/) : []));
const cloneHttps = computed(() =>
  repo.value?.html_url ? repo.value.html_url.replace(/\/+$/, "") + ".git" : "",
);
const cloneSsh = computed(() =>
  repo.value?.full_name ? `git@github.com:${repo.value.full_name}.git` : "",
);

async function copyText(text: string, key: string) {
  if (!text) return;
  try {
    await navigator.clipboard.writeText(text);
    copiedKey.value = key;
    ElMessage.success("已复制到剪贴板");
    if (copyTimer) clearTimeout(copyTimer);
    copyTimer = setTimeout(() => {
      if (copiedKey.value === key) copiedKey.value = "";
    }, 1800);
  } catch {
    ElMessage.error("复制失败，请手动选中复制");
  }
}

async function loadRepo() {
  const reqId = ++repoReqId;
  treeReqId++;
  blobReqId++;
  loading.value = true;
  error.value = "";
  activeBlob.value = null;
  currentPath.value = "";
  try {
    const { data } = await api.get<RepoDetail>(`/achievements/repos/${route.params.id}`);
    if (reqId !== repoReqId) return;
    repo.value = data;
    currentRef.value = data.default_branch || "main";
    treeEntries.value = data.root_tree_json || [];
  } catch (e: any) {
    if (reqId === repoReqId) error.value = e.message || "仓库信息读取失败";
  } finally {
    if (reqId === repoReqId) loading.value = false;
  }
}

async function openDir(path: string, refName = currentRef.value) {
  if (!repo.value) return;
  const reqId = ++treeReqId;
  blobReqId++;
  activeBlob.value = null;
  blobError.value = "";
  currentPath.value = path;
  currentRef.value = refName;
  treeError.value = "";

  // 根目录默认分支优先直接展示本地缓存（如果已有）
  if (!path && refName === repo.value.default_branch && repo.value.root_tree_json.length) {
    treeEntries.value = repo.value.root_tree_json;
    treeLoading.value = false;
    return;
  }

  treeLoading.value = true;
  try {
    const { data } = await api.get<{ entries: TreeEntry[] }>(`/achievements/repos/${repo.value.id}/tree`, {
      params: { ref: refName, path },
    });
    if (reqId !== treeReqId) return;
    treeEntries.value = data.entries || [];
  } catch (e: any) {
    if (reqId === treeReqId) treeError.value = e.message || "目录读取失败";
  } finally {
    if (reqId === treeReqId) treeLoading.value = false;
  }
}

async function openEntry(entry: TreeEntry) {
  if (entry.type === "dir") {
    await openDir(entry.path);
    return;
  }
  if (!repo.value) return;
  const reqId = ++blobReqId;
  blobLoading.value = true;
  blobError.value = "";
  activeBlob.value = null;
  try {
    const { data } = await api.get<BlobPreview>(`/achievements/repos/${repo.value.id}/blob`, {
      params: { ref: currentRef.value, path: entry.path },
    });
    if (reqId !== blobReqId) return;
    activeBlob.value = data;
  } catch (e: any) {
    if (reqId === blobReqId) blobError.value = e.message || "文件内容读取失败";
  } finally {
    if (reqId === blobReqId) blobLoading.value = false;
  }
}

function goParent() {
  if (activeBlob.value) {
    activeBlob.value = null;
    blobError.value = "";
    return;
  }
  const parts = pathSegments.value.slice(0, -1);
  void openDir(parts.join("/"));
}

async function syncRepo() {
  if (!repo.value || syncing.value) return;
  syncing.value = true;
  try {
    const { data } = await api.post<RepoDetail>(`/achievements/repos/${repo.value.id}/sync`);
    repo.value = data;
    currentRef.value = data.default_branch || currentRef.value;
    if (!currentPath.value) treeEntries.value = data.root_tree_json || [];
    ElMessage.success("仓库数据已更新");
  } catch (e: any) {
    ElMessage.error(e.message || "刷新同步失败");
  } finally {
    syncing.value = false;
  }
}

async function deleteRepo() {
  if (!repo.value) return;
  try {
    await ElMessageBox.confirm(`确认从团队成果库移除「${repo.value.full_name}」？（仅删除本地缓存记录，不影响 GitHub 原仓库）`, "移除仓库", { type: "warning" });
  } catch {
    return;
  }
  try {
    await api.delete(`/achievements/repos/${repo.value.id}`);
    ElMessage.success("已移除");
    await router.replace("/achievements");
  } catch (e: any) {
    ElMessage.error(e.message || "删除失败");
  }
}

watch(() => route.params.id, loadRepo);
onMounted(loadRepo);
onBeforeUnmount(() => {
  if (copyTimer) clearTimeout(copyTimer);
  repoReqId++;
  treeReqId++;
  blobReqId++;
});
</script>

<template>
  <div class="repo-detail stack" v-loading="loading">
    <!-- 顶部仿 GitHub 仓库头 -->
    <header v-if="repo" class="repo-header glass-heading">
      <div class="repo-header-left">
        <router-link to="/achievements" class="back-link">
          <ArrowLeft :size="15" /> 团队成果
        </router-link>
        <div class="repo-crumb">
          <span class="owner">{{ repo.owner_login }}</span>
          <span class="sep">/</span>
          <h1 class="repo-name">{{ repo.name }}</h1>
          <span class="vis-badge" :class="{ private: repo.is_private }">
            <Lock v-if="repo.is_private" :size="11" />
            {{ repo.is_private ? 'Private' : 'Public' }}
          </span>
        </div>
      </div>

      <div class="repo-header-right">
        <div class="gh-counters num-font">
          <span class="counter-pill"><Eye :size="13" /> Watch <b>{{ repo.watchers_count }}</b></span>
          <span class="counter-pill"><GitFork :size="13" /> Fork <b>{{ repo.forks_count }}</b></span>
          <span class="counter-pill"><Star :size="13" /> Star <b>{{ repo.stars_count }}</b></span>
        </div>
        <a v-if="repo.html_url" :href="repo.html_url" target="_blank" rel="noopener" class="gh-ext-btn">
          GitHub <ExternalLink :size="13" />
        </a>
        <el-button v-if="user.isAdmin && repo.source === 'github'" size="small" :loading="syncing" @click="syncRepo">
          <RefreshCw :size="13" style="margin-right: 4px" /> 同步
        </el-button>
        <button v-if="user.isAdmin" type="button" class="icon-button" title="移除本地记录" aria-label="移除本地记录" @click="deleteRepo">
          <Trash2 :size="15" />
        </button>
      </div>
    </header>

    <el-alert v-if="error" type="error" :closable="false">
      <template #title>{{ error }} <button class="link-button" @click="loadRepo">重试</button></template>
    </el-alert>

    <!-- 双栏主体：左代码树 + README（仿 GitHub），右 About / Releases / Contributors / Languages -->
    <div v-if="repo" class="repo-grid">
      <div class="repo-main-col stack">
        <!-- 分支切换与 Code 克隆条 -->
        <div class="code-toolbar">
          <div class="branch-bar">
            <div class="branch-select-wrap">
              <GitBranch :size="14" class="branch-ico" />
              <el-select
                :model-value="currentRef"
                class="branch-select"
                aria-label="切换分支"
                @change="(val: string) => openDir('', val)"
              >
                <el-option v-for="b in branches" :key="b" :label="b" :value="b" />
              </el-select>
            </div>
            <span class="meta-count num-font"><GitBranch :size="13" /> <b>{{ branches.length }}</b> Branches</span>
            <span class="meta-count num-font"><Tag :size="13" /> <b>{{ repo.tags_json.length }}</b> Tags</span>
          </div>

          <div class="code-menu-wrap">
            <el-button type="primary" @click="codeMenuOpen = !codeMenuOpen">
              <Code2 :size="15" style="margin-right: 6px" /> Code
            </el-button>
            <div v-if="codeMenuOpen" class="code-popover glass-panel">
              <header><strong>克隆仓库</strong><button type="button" class="mini-close" @click="codeMenuOpen = false">×</button></header>
              <label v-if="cloneHttps">HTTPS
                <div class="copy-row">
                  <input :value="cloneHttps" readonly @focus="($event.target as HTMLInputElement).select()" />
                  <button type="button" class="icon-button" @click="copyText(cloneHttps, 'https')">
                    <Check v-if="copiedKey === 'https'" :size="14" /><Copy v-else :size="14" />
                  </button>
                </div>
              </label>
              <label v-if="cloneSsh">SSH
                <div class="copy-row">
                  <input :value="cloneSsh" readonly @focus="($event.target as HTMLInputElement).select()" />
                  <button type="button" class="icon-button" @click="copyText(cloneSsh, 'ssh')">
                    <Check v-if="copiedKey === 'ssh'" :size="14" /><Copy v-else :size="14" />
                  </button>
                </div>
              </label>
              <a v-if="repo.html_url" :href="repo.html_url" target="_blank" rel="noopener" class="popover-link">
                <ExternalLink :size="13" /> 在 GitHub 打开仓库
              </a>
            </div>
          </div>
        </div>

        <!-- 路径面包屑（进入子目录或打开文件时展示） -->
        <nav v-if="currentPath || activeBlob" class="path-crumbs" aria-label="代码路径">
          <button type="button" class="crumb-btn root" @click="openDir('')">{{ repo.name }}</button>
          <template v-for="(seg, idx) in pathSegments" :key="idx">
            <ChevronRight :size="13" class="crumb-sep" />
            <button type="button" class="crumb-btn" @click="openDir(pathSegments.slice(0, idx + 1).join('/'))">
              {{ seg }}
            </button>
          </template>
          <template v-if="activeBlob">
            <ChevronRight :size="13" class="crumb-sep" />
            <span class="crumb-current">{{ activeBlob.name }}</span>
          </template>
        </nav>

        <!-- 文件预览模式 -->
        <section v-if="activeBlob || blobLoading || blobError" class="gh-box glass-panel" v-loading="blobLoading">
          <header class="commit-bar">
            <div class="blob-head-left">
              <button type="button" class="link-button" @click="goParent">← 返回目录</button>
              <strong class="num-font">{{ activeBlob?.path }}</strong>
              <small v-if="activeBlob" class="num-font">{{ formatBytes(activeBlob.size) }}</small>
            </div>
            <div v-if="activeBlob" class="blob-head-right">
              <button
                v-if="!activeBlob.is_binary && activeBlob.content"
                type="button"
                class="mini-action"
                @click="copyText(activeBlob.content, 'blob')"
              >
                <Check v-if="copiedKey === 'blob'" :size="13" /><Copy v-else :size="13" /> 复制代码
              </button>
              <a v-if="activeBlob.html_url" :href="activeBlob.html_url" target="_blank" rel="noopener" class="mini-action">
                GitHub <ExternalLink :size="12" />
              </a>
            </div>
          </header>
          <p v-if="blobError" class="empty-copy">{{ blobError }}</p>
          <div v-else-if="activeBlob">
            <div v-if="activeBlob.is_binary" class="empty-copy">
              {{ activeBlob.too_large ? '文件超过 1 MB，暂不支持在线文本预览。' : '该文件为二进制资源，暂不支持文本预览。' }}
              <a v-if="activeBlob.html_url" :href="activeBlob.html_url" target="_blank" rel="noopener" class="link-button">前往 GitHub 查看</a>
            </div>
            <div v-else-if="isMarkdownBlob" class="readme-body">
              <KnowledgeMarkdown :source="activeBlob.content" :title="activeBlob.name" />
            </div>
            <div v-else class="code-viewer">
              <table>
                <tbody>
                  <tr v-for="(line, i) in blobLines" :key="i">
                    <td class="ln num-font">{{ i + 1 }}</td>
                    <td class="lc"><pre>{{ line || ' ' }}</pre></td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <!-- 文件目录树卡片（仿 GitHub 文件列表 + 最新提交条） -->
        <section v-else class="gh-box glass-panel" v-loading="treeLoading">
          <header class="commit-bar">
            <div class="commit-left">
              <img
                v-if="repo.latest_commit_json?.avatar_url"
                :src="repo.latest_commit_json.avatar_url"
                alt=""
                class="commit-avatar"
              />
              <span v-else class="commit-avatar fallback">
                {{ (repo.latest_commit_json?.author || repo.owner_login || 'G').charAt(0) }}
              </span>
              <strong class="commit-author">{{ repo.latest_commit_json?.author || repo.owner_login }}</strong>
              <span v-if="repo.latest_commit_json?.message" class="commit-msg">{{ repo.latest_commit_json.message }}</span>
            </div>
            <div class="commit-right num-font">
              <a
                v-if="repo.latest_commit_json?.sha && repo.latest_commit_json?.html_url"
                :href="repo.latest_commit_json.html_url"
                target="_blank"
                rel="noopener"
                class="sha-link"
              >{{ repo.latest_commit_json.sha }}</a>
              <span v-else-if="repo.latest_commit_json?.sha" class="sha-link">{{ repo.latest_commit_json.sha }}</span>
              <span v-if="repo.latest_commit_json?.date" class="commit-time">{{ relativeTimeZh(repo.latest_commit_json.date) }}</span>
              <span v-if="repo.commits_count" class="commit-count">
                <GitCommitHorizontal :size="14" /> <b>{{ repo.commits_count }}</b> Commits
              </span>
            </div>
          </header>

          <p v-if="treeError" class="empty-copy">{{ treeError }}</p>
          <div v-else class="file-tree">
            <button v-if="currentPath" type="button" class="tree-row parent-row" @click="goParent">
              <span class="entry-name"><Folder :size="16" class="folder-icon" /> <strong>..</strong></span>
              <span class="entry-msg">返回上一级目录</span>
              <span class="entry-meta"></span>
            </button>

            <button v-for="entry in treeEntries" :key="entry.path" type="button" class="tree-row" @click="openEntry(entry)">
              <span class="entry-name">
                <Folder v-if="entry.type === 'dir'" :size="16" class="folder-icon" />
                <FileCode2 v-else-if="/\.(ts|tsx|js|jsx|vue|py|java|css|scss|html|json|yaml|yml|sh|ps1)$/i.test(entry.name)" :size="16" class="file-icon" />
                <FileText v-else :size="16" class="file-icon" />
                <span>{{ entry.name }}</span>
              </span>
              <span class="entry-msg">{{ repo.latest_commit_json?.message || '' }}</span>
              <span class="entry-meta num-font">
                {{ entry.type === 'file' && entry.size ? formatBytes(entry.size) : relativeTimeZh(repo.latest_commit_json?.date || repo.pushed_at) }}
              </span>
            </button>

            <p v-if="!treeEntries.length && !treeLoading" class="empty-copy">
              {{ repo.source === 'manual' ? '暂无文件目录' : '当前目录为空' }}
            </p>
          </div>
        </section>

        <!-- 底部 README 渲染卡片（仿 GitHub README 区域） -->
        <section v-if="repo.readme_content && !activeBlob" class="gh-box readme-box glass-panel">
          <header class="readme-head">
            <span class="readme-tab"><BookOpen :size="15" /> {{ repo.readme_filename || 'README.md' }}</span>
          </header>
          <div class="readme-body">
            <KnowledgeMarkdown :source="repo.readme_content" :title="repo.name" />
          </div>
        </section>
      </div>

      <!-- 右侧信息栏：About / Releases / Contributors / Languages -->
      <aside class="repo-side-col stack">
        <section class="side-card glass-panel">
          <h3>About</h3>
          <p class="about-desc">{{ repo.description || '暂无简介' }}</p>
          <a v-if="repo.homepage" :href="repo.homepage" target="_blank" rel="noopener" class="homepage-link">
            <Link2 :size="14" /> {{ repo.homepage.replace(/^https?:\/\//, '') }}
          </a>
          <div v-if="repo.topics_json.length" class="topic-row">
            <span v-for="t in repo.topics_json" :key="t" class="topic-pill">{{ t }}</span>
          </div>
          <ul class="about-list num-font">
            <li v-if="repo.readme_content"><BookOpen :size="14" /> Readme</li>
            <li><Star :size="14" /> {{ repo.stars_count }} stars</li>
            <li><Eye :size="14" /> {{ repo.watchers_count }} watching</li>
            <li><GitFork :size="14" /> {{ repo.forks_count }} forks</li>
          </ul>
        </section>

        <section class="side-card glass-panel">
          <h3>Releases <small v-if="repo.releases_json.length" class="num-font">{{ repo.releases_json.length }}</small></h3>
          <ul v-if="repo.releases_json.length" class="release-list">
            <li v-for="rel in repo.releases_json" :key="rel.tag_name">
              <a :href="rel.html_url || repo.html_url" target="_blank" rel="noopener">
                <Tag :size="13" /> <strong>{{ rel.name || rel.tag_name }}</strong>
              </a>
              <small v-if="rel.published_at" class="num-font">{{ relativeTimeZh(rel.published_at) }}</small>
            </li>
          </ul>
          <p v-else class="side-empty">暂无发布</p>
        </section>

        <section v-if="repo.contributors_json.length" class="side-card glass-panel">
          <h3>Contributors <small class="num-font">{{ repo.contributors_json.length }}</small></h3>
          <ul class="contrib-list">
            <li v-for="c in repo.contributors_json" :key="c.login">
              <a :href="c.html_url || '#'" target="_blank" rel="noopener">
                <img v-if="c.avatar_url" :src="c.avatar_url" :alt="c.login" class="contrib-avatar" />
                <span v-else class="contrib-avatar fallback">{{ c.login.charAt(0).toUpperCase() }}</span>
                <span>{{ c.login }}</span>
                <small class="num-font">{{ c.contributions }}</small>
              </a>
            </li>
          </ul>
        </section>

        <section v-if="languageSlices.length" class="side-card glass-panel">
          <h3>Languages</h3>
          <div class="lang-bar" role="img" aria-label="代码语言占比">
            <span
              v-for="s in languageSlices"
              :key="s.name"
              :style="{ width: s.percent + '%', background: s.color }"
              :title="`${s.name} ${s.percent}%`"
            ></span>
          </div>
          <ul class="lang-legend num-font">
            <li v-for="s in languageSlices" :key="s.name">
              <i class="lang-dot" :style="{ background: s.color }"></i>
              <strong>{{ s.name }}</strong>
              <span>{{ s.percent }}%</span>
            </li>
          </ul>
        </section>
      </aside>
    </div>
  </div>
</template>

<style scoped>
.repo-detail { min-width: 0; }

.repo-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 14px 20px;
}
.repo-header-left { display: grid; gap: 6px; min-width: 0; }
.back-link {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12.5px;
  color: var(--muted);
  text-decoration: none;
}
.back-link:hover { color: var(--teal); }
.repo-crumb {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 7px;
  font-family: var(--font-num);
}
.owner { font-size: 18px; color: var(--muted); font-weight: 500; }
.sep { font-size: 18px; color: var(--line-strong); }
.repo-name {
  font-family: var(--font-num);
  font-size: clamp(20px, 2vw, 26px);
  font-weight: 700;
  color: var(--ink);
  letter-spacing: -0.02em;
}
.vis-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 9px;
  border-radius: var(--radius-pill);
  font-size: 11.5px;
  font-weight: 600;
  border: 1px solid var(--line-strong);
  color: var(--muted);
  background: rgb(255 255 255 / 72%);
}
.vis-badge.private {
  border-color: rgb(148 98 22 / 28%);
  background: var(--amber-bg);
  color: var(--amber);
}
.repo-header-right {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.gh-counters {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.counter-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 10px;
  border-radius: 8px;
  border: 1px solid var(--line-strong);
  background: rgb(255 255 255 / 78%);
  color: var(--ink-soft);
  font-size: 12.5px;
}
.counter-pill b {
  padding: 0 5px;
  border-radius: var(--radius-pill);
  background: var(--glass-inset);
  font-size: 11.5px;
}
.gh-ext-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 6px 12px;
  border-radius: 8px;
  border: 1px solid var(--line-strong);
  background: rgb(255 255 255 / 86%);
  color: var(--ink);
  font-size: 12.5px;
  font-weight: 500;
  text-decoration: none;
}
.gh-ext-btn:hover { border-color: var(--teal); color: var(--teal); }

/* 双栏布局（仿 GitHub 72% / 28%） */
.repo-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 292px;
  gap: var(--space-5);
  align-items: start;
}
.repo-main-col, .repo-side-col { min-width: 0; }

/* 分支与 Code 工具条 */
.code-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.branch-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}
.branch-select-wrap {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.branch-ico { color: var(--muted); }
.branch-select { width: 148px; }
.meta-count {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 13px;
  color: var(--muted);
}
.meta-count b { color: var(--ink); }

.code-menu-wrap { position: relative; }
.code-popover {
  position: absolute;
  right: 0;
  top: calc(100% + 8px);
  z-index: 20;
  width: min(340px, 88vw);
  padding: 14px 16px;
  border: 1px solid var(--glass-edge);
  border-radius: 12px;
  display: grid;
  gap: 10px;
}
.code-popover header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 13.5px;
}
.mini-close {
  border: 0;
  background: transparent;
  font-size: 18px;
  color: var(--muted);
  line-height: 1;
}
.code-popover label {
  display: grid;
  gap: 4px;
  font-size: 11.5px;
  font-weight: 600;
  color: var(--muted);
}
.copy-row {
  display: flex;
  gap: 4px;
  align-items: center;
}
.copy-row input {
  flex: 1;
  min-width: 0;
  padding: 6px 8px;
  border: 1px solid var(--line-strong);
  border-radius: 7px;
  background: #ffffff;
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 12px;
  color: var(--ink);
}
.popover-link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
  padding-top: 6px;
  border-top: 1px solid var(--line);
}

/* 路径面包屑 */
.path-crumbs {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  font-size: 13.5px;
}
.crumb-btn {
  border: 0;
  background: transparent;
  padding: 2px 5px;
  border-radius: 6px;
  color: var(--teal);
  font-weight: 500;
}
.crumb-btn.root { font-weight: 700; }
.crumb-btn:hover { background: var(--teal-tint); }
.crumb-sep { color: var(--muted-subtle); }
.crumb-current { font-weight: 600; color: var(--ink); padding: 2px 4px; }

/* 仿 GitHub 卡片容器 */
.gh-box {
  border: 1px solid var(--glass-edge);
  border-radius: var(--radius-lg);
  overflow: hidden;
}
.commit-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 14px;
  padding: 11px 16px;
  background: var(--glass-inset);
  border-bottom: 1px solid var(--line);
  font-size: 13px;
}
.commit-left, .commit-right, .blob-head-left, .blob-head-right {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
}
.commit-left { flex: 1; }
.commit-avatar {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  object-fit: cover;
  flex: none;
}
.commit-avatar.fallback {
  display: grid;
  place-items: center;
  background: var(--soft);
  color: var(--teal);
  font-size: 11px;
  font-weight: 700;
}
.commit-author { font-weight: 600; color: var(--ink); white-space: nowrap; }
.commit-msg {
  color: var(--muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.sha-link {
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 12px;
  color: var(--muted);
  text-decoration: none;
}
.sha-link:hover { color: var(--teal); text-decoration: underline; }
.commit-time { color: var(--muted); font-size: 12px; }
.commit-count {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--ink-soft);
  font-size: 12.5px;
}

/* 目录树行 */
.file-tree { display: grid; }
.tree-row {
  display: grid;
  grid-template-columns: minmax(170px, 1.35fr) minmax(0, 1.5fr) auto;
  align-items: center;
  gap: 12px;
  width: 100%;
  padding: 10px 16px;
  border: 0;
  border-top: 1px solid var(--line);
  background: transparent;
  color: var(--ink);
  text-align: left;
  font-size: 13.5px;
  transition: background-color 140ms var(--ease-out);
}
.tree-row:first-child { border-top: 0; }
.tree-row:hover { background: rgb(255 255 255 / 72%); }
.tree-row:hover .entry-name span { color: var(--teal); text-decoration: underline; }
.entry-name {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.entry-name span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.folder-icon { color: #54aeff; fill: rgb(84 174 255 / 26%); flex: none; }
.file-icon { color: var(--muted); flex: none; }
.entry-msg {
  color: var(--muted);
  font-size: 12.5px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.entry-meta {
  color: var(--muted);
  font-size: 12px;
  white-space: nowrap;
}

/* 代码预览 */
.mini-action {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 9px;
  border: 1px solid var(--line-strong);
  border-radius: 7px;
  background: #ffffff;
  color: var(--ink-soft);
  font-size: 12px;
  text-decoration: none;
}
.mini-action:hover { border-color: var(--teal); color: var(--teal); }
.code-viewer {
  overflow: auto;
  max-height: 70vh;
  background: rgb(255 255 255 / 86%);
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12.5px;
  line-height: 1.55;
}
.code-viewer table { width: 100%; border-collapse: collapse; }
.code-viewer td.ln {
  width: 48px;
  padding: 0 12px;
  text-align: right;
  color: var(--muted-subtle);
  user-select: none;
  border-right: 1px solid var(--line);
  background: rgb(244 248 245 / 70%);
}
.code-viewer td.lc { padding: 0 14px; }
.code-viewer pre { margin: 0; white-space: pre; color: var(--ink); }

/* README 面板 */
.readme-head {
  display: flex;
  align-items: center;
  padding: 0 16px;
  background: var(--glass-inset);
  border-bottom: 1px solid var(--line);
}
.readme-tab {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 11px 4px;
  border-bottom: 2px solid var(--teal);
  font-size: 13.5px;
  font-weight: 600;
  color: var(--ink);
}
.readme-body { padding: clamp(18px, 2.4vw, 32px); }

/* 右侧边栏 */
.side-card {
  padding: 18px 20px;
  border: 1px solid var(--glass-edge);
  border-radius: var(--radius-lg);
  display: grid;
  gap: 10px;
}
.side-card h3 {
  display: flex;
  align-items: center;
  gap: 6px;
  font-family: var(--font-serif);
  font-size: 15.5px;
  font-weight: 600;
  color: var(--ink);
}
.side-card h3 small {
  padding: 1px 7px;
  border-radius: var(--radius-pill);
  background: var(--glass-inset);
  color: var(--muted);
  font-size: 11.5px;
  font-weight: 600;
}
.about-desc { font-size: 13.5px; color: var(--ink-soft); line-height: 1.6; }
.homepage-link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 600;
  word-break: break-all;
}
.topic-row { display: flex; flex-wrap: wrap; gap: 6px; }
.topic-pill {
  padding: 2px 9px;
  border-radius: var(--radius-pill);
  background: var(--teal-tint);
  color: var(--teal);
  font-size: 11.5px;
  font-weight: 500;
}
.about-list, .release-list, .contrib-list, .lang-legend {
  list-style: none;
  margin: 0;
  padding: 0;
}
.about-list { display: grid; gap: 7px; color: var(--muted); font-size: 13px; }
.about-list li { display: flex; align-items: center; gap: 8px; }
.side-empty { font-size: 12.5px; color: var(--muted); }
.release-list { display: grid; gap: 8px; }
.release-list li { display: flex; align-items: center; justify-content: space-between; gap: 8px; font-size: 13px; }
.release-list a { display: inline-flex; align-items: center; gap: 6px; text-decoration: none; color: var(--ink); }
.release-list a:hover { color: var(--teal); }
.release-list small { color: var(--muted); font-size: 12px; }

.contrib-list { display: grid; gap: 7px; }
.contrib-list a {
  display: flex;
  align-items: center;
  gap: 8px;
  text-decoration: none;
  color: var(--ink);
  font-size: 13px;
}
.contrib-list a:hover { color: var(--teal); }
.contrib-list small { margin-left: auto; color: var(--muted); font-size: 12px; }
.contrib-avatar {
  width: 24px;
  height: 24px;
  border-radius: 50%;
  object-fit: cover;
  flex: none;
}
.contrib-avatar.fallback {
  display: grid;
  place-items: center;
  background: var(--soft);
  color: var(--teal);
  font-size: 11px;
  font-weight: 700;
}

/* GitHub 风格多色语言占比条 */
.lang-bar {
  display: flex;
  height: 9px;
  border-radius: var(--radius-pill);
  overflow: hidden;
  gap: 2px;
  background: var(--glass-inset);
}
.lang-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 14px;
  font-size: 12.5px;
}
.lang-legend li {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.lang-legend strong { font-weight: 600; color: var(--ink); }
.lang-legend span { color: var(--muted); }
.lang-dot {
  width: 9px;
  height: 9px;
  border-radius: 50%;
  display: inline-block;
}

@media (max-width: 960px) {
  .repo-grid { grid-template-columns: 1fr; }
}
@media (max-width: 640px) {
  .tree-row { grid-template-columns: minmax(0, 1fr) auto; }
  .entry-msg { display: none; }
}
</style>

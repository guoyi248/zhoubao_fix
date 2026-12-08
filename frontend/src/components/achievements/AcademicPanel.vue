<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import {
  Award,
  BookMarked,
  ExternalLink,
  FileCheck2,
  FileText,
  FolderKanban,
  Pencil,
  Plus,
  Search,
  ShieldCheck,
  Trash2,
  Upload,
} from "lucide-vue-next";
import { useUserStore } from "@/stores/user";
import api from "@/utils/api";

interface AcademicItem {
  id: string;
  category: "paper" | "software_copyright" | "patent" | "award" | "project";
  category_label: string;
  title: string;
  authors: string;
  venue: string;
  year: number;
  publish_date: string | null;
  identifier: string;
  status: string;
  status_label: string;
  level: string;
  abstract: string;
  external_url: string;
  attachment_name: string;
  attachment_size: number;
  has_attachment: boolean;
}

const user = useUserStore();
const loading = ref(true);
const error = ref("");
const items = ref<AcademicItem[]>([]);
const years = ref<number[]>([]);
const counts = ref<Record<string, number>>({
  total: 0,
  paper: 0,
  software_copyright: 0,
  patent: 0,
  award: 0,
  project: 0,
});

const category = ref("");
const selectedYear = ref<number | "">("");
const query = ref("");

const categoryTabs = [
  { id: "", label: "全部成果", icon: FolderKanban },
  { id: "paper", label: "学术论文", icon: BookMarked },
  { id: "software_copyright", label: "软件著作权", icon: ShieldCheck },
  { id: "patent", label: "发明专利", icon: FileCheck2 },
  { id: "award", label: "竞赛与获奖", icon: Award },
  { id: "project", label: "科研项目", icon: FileText },
] as const;

const statusOptions = [
  { value: "published", label: "已发表 / 已授权" },
  { value: "accepted", label: "已录用 / 已受理" },
  { value: "under_review", label: "审稿 / 实审中" },
  { value: "awarded", label: "已获奖" },
  { value: "completed", label: "已结题 / 已登记" },
];

// 弹窗编辑状态
const editorOpen = ref(false);
const editingId = ref("");
const saving = ref(false);
const formError = ref("");
const uploadingId = ref("");
const proofInput = ref<HTMLInputElement>();
const proofTargetId = ref("");

const form = reactive({
  category: "paper" as AcademicItem["category"],
  title: "",
  authors: "",
  venue: "",
  year: new Date().getFullYear(),
  publish_date: "",
  identifier: "",
  status: "published",
  level: "",
  abstract: "",
  external_url: "",
});

const filteredItems = computed(() => {
  const q = query.value.trim().toLowerCase();
  return items.value.filter((item) => {
    if (category.value && item.category !== category.value) return false;
    if (selectedYear.value && item.year !== selectedYear.value) return false;
    if (!q) return true;
    return (
      item.title.toLowerCase().includes(q)
      || item.authors.toLowerCase().includes(q)
      || item.venue.toLowerCase().includes(q)
      || item.identifier.toLowerCase().includes(q)
      || item.level.toLowerCase().includes(q)
      || item.abstract.toLowerCase().includes(q)
    );
  });
});

function categoryClass(cat: string) {
  if (cat === "paper") return "cat-paper";
  if (cat === "software_copyright") return "cat-soft";
  if (cat === "patent") return "cat-patent";
  if (cat === "award") return "cat-award";
  return "cat-project";
}

function identifierLabel(cat: string) {
  if (cat === "paper") return "DOI / 卷期";
  if (cat === "software_copyright") return "登记号";
  if (cat === "patent") return "专利号 / 申请号";
  return "编号";
}

async function load() {
  loading.value = true;
  error.value = "";
  try {
    const { data } = await api.get("/achievements/academic");
    items.value = data.items;
    counts.value = data.counts;
    years.value = data.years;
  } catch (e: any) {
    error.value = e.message || "学术成果加载失败";
  } finally {
    loading.value = false;
  }
}

function openCreate() {
  editingId.value = "";
  Object.assign(form, {
    category: (category.value || "paper") as AcademicItem["category"],
    title: "",
    authors: "",
    venue: "",
    year: new Date().getFullYear(),
    publish_date: "",
    identifier: "",
    status: "published",
    level: "",
    abstract: "",
    external_url: "",
  });
  formError.value = "";
  editorOpen.value = true;
}

function openEdit(item: AcademicItem) {
  editingId.value = item.id;
  Object.assign(form, {
    category: item.category,
    title: item.title,
    authors: item.authors,
    venue: item.venue,
    year: item.year,
    publish_date: item.publish_date || "",
    identifier: item.identifier,
    status: item.status,
    level: item.level,
    abstract: item.abstract,
    external_url: item.external_url,
  });
  formError.value = "";
  editorOpen.value = true;
}

async function saveItem() {
  if (saving.value || !form.title.trim()) return;
  saving.value = true;
  formError.value = "";
  const payload = {
    category: form.category,
    title: form.title.trim(),
    authors: form.authors.trim(),
    venue: form.venue.trim(),
    year: Number(form.year) || new Date().getFullYear(),
    publish_date: form.publish_date || null,
    identifier: form.identifier.trim(),
    status: form.status,
    level: form.level.trim(),
    abstract: form.abstract.trim(),
    external_url: form.external_url.trim(),
  };
  try {
    if (editingId.value) {
      await api.patch(`/achievements/academic/${editingId.value}`, payload);
      ElMessage.success("成果已更新");
    } else {
      await api.post("/achievements/academic", payload);
      ElMessage.success("成果已登记");
    }
    editorOpen.value = false;
    await load();
  } catch (e: any) {
    formError.value = e.message || "保存失败";
  } finally {
    saving.value = false;
  }
}

async function removeItem(item: AcademicItem) {
  try {
    await ElMessageBox.confirm(`确认删除「${item.title}」？`, "删除成果", { type: "warning" });
  } catch {
    return;
  }
  try {
    await api.delete(`/achievements/academic/${item.id}`);
    ElMessage.success("已删除");
    await load();
  } catch (e: any) {
    ElMessage.error(e.message || "删除失败");
  }
}

function triggerProofUpload(id: string) {
  proofTargetId.value = id;
  proofInput.value?.click();
}

async function onProofSelected(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file || !proofTargetId.value) return;
  uploadingId.value = proofTargetId.value;
  try {
    const fd = new FormData();
    fd.append("file", file);
    await api.post(`/achievements/academic/${proofTargetId.value}/attachment`, fd, {
      headers: { "Content-Type": "multipart/form-data" },
    });
    ElMessage.success("证明材料已上传");
    await load();
  } catch (e: any) {
    ElMessage.error(e.message || "附件上传失败");
  } finally {
    uploadingId.value = "";
  }
}

onMounted(load);
</script>

<template>
  <div class="academic-panel stack" v-loading="loading">
    <!-- 紧凑 4 列统计条 -->
    <section class="stats-strip glass-panel" aria-label="成果统计">
      <div class="stat-cell">
        <span>成果总数</span>
        <strong class="num-font">{{ counts.total || 0 }}</strong>
      </div>
      <div class="stat-cell">
        <span>学术论文</span>
        <strong class="num-font accent">{{ counts.paper || 0 }}</strong>
      </div>
      <div class="stat-cell">
        <span>软件著作权</span>
        <strong class="num-font">{{ counts.software_copyright || 0 }}</strong>
      </div>
      <div class="stat-cell">
        <span>发明专利</span>
        <strong class="num-font">{{ counts.patent || 0 }}</strong>
      </div>
      <div class="stat-cell">
        <span>获奖与项目</span>
        <strong class="num-font">{{ (counts.award || 0) + (counts.project || 0) }}</strong>
      </div>
    </section>

    <el-alert v-if="error" type="error" :closable="false">
      <template #title>{{ error }} <button class="link-button" @click="load">重试</button></template>
    </el-alert>

    <section class="panel academic-body">
      <div class="toolbar">
        <div class="cat-pills" role="group" aria-label="成果分类筛选">
          <button
            v-for="tab in categoryTabs"
            :key="tab.id"
            type="button"
            :class="{ chosen: category === tab.id }"
            @click="category = tab.id"
          >
            {{ tab.label }}
            <b class="num-font">{{ tab.id ? (counts[tab.id] || 0) : (counts.total || 0) }}</b>
          </button>
        </div>
        <div class="right-tools">
          <label class="search-box">
            <Search :size="15" />
            <input v-model="query" type="search" placeholder="搜索标题、作者、刊物或编号…" aria-label="搜索成果" />
          </label>
          <el-select v-model="selectedYear" clearable placeholder="全部年份" class="year-select">
            <el-option v-for="y in years" :key="y" :label="y + ' 年'" :value="y" />
          </el-select>
          <el-button v-if="user.isAdmin" type="primary" @click="openCreate">
            <Plus :size="15" style="margin-right: 4px" /> 登记成果
          </el-button>
        </div>
      </div>

      <input ref="proofInput" hidden type="file" accept=".pdf,.png,.jpg,.jpeg,.webp,.doc,.docx" @change="onProofSelected" />

      <div v-if="filteredItems.length" class="card-list">
        <article v-for="item in filteredItems" :key="item.id" class="ach-card">
          <div class="ach-top">
            <span class="cat-badge" :class="categoryClass(item.category)">{{ item.category_label }}</span>
            <span v-if="item.level" class="level-badge">{{ item.level }}</span>
            <span class="pill" :class="item.status === 'under_review' ? 'waiting' : 'good'">{{ item.status_label }}</span>
            <span class="ach-year num-font">{{ item.year }} 年</span>
          </div>

          <h3 class="ach-title">{{ item.title }}</h3>

          <div v-if="item.authors || item.venue || item.identifier" class="ach-meta">
            <span v-if="item.authors">{{ item.authors }}</span>
            <span v-if="item.venue">{{ item.venue }}</span>
            <span v-if="item.identifier" class="num-font">{{ item.identifier }}</span>
          </div>

          <p v-if="item.abstract" class="ach-abstract">{{ item.abstract }}</p>

          <footer class="ach-foot">
            <div class="ach-links">
              <a
                v-if="item.has_attachment"
                :href="`/api/v1/achievements/academic/${item.id}/attachment`"
                target="_blank"
                rel="noopener"
                :title="item.attachment_name"
                class="link-button"
              >
                <FileText :size="14" /> 证明文件
              </a>
              <a
                v-if="item.external_url"
                :href="item.external_url"
                target="_blank"
                rel="noopener"
                class="link-button"
              >
                <ExternalLink :size="14" /> 外链
              </a>
            </div>
            <div v-if="user.isAdmin" class="ach-admin">
              <button
                type="button"
                class="mini-btn"
                :disabled="uploadingId === item.id"
                @click="triggerProofUpload(item.id)"
              >
                <Upload :size="13" /> {{ uploadingId === item.id ? '上传中…' : item.has_attachment ? '更换证明' : '上传证明' }}
              </button>
              <button type="button" class="mini-btn" @click="openEdit(item)"><Pencil :size="13" /> 编辑</button>
              <button type="button" class="mini-btn danger" @click="removeItem(item)"><Trash2 :size="13" /> 删除</button>
            </div>
          </footer>
        </article>
      </div>

      <p v-else-if="!loading" class="empty-copy">
        {{ items.length ? '没有匹配的成果。' : '暂无学术成果。' }}
      </p>
    </section>

    <!-- 登记/编辑成果弹窗 -->
    <el-dialog v-model="editorOpen" :title="editingId ? '编辑团队成果' : '登记团队成果'" width="min(580px, 94vw)" :close-on-click-modal="false">
      <form id="academic-form" class="dialog-form" @submit.prevent="saveItem">
        <div class="two-col">
          <label>成果类型
            <select v-model="form.category">
              <option value="paper">学术论文</option>
              <option value="software_copyright">软件著作权</option>
              <option value="patent">发明专利</option>
              <option value="award">竞赛与获奖</option>
              <option value="project">科研项目</option>
            </select>
          </label>
          <label>状态
            <select v-model="form.status">
              <option v-for="opt in statusOptions" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
            </select>
          </label>
        </div>
        <label>成果名称 *<input v-model.trim="form.title" required placeholder="输入论文题目、软件著作权全称或专利名称" /></label>
        <label>作者 / 发明人 / 完成人<input v-model.trim="form.authors" placeholder="例如 张明达, 郭溢, ..." /></label>
        <div class="two-col">
          <label>发表刊物 / 登记机构<input v-model.trim="form.venue" placeholder="例如 ISPRS / 国家版权局 / 国家知识产权局" /></label>
          <label>级别 / 分区（选填）<input v-model.trim="form.level" placeholder="例如 SCI 一区 / CCF-B / 发明专利" /></label>
        </div>
        <div class="two-col">
          <label>年份 *<input v-model.number="form.year" type="number" min="1990" max="2100" required /></label>
          <label>{{ identifierLabel(form.category) }}（选填）<input v-model.trim="form.identifier" placeholder="DOI、登记号或专利号" /></label>
        </div>
        <label>在线链接（选填）<input v-model.trim="form.external_url" type="url" placeholder="https://doi.org/... 或项目地址" /></label>
        <label>简介 / 核心创新点（选填）<textarea v-model="form.abstract" rows="3" placeholder="简述研究内容、应用场景或成果价值"></textarea></label>
        <el-alert v-if="formError" type="error" :closable="false" :title="formError" />
      </form>
      <template #footer>
        <el-button :disabled="saving" @click="editorOpen = false">取消</el-button>
        <el-button type="primary" native-type="submit" form="academic-form" :loading="saving">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.stats-strip {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  border: 1px solid var(--glass-edge);
  border-radius: var(--radius-lg);
  overflow: hidden;
}
.stat-cell {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 15px 18px;
}
.stat-cell + .stat-cell { border-left: 1px solid var(--line); }
.stat-cell span { font-size: 12.5px; color: var(--muted); }
.stat-cell strong { font-size: 26px; font-weight: 700; color: var(--ink); line-height: 1.1; }
.stat-cell strong.accent { color: var(--teal); }

.academic-body { padding: 18px clamp(16px, 2.2vw, 26px); }
.toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--line);
}
.cat-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  padding: 3px;
  border-radius: 10px;
  background: var(--glass-inset);
  border: 1px solid var(--line);
}
.cat-pills button {
  border: 0;
  background: transparent;
  padding: 5px 11px;
  border-radius: 7px;
  font-size: 13px;
  color: var(--muted);
  font-weight: 500;
}
.cat-pills button.chosen {
  background: #ffffff;
  color: var(--teal);
  font-weight: 600;
  box-shadow: 0 1px 4px rgb(16 44 32 / 10%);
}
.cat-pills b { margin-left: 3px; font-size: 12px; opacity: 0.8; }

.right-tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
.search-box {
  display: flex;
  align-items: center;
  gap: 8px;
  width: min(240px, 100%);
  padding: 7px 11px;
  border: 1px solid var(--line-strong);
  border-radius: 10px;
  background: var(--glass-field);
  color: var(--muted);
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
.year-select { width: 112px; }

.card-list { display: grid; gap: 14px; margin-top: 16px; }
.ach-card {
  padding: 18px 20px;
  border: 1px solid var(--line);
  border-radius: 12px;
  background: rgb(255 255 255 / 66%);
  transition: border-color var(--dur-hover) var(--ease-out), background-color var(--dur-hover) var(--ease-out);
}
.ach-card:hover {
  border-color: var(--glass-edge-hover);
  background: rgb(255 255 255 / 92%);
}
.ach-top {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.cat-badge, .level-badge {
  padding: 2px 9px;
  border-radius: var(--radius-pill);
  font-size: 12px;
  font-weight: 600;
}
.cat-paper { background: rgb(26 94 69 / 12%); color: var(--teal); }
.cat-soft { background: var(--info-bg); color: var(--info-slate); }
.cat-patent { background: rgb(118 82 158 / 12%); color: #5b3b82; }
.cat-award { background: var(--amber-bg); color: var(--amber); }
.cat-project { background: rgb(20 48 36 / 8%); color: var(--ink-soft); }
.level-badge {
  border: 1px solid var(--line-strong);
  color: var(--ink-soft);
  background: #ffffff;
}
.ach-year {
  margin-left: auto;
  font-size: 13px;
  font-weight: 600;
  color: var(--muted);
}
.ach-title {
  margin-top: 10px;
  font-family: var(--font-serif);
  font-size: 17px;
  font-weight: 600;
  color: var(--ink);
  line-height: 1.45;
}
.ach-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 10px;
  margin-top: 8px;
  font-size: 13px;
  color: var(--muted);
}
.ach-meta span + span::before {
  content: "·";
  margin-right: 10px;
  color: var(--line-strong);
}
.ach-abstract {
  margin-top: 10px;
  font-size: 13.5px;
  color: var(--muted);
  line-height: 1.65;
}
.ach-foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid var(--line);
}
.ach-links, .ach-admin {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}
.mini-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 8px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--muted);
  font-size: 12.5px;
}
.mini-btn:hover { background: var(--teal-tint); color: var(--teal); }
.mini-btn.danger:hover { background: var(--danger-bg); color: var(--danger); }

.dialog-form { display: grid; gap: 13px; }
.two-col { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.dialog-form label { display: grid; gap: 5px; font-size: 13px; font-weight: 600; color: var(--ink-soft); }
.dialog-form input, .dialog-form select, .dialog-form textarea {
  width: 100%;
  padding: 8px 11px;
  border: 1px solid var(--line-strong);
  border-radius: 9px;
  background: var(--glass-field);
  color: var(--ink);
  font-weight: 400;
}
@media (max-width: 820px) {
  .stats-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .stat-cell:nth-child(odd) { border-left: 0; }
  .stat-cell:nth-child(n + 3) { border-top: 1px solid var(--line); }
  .two-col { grid-template-columns: 1fr; }
}
</style>

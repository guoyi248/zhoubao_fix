<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import {
  ArrowRight,
  BookOpen,
  Calendar,
  CheckCircle2,
  Clock,
  FilePenLine,
  FileText,
  Mail,
  Presentation,
  Sparkles,
  UploadCloud,
  Users,
  AlertCircle,
} from "lucide-vue-next";
import ReportOriginalDrawer from "@/components/report/ReportOriginalDrawer.vue";
import { useUserStore } from "@/stores/user";
import api from "@/utils/api";
import { enterPresentationFullscreen } from "@/utils/presentation";
import { reportFileAccept, sendReportFile } from "@/utils/reportUpload";
import { dateText, weekRange, type Overview, type Period, type ReportRow } from "@/utils/week";
import { analysisLabels } from "@/utils/weeklyServices";
import { onAmbientMove, useCountUp, useStaggerEntrance } from "@/composables/useMotion";

interface CurrentReport {
  id: string;
  status: string;
  current_revision_id: string | null;
  period: Period;
  attachment_count: number;
  attachment_limits: { count: number; file_bytes: number };
}

const user = useUserStore();
const router = useRouter();
const dashboardEl = ref<HTMLElement>();
const report = ref<CurrentReport>();
const overview = ref<Overview>();
const history = ref<ReportRow[]>([]);
const openRow = ref<ReportRow>();
const filter = ref<"all" | "submitted" | "missing">("all");
const fileInput = ref<HTMLInputElement>();
const dragOver = ref(false);
const uploading = ref(false);
const uploadError = ref("");
const loading = ref(true);
const error = ref("");
const hasAnimated = ref(false);

const { play: playEntrance } = useStaggerEntrance(dashboardEl, "[data-stagger]");

const period = computed(() => report.value?.period);
const editable = computed(() => report.value?.status === "draft" || report.value?.status === "resubmitted");
const ownPublished = computed(() =>
  (user.isAdmin ? overview.value?.submitted : history.value)?.find(
    (r) => r.id === report.value?.id && r.current_revision_id,
  ),
);
const previous = computed(() =>
  history.value.filter((r) => r.current_revision_id && r.id !== report.value?.id).slice(0, 6),
);
const stateLabel = computed(() => {
  if (report.value?.status === "archived") return "已归档";
  if (report.value?.status === "resubmitted") return "更正中";
  return report.value?.current_revision_id ? "已提交" : "待提交";
});

// 真实统计指标（严格基于后端接口数据）
const submittedCount = computed(() => overview.value?.submitted.length || 0);
const missingCount = computed(() => overview.value?.missing.length || 0);
const totalMembers = computed(() => submittedCount.value + missingCount.value);
const submissionRate = computed(() =>
  totalMembers.value > 0 ? Math.round((submittedCount.value / totalMembers.value) * 100) : 0,
);
const personalHistoryCount = computed(() => history.value.filter((r) => r.current_revision_id).length);
const personalAttachmentCount = computed(() => report.value?.attachment_count || 0);

// Count-up 数字增长动画
const animTotal = useCountUp(totalMembers, 0.72);
const animSubmitted = useCountUp(submittedCount, 0.78);
const animMissing = useCountUp(missingCount, 0.78);
const animRate = useCountUp(submissionRate, 0.88);
const animPersonalHistory = useCountUp(personalHistoryCount, 0.72);
const animAttachments = useCountUp(personalAttachmentCount, 0.6);

const filters = computed(() => [
  { value: "all", name: "全部成员", count: totalMembers.value },
  { value: "submitted", name: "已提交", count: submittedCount.value },
  { value: "missing", name: "待提交", count: missingCount.value },
] as const);

const canUpload = computed(
  () => editable.value && report.value && report.value.attachment_count < report.value.attachment_limits.count,
);

function weekLabel(row: ReportRow) {
  const [year, week] = row.period_label.split("-W");
  return year + " 年第 " + Number(week) + " 周";
}
function publishedTitle(row: ReportRow) {
  return row.published_filename || weekLabel(row) + "周报";
}

async function load() {
  loading.value = true;
  error.value = "";
  try {
    const { data } = await api.get<CurrentReport>("/me/reports/current");
    report.value = data;
    if (user.isAdmin) {
      const team = await api.get<Overview>("/admin/reports/overview", { params: { period: data.period.id } });
      overview.value = team.data;
    } else {
      history.value = (await api.get<ReportRow[]>("/me/reports/")).data;
    }
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : "周报加载失败";
  } finally {
    loading.value = false;
    if (!hasAnimated.value && !error.value) {
      hasAnimated.value = true;
      await nextTick();
      playEntrance();
    }
  }
}

async function upload(files?: FileList | null) {
  dragOver.value = false;
  if (!files?.length || !report.value || !canUpload.value || uploading.value) return;
  const file = files[0];
  if (files.length !== 1) {
    uploadError.value = "请先选择一份周报，上传后可以继续添加附件。";
    return;
  }
  if (!reportFileAccept.split(",").some((ext) => file.name.toLowerCase().endsWith(ext))) {
    uploadError.value = "请选择 Word、Excel、PPT、PDF、TXT 或 Markdown 文件。";
    return;
  }
  uploadError.value = "";
  uploading.value = true;
  try {
    const uploaded = await sendReportFile("/me/reports/" + report.value.id + "/attachments", file);
    report.value.attachment_count++;
    await router.push({ path: "/reports/current", query: { file: uploaded.id } });
  } catch (cause) {
    uploadError.value = cause instanceof Error ? cause.message : "文件上传失败，请重试。";
  } finally {
    uploading.value = false;
  }
}

function chooseFile(event: Event) {
  const input = event.target as HTMLInputElement;
  void upload(input.files);
  input.value = "";
}

onMounted(load);
</script>

<template>
  <div ref="dashboardEl" class="dashboard" :aria-busy="loading">
    <!-- 第一层：工作台顶部标题、本周日期、截止时间与高频核心入口 -->
    <header class="week-head glass-heading ambient-card" data-stagger @mousemove="onAmbientMove">
      <div class="week-title">
        <div class="title-row">
          <h1 class="page-title">本周工作台</h1>
          <span v-if="report" class="pill" :class="editable ? 'waiting' : 'good'">
            {{ stateLabel }}
          </span>
        </div>
        <div v-if="period" class="period">
          <span class="period-chip">
            <Calendar :size="14" :stroke-width="1.8" aria-hidden="true" />
            <span class="num-font">{{ period.iso_year }} 年第 {{ period.iso_week }} 周</span>
          </span>
          <span class="period-chip num-font">{{ weekRange(period) }}</span>
          <span class="period-chip deadline-chip">
            <Clock :size="14" :stroke-width="1.8" aria-hidden="true" />
            截止 <span class="num-font">{{ dateText(period.deadline, true) }}</span>
          </span>
        </div>
      </div>
      <div class="hero-actions">
        <router-link
          v-if="report"
          to="/reports/current"
          :class="user.isAdmin && overview?.submitted.length ? 'btn-secondary' : 'btn-primary'"
        >
          <FilePenLine :size="16" :stroke-width="1.85" aria-hidden="true" />
          {{ editable ? (report.attachment_count ? '继续提交周报' : '撰写本周周报') : '查看我的周报' }}
        </router-link>
        <router-link
          v-if="user.isAdmin && overview?.submitted.length && period"
          class="btn-primary"
          :to="{ path: '/admin/presentation', query: { period: period.id } }"
          @click="enterPresentationFullscreen($event)"
        >
          <Presentation :size="16" :stroke-width="1.85" aria-hidden="true" />
          开始组会
        </router-link>
      </div>
    </header>

    <el-alert v-if="error" type="error" :closable="false">
      <template #title>{{ error }} <button class="link-button" @click="load">重试</button></template>
    </el-alert>

    <!-- 骨架屏加载态 -->
    <template v-if="loading">
      <div class="bento-grid">
        <div v-for="n in 4" :key="n" class="kpi-card glass-panel">
          <div class="skeleton-shimmer" style="width: 44%; height: 14px; margin-bottom: 16px"></div>
          <div class="skeleton-shimmer" style="width: 58%; height: 34px; margin-bottom: 12px"></div>
          <div class="skeleton-shimmer" style="width: 72%; height: 12px"></div>
        </div>
      </div>
      <div class="workspace-grid">
        <div class="glass-panel skeleton-block">
          <div class="skeleton-shimmer" style="width: 28%; height: 20px; margin-bottom: 20px"></div>
          <div v-for="i in 4" :key="i" class="skeleton-shimmer" style="width: 100%; height: 48px; margin-bottom: 12px"></div>
        </div>
        <div class="glass-panel skeleton-block">
          <div class="skeleton-shimmer" style="width: 40%; height: 20px; margin-bottom: 20px"></div>
          <div class="skeleton-shimmer" style="width: 100%; height: 112px"></div>
        </div>
      </div>
    </template>

    <template v-else-if="!error">
      <!-- 第二层：Bento Grid 核心统计卡片（仅使用真实接口数据） -->
      <section v-if="user.isAdmin && overview" class="bento-grid" aria-label="本周团队统计">
        <article class="kpi-card kpi-featured glass-panel ambient-card" data-stagger @mousemove="onAmbientMove">
          <div class="kpi-top">
            <span class="kpi-label">周报提交率</span>
            <span class="kpi-badge good">{{ animSubmitted }} / {{ animTotal }}</span>
          </div>
          <div class="kpi-value num-font">
            {{ animRate }}<small>%</small>
          </div>
          <div class="progress-track" role="progressbar" :aria-valuenow="submissionRate" aria-valuemin="0" aria-valuemax="100">
            <div class="progress-fill" :style="{ width: submissionRate + '%' }"></div>
          </div>
        </article>

        <article class="kpi-card glass-panel ambient-card" data-stagger @mousemove="onAmbientMove">
          <div class="kpi-top">
            <span class="kpi-label">团队成员</span>
            <span class="kpi-icon"><Users :size="16" :stroke-width="1.8" /></span>
          </div>
          <div class="kpi-value num-font">{{ animTotal }}</div>
          <p class="kpi-hint">本周应交周报成员总数</p>
        </article>

        <article class="kpi-card glass-panel ambient-card" data-stagger @mousemove="onAmbientMove">
          <div class="kpi-top">
            <span class="kpi-label">已提交人数</span>
            <span class="kpi-icon good"><CheckCircle2 :size="16" :stroke-width="1.8" /></span>
          </div>
          <div class="kpi-value num-font accent">{{ animSubmitted }}</div>
          <p class="kpi-hint">支持一键进入组会展示与 AI 解析</p>
        </article>

        <article class="kpi-card glass-panel ambient-card" data-stagger @mousemove="onAmbientMove">
          <div class="kpi-top">
            <span class="kpi-label">待提交人数</span>
            <span class="kpi-icon" :class="missingCount ? 'waiting' : 'good'">
              <AlertCircle :size="16" :stroke-width="1.8" />
            </span>
          </div>
          <div class="kpi-value num-font" :class="{ amber: missingCount > 0 }">{{ animMissing }}</div>
          <p class="kpi-hint">
            <router-link v-if="missingCount" to="/reminders" class="inline-action">前往邮箱提醒 →</router-link>
            <span v-else>本周全员均已提交</span>
          </p>
        </article>
      </section>

      <!-- 普通成员视角的精简统计卡片 -->
      <section v-else-if="report && period" class="bento-grid member-bento" aria-label="个人周报概览">
        <article class="kpi-card kpi-featured glass-panel ambient-card" data-stagger @mousemove="onAmbientMove">
          <div class="kpi-top">
            <span class="kpi-label">本周状态</span>
            <span class="pill" :class="editable ? 'waiting' : 'good'">{{ stateLabel }}</span>
          </div>
          <div class="kpi-status-text">{{ editable ? '等待提交本周周报' : '本周周报已就绪' }}</div>
          <p class="kpi-hint">截止时间 {{ dateText(period.deadline, true) }}（北京时间）</p>
        </article>

        <article class="kpi-card glass-panel ambient-card" data-stagger @mousemove="onAmbientMove">
          <div class="kpi-top">
            <span class="kpi-label">已提交历史周报</span>
            <span class="kpi-icon good"><FileText :size="16" :stroke-width="1.8" /></span>
          </div>
          <div class="kpi-value num-font">{{ animPersonalHistory }}</div>
          <p class="kpi-hint"><router-link to="/reports" class="inline-action">浏览全部历史记录 →</router-link></p>
        </article>

        <article class="kpi-card glass-panel ambient-card" data-stagger @mousemove="onAmbientMove">
          <div class="kpi-top">
            <span class="kpi-label">本周附件</span>
            <span class="kpi-icon"><UploadCloud :size="16" :stroke-width="1.8" /></span>
          </div>
          <div class="kpi-value num-font">
            {{ animAttachments }}<small> / {{ report.attachment_limits.count }}</small>
          </div>
          <p class="kpi-hint">支持 Word / Excel / PPT / PDF / Markdown</p>
        </article>
      </section>

      <!-- 第三层：不对称双列工作区（核心列表 + 个人提交与快捷工具） -->
      <div class="workspace-grid">
        <!-- 左侧主栏：管理员看成员提交情况，普通成员看往期提交 -->
        <section v-if="user.isAdmin && overview && period" class="surface-card glass-panel" data-stagger aria-labelledby="team-title">
          <header class="card-head">
            <div>
              <h2 id="team-title">成员提交情况</h2>
              <p class="card-sub">点击文件名可快速查阅原文，或直接查看 AI 解析与组会展示</p>
            </div>
            <router-link class="link-button" to="/admin/reports">
              往期周报 <ArrowRight :size="14" :stroke-width="1.9" />
            </router-link>
          </header>

          <div class="toolbar">
            <div class="filters" role="group" aria-label="按提交状态筛选成员">
              <button
                v-for="tab in filters"
                :key="tab.value"
                type="button"
                :aria-pressed="filter === tab.value"
                @click="filter = tab.value"
              >
                {{ tab.name }} <b class="num-font">{{ tab.count }}</b>
              </button>
            </div>
            <router-link v-if="overview.missing.length" class="link-button" to="/reminders">
              <Mail :size="14" :stroke-width="1.85" /> 邮箱提醒
            </router-link>
          </div>

          <div class="team-row column-head" aria-hidden="true">
            <span>成员</span><span>周报文件</span><span>AI 解析</span><span>组会</span>
          </div>

          <div class="team-list" v-auto-animate>
            <template v-if="filter !== 'missing'">
              <article v-for="row in overview.submitted" :key="row.id" class="team-row">
                <div class="person">
                  <span class="avatar" aria-hidden="true">{{ Array.from(row.owner_name)[0] }}</span>
                  <div class="person-copy">
                    <strong>{{ row.owner_name }}</strong>
                    <small class="state-done">已提交</small>
                  </div>
                </div>
                <div class="file-cell">
                  <button class="file-title" :title="publishedTitle(row)" @click="openRow = row">
                    {{ publishedTitle(row) }}
                  </button>
                  <small class="num-font">
                    第 {{ row.revision_no }} 版<span v-if="row.submitted_at"> · {{ dateText(row.submitted_at, true) }} 提交</span>
                  </small>
                </div>
                <router-link
                  class="ai-link"
                  :to="{ path: '/analysis', query: { period: period.id, revision: row.current_revision_id } }"
                >
                  <Sparkles :size="13" :stroke-width="1.8" aria-hidden="true" />
                  <span class="mobile-only">AI 解析 · </span>{{ analysisLabels[row.analysis_status] || '查看解析' }}
                </router-link>
                <div class="row-actions">
                  <router-link
                    class="link-button"
                    :aria-label="'展示' + row.owner_name + '的周报'"
                    :to="{ path: '/admin/presentation', query: { period: period.id, revision: row.current_revision_id } }"
                    @click="enterPresentationFullscreen($event)"
                  >
                    展示
                  </router-link>
                </div>
              </article>
            </template>

            <template v-if="filter !== 'submitted'">
              <article v-for="member in overview.missing" :key="member.id" class="team-row missing-row">
                <div class="person">
                  <span class="avatar quiet" aria-hidden="true">{{ Array.from(member.name)[0] }}</span>
                  <div class="person-copy">
                    <strong>{{ member.name }}</strong>
                    <small class="state-pending">待提交</small>
                  </div>
                </div>
                <span class="missing-file" aria-hidden="true">尚未提交本周周报</span>
              </article>
            </template>
          </div>

          <p v-if="!filters.find((t) => t.value === filter)?.count" class="empty-copy">
            {{ filter === 'missing' ? '本周成员均已提交。' : filter === 'submitted' ? '本周尚无人提交。' : '本周暂无成员。' }}
          </p>
        </section>

        <!-- 普通成员左侧主栏：往期提交 -->
        <section v-if="!user.isAdmin" class="surface-card glass-panel" data-stagger aria-labelledby="history-title">
          <header class="card-head">
            <div>
              <h2 id="history-title">近期提交</h2>
              <p class="card-sub">点击任意记录可快速预览已发布的周报原文</p>
            </div>
            <router-link class="link-button" to="/reports">
              全部周报 <ArrowRight :size="14" :stroke-width="1.9" />
            </router-link>
          </header>
          <div class="history-list">
            <button v-for="row in previous" :key="row.id" class="published history-row" @click="openRow = row">
              <span class="soft-icon" aria-hidden="true"><FileText :size="17" :stroke-width="1.75" /></span>
              <span class="file-cell">
                <strong class="file-title">{{ publishedTitle(row) }}</strong>
                <small class="num-font">
                  {{ weekLabel(row) }} · 第 {{ row.revision_no }} 版<span v-if="row.submitted_at"> · {{ dateText(row.submitted_at, true) }} 提交</span>
                </small>
              </span>
              <ArrowRight :size="15" :stroke-width="1.8" class="row-arrow" aria-hidden="true" />
            </button>
          </div>
          <p v-if="!previous.length" class="empty-copy">暂无往期周报。</p>
        </section>

        <!-- 右侧副栏：个人提交入口 + 团队工具快捷通道 -->
        <aside class="side-stack">
          <section v-if="report && period" class="surface-card personal glass-panel ambient-card" data-stagger aria-labelledby="personal-title" @mousemove="onAmbientMove">
            <header class="card-head">
              <div class="card-label">
                <h2 id="personal-title">我的提交</h2>
                <span :class="['pill', editable ? 'waiting' : 'good']">{{ stateLabel }}</span>
              </div>
            </header>

            <div v-if="ownPublished" class="published current-published">
              <span class="soft-icon" aria-hidden="true"><FileText :size="17" :stroke-width="1.75" /></span>
              <div class="file-cell">
                <button class="file-title" :title="'打开原文 · ' + publishedTitle(ownPublished)" @click="openRow = ownPublished">
                  {{ publishedTitle(ownPublished) }}
                </button>
                <small class="num-font">
                  第 {{ ownPublished.revision_no }} 版<span v-if="ownPublished.submitted_at"> · {{ dateText(ownPublished.submitted_at, true) }}</span>
                </small>
              </div>
            </div>

            <template v-if="canUpload">
              <input ref="fileInput" hidden type="file" :accept="reportFileAccept" @change="chooseFile" />
              <button
                class="upload-zone"
                :class="{ dragging: dragOver, compact: report.attachment_count }"
                :disabled="uploading"
                @click="fileInput?.click()"
                @dragover.prevent="dragOver = true"
                @dragleave="dragOver = false"
                @drop.prevent="upload($event.dataTransfer?.files)"
              >
                <span class="upload-icon"><UploadCloud :size="20" :stroke-width="1.75" /></span>
                <span>
                  <strong>{{ uploading ? '正在上传…' : report.attachment_count ? '继续添加附件' : '拖放或选择周报文件' }}</strong>
                  <small>支持 Word、Excel、PPT、PDF、TXT 或 Markdown</small>
                </span>
              </button>
              <p v-if="uploadError" class="upload-error" role="alert">{{ uploadError }}</p>
            </template>

            <footer class="personal-foot">
              <span v-if="editable && report.attachment_count" class="draft-note">
                草稿中已有 <strong class="num-font">{{ report.attachment_count }}</strong> 个附件
              </span>
              <router-link to="/reports/current" :class="editable && report.attachment_count ? 'btn-primary sm' : 'link-button'">
                {{ editable ? (report.attachment_count ? '继续提交' : '打开周报编辑器') : report.status === 'submitted' ? '更正周报' : '查看周报详情' }}
                <ArrowRight :size="14" :stroke-width="1.9" />
              </router-link>
            </footer>
          </section>

          <!-- 第四层：AI 解析、知识库与快捷工作流入口 -->
          <section class="surface-card quick-links glass-panel" data-stagger aria-label="快捷入口">
            <header class="card-head compact-head">
              <h2>工作流直达</h2>
            </header>
            <div class="quick-grid">
              <router-link
                class="quick-item"
                :to="period ? { path: '/analysis', query: { period: period.id } } : '/analysis'"
              >
                <span class="soft-icon"><Sparkles :size="16" :stroke-width="1.8" /></span>
                <div class="quick-copy">
                  <strong>AI 周报解析</strong>
                  <small>查看本周进展摘要与关键结论</small>
                </div>
                <ArrowRight :size="14" class="row-arrow" />
              </router-link>
              <router-link class="quick-item" to="/knowledge">
                <span class="soft-icon blue"><BookOpen :size="16" :stroke-width="1.8" /></span>
                <div class="quick-copy">
                  <strong>组内知识库</strong>
                  <small>沉淀规范文档与协作资料</small>
                </div>
                <ArrowRight :size="14" class="row-arrow" />
              </router-link>
              <router-link class="quick-item" :to="user.isAdmin ? '/admin/progress' : '/private-plans'">
                <span class="soft-icon amber"><Calendar :size="16" :stroke-width="1.8" /></span>
                <div class="quick-copy">
                  <strong>{{ user.isAdmin ? '成员进度表' : '个人计划' }}</strong>
                  <small>{{ user.isAdmin ? '跨周追踪团队成员任务脉络' : '管理仅自己可见的待办计划' }}</small>
                </div>
                <ArrowRight :size="14" class="row-arrow" />
              </router-link>
            </div>
          </section>
        </aside>
      </div>
    </template>

    <ReportOriginalDrawer :row="openRow" :admin="user.isAdmin" @close="openRow = undefined" />
  </div>
</template>

<style scoped>
.dashboard {
  display: grid;
  align-content: start;
  gap: var(--space-5);
  min-width: 0;
  min-height: 220px;
  container-type: inline-size;
}

/* ── 第一层 Hero Header ── */
.week-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 16px 24px;
}
.week-title { min-width: 0; }
.title-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}
.period {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 14px;
  margin-top: 10px;
  color: var(--muted);
  font-size: 13px;
}
.period-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.period-chip + .period-chip {
  padding-left: 14px;
  border-left: 1px solid var(--line-strong);
}
.deadline-chip { color: var(--ink-soft); }

.hero-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
.btn-primary,
.btn-secondary {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 10px 18px;
  border-radius: 11px;
  font-size: 14px;
  font-weight: 600;
  text-decoration: none;
  white-space: nowrap;
  transition:
    transform var(--dur-press) var(--ease-out),
    background-color var(--dur-hover) var(--ease-out),
    box-shadow var(--dur-hover) var(--ease-out),
    border-color var(--dur-hover) var(--ease-out);
}
.btn-primary.sm { padding: 8px 14px; font-size: 13.5px; }
.btn-primary {
  color: #ffffff;
  background: linear-gradient(180deg, #217052 0%, #18583f 100%);
  border: 1px solid #16523b;
  box-shadow:
    inset 0 1px 0 rgb(255 255 255 / 22%),
    0 4px 12px -3px rgb(20 78 55 / 38%);
}
.btn-primary:hover {
  color: #ffffff;
  background: linear-gradient(180deg, #257c5b 0%, #1b6347 100%);
  box-shadow:
    inset 0 1px 0 rgb(255 255 255 / 26%),
    0 8px 18px -4px rgb(20 78 55 / 44%);
}
.btn-secondary {
  color: var(--ink-soft);
  background: rgb(255 255 255 / 78%);
  border: 1px solid var(--line-strong);
}
.btn-secondary:hover {
  color: var(--teal);
  background: #ffffff;
  border-color: var(--glass-edge-hover);
}
.btn-primary:active,
.btn-secondary:active { transform: scale(0.97); }

/* ── 第二层 Bento Grid 统计卡片 ── */
.bento-grid {
  display: grid;
  grid-template-columns: 1.35fr repeat(3, minmax(0, 1fr));
  gap: var(--space-4);
}
.bento-grid.member-bento {
  grid-template-columns: 1.45fr repeat(2, minmax(0, 1fr));
}
.kpi-card {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  min-width: 0;
  padding: 20px 22px;
  border: 1px solid var(--glass-edge);
  border-radius: var(--radius-lg);
  transition:
    transform var(--dur-panel) var(--ease-out),
    border-color var(--dur-panel) var(--ease-out),
    box-shadow var(--dur-panel) var(--ease-out);
}
.kpi-card:hover {
  transform: translateY(-2px);
  border-color: var(--glass-edge-hover);
  box-shadow: var(--glass-shadow-hover);
}
.kpi-featured {
  background: linear-gradient(155deg, rgb(255 255 255 / 90%) 0%, rgb(236 247 240 / 82%) 100%);
}
.kpi-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.kpi-label {
  color: var(--muted);
  font-size: 13px;
  font-weight: 500;
}
.kpi-icon {
  display: inline-grid;
  place-items: center;
  width: 30px;
  height: 30px;
  border-radius: 9px;
  background: rgb(20 48 36 / 6%);
  color: var(--muted);
}
.kpi-icon.good { background: var(--soft); color: var(--teal); }
.kpi-icon.waiting { background: var(--amber-bg); color: var(--amber); }
.kpi-badge {
  padding: 3px 9px;
  border-radius: var(--radius-pill);
  font-family: var(--font-num);
  font-size: 12px;
  font-weight: 600;
}
.kpi-badge.good { background: var(--soft); color: var(--teal); }

.kpi-value {
  margin: 14px 0 8px;
  font-size: var(--text-kpi);
  font-weight: 700;
  line-height: 1.05;
  letter-spacing: -0.03em;
  color: var(--ink);
}
.kpi-value small {
  font-size: 0.48em;
  font-weight: 600;
  color: var(--muted);
  margin-left: 2px;
}
.kpi-value.accent { color: var(--teal); }
.kpi-value.amber { color: var(--amber); }

.kpi-status-text {
  margin: 14px 0 8px;
  font-family: var(--font-serif);
  font-size: 22px;
  font-weight: 600;
  color: var(--ink);
  line-height: 1.3;
}
.kpi-hint {
  color: var(--muted);
  font-size: 12.5px;
  line-height: 1.5;
}
.inline-action {
  color: var(--teal);
  font-weight: 500;
  text-decoration: none;
}
.inline-action:hover { text-decoration: underline; }

.progress-track {
  height: 6px;
  margin-top: 8px;
  border-radius: var(--radius-pill);
  background: rgb(20 48 36 / 10%);
  overflow: hidden;
}
.progress-fill {
  height: 100%;
  border-radius: var(--radius-pill);
  background: linear-gradient(90deg, var(--teal) 0%, #2f8b68 100%);
  transition: width 820ms var(--ease-out);
}

/* ── 第三层不对称双列工作区 ── */
.workspace-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.58fr) minmax(300px, 1fr);
  gap: var(--space-5);
  align-items: start;
}
.side-stack {
  display: grid;
  gap: var(--space-5);
  min-width: 0;
}

.surface-card {
  border: 1px solid var(--glass-edge);
  border-radius: var(--radius-lg);
  min-width: 0;
  padding: 0 clamp(18px, 2.2vw, 26px);
}
.skeleton-block { padding: 24px; border-radius: var(--radius-lg); }

.card-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 14px;
  padding: 20px 0 16px;
}
.card-head.compact-head { padding-bottom: 12px; }
.card-sub {
  margin-top: 3px;
  color: var(--muted);
  font-size: 12.5px;
}
.card-label { display: flex; align-items: center; gap: 10px; }

.toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-bottom: 14px;
}
.filters {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
  padding: 3px;
  border-radius: 10px;
  background: var(--glass-inset);
  border: 1px solid var(--line);
}
.filters button {
  background: transparent;
  border: 0;
  border-radius: 7px;
  color: var(--muted);
  padding: 6px 11px;
  font-size: 13px;
  font-weight: 500;
  transition: background-color var(--dur-hover) var(--ease-out), color var(--dur-hover) var(--ease-out), box-shadow var(--dur-hover) var(--ease-out);
}
.filters button:hover { color: var(--ink); }
.filters button[aria-pressed="true"] {
  background: #ffffff;
  color: var(--teal);
  font-weight: 600;
  box-shadow: 0 1px 4px rgb(16 44 32 / 10%);
}
.filters b { margin-left: 3px; font-weight: 600; opacity: 0.85; }

/* 成员表格行 */
.team-row {
  display: grid;
  grid-template-columns: minmax(112px, 1fr) minmax(150px, 2.35fr) minmax(96px, 0.9fr) minmax(60px, 0.55fr);
  column-gap: 14px;
  align-items: center;
  padding: 13px 10px;
  border-top: 1px solid var(--line);
  min-width: 0;
  border-radius: 0;
  transition: background-color var(--dur-hover) var(--ease-out);
}
.team-list .team-row:hover {
  background: rgb(255 255 255 / 62%);
}
.column-head {
  background: var(--glass-inset);
  border: 0;
  border-radius: 9px;
  font-size: 12px;
  font-weight: 600;
  color: var(--muted);
  padding-top: 9px;
  padding-bottom: 9px;
}
.team-list { padding-bottom: 8px; }
.person { display: flex; align-items: center; gap: 10px; min-width: 0; }
.person-copy { min-width: 0; }
.person strong { font-size: 14px; font-weight: 600; overflow-wrap: anywhere; display: block; }
.person small, .file-cell small, .upload-zone small { display: block; font-size: 12px; margin-top: 3px; }
.person small::before {
  content: "";
  display: inline-block;
  height: 6px;
  width: 6px;
  background: currentColor;
  border-radius: 50%;
  margin-right: 5px;
  vertical-align: 1px;
}
.state-done { color: var(--teal); }
.state-pending { color: var(--amber); }
.quiet { background: rgb(238 236 226 / 90%); color: #756b49; }

.file-cell { min-width: 0; }
.file-title {
  display: block;
  text-align: left;
  max-width: 100%;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  background: none;
  border: 0;
  padding: 0;
  color: var(--ink);
  font-size: 14px;
  font-weight: 600;
  line-height: 1.5;
  transition: color var(--dur-hover) var(--ease-out);
}
.file-title:hover { color: var(--teal); text-decoration: underline; text-underline-offset: 3px; }
.file-cell small, .missing-file { color: var(--muted); font-size: 12px; line-height: 1.55; }

.ai-link {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--ink-soft);
  text-decoration: none;
  padding: 4px 8px;
  margin-left: -8px;
  border-radius: 7px;
  transition: background-color var(--dur-hover) var(--ease-out), color var(--dur-hover) var(--ease-out);
}
.ai-link:hover { background: var(--teal-tint); color: var(--teal); }
.row-actions { display: flex; align-items: center; justify-content: flex-end; gap: 10px; }
.mobile-only { display: none; }
.missing-file { grid-column: 2 / -1; }

/* 个人提交卡片 */
.personal { padding-bottom: 18px; }
.published {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 13px 10px;
  border-top: 1px solid var(--line);
  border-radius: var(--radius-md);
  transition: background-color var(--dur-hover) var(--ease-out);
}
.current-published {
  border: 1px solid var(--line);
  background: rgb(255 255 255 / 54%);
  margin-bottom: 14px;
}
.published > .file-cell { flex: 1; }
.history-list { padding-bottom: 10px; }
.history-row {
  width: 100%;
  text-align: left;
  background: transparent;
  border: 0;
  border-top: 1px solid var(--line);
  border-radius: 0;
  color: var(--muted);
}
.history-row:hover { background: rgb(255 255 255 / 66%); }
.history-row:hover .row-arrow { transform: translateX(3px); color: var(--teal); }

.upload-zone {
  display: flex;
  width: 100%;
  align-items: center;
  gap: 14px;
  text-align: left;
  padding: 20px 18px;
  background: var(--glass-inset);
  color: var(--teal);
  border: 1.5px dashed rgb(26 94 69 / 34%);
  border-radius: 14px;
  margin-bottom: 14px;
  transition:
    background-color var(--dur-hover) var(--ease-out),
    border-color var(--dur-hover) var(--ease-out),
    transform var(--dur-press) var(--ease-out),
    box-shadow var(--dur-hover) var(--ease-out);
}
.upload-zone:hover,
.upload-zone.dragging {
  background: rgb(255 255 255 / 86%);
  border-color: var(--teal);
  box-shadow: 0 8px 20px -10px rgb(26 94 69 / 28%);
}
.upload-zone:active:not(:disabled) { transform: scale(0.99); }
.upload-zone.compact { padding: 13px 16px; }
.upload-zone strong { display: block; font-size: 14.5px; font-weight: 600; color: var(--ink); }
.upload-zone small { color: var(--muted); line-height: 1.5; }
.upload-icon {
  display: grid;
  place-items: center;
  width: 42px;
  height: 42px;
  flex: none;
  background: var(--soft);
  color: var(--teal);
  border-radius: 11px;
}
.upload-error { color: var(--danger); font-size: 13px; margin: 0 0 12px; }

.personal-foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 14px;
  padding-top: 4px;
}
.personal-foot > a:only-child { margin-left: auto; }
.draft-note { color: var(--muted); font-size: 12.5px; }

/* 快捷工作流卡片 */
.quick-links { padding-bottom: 14px; }
.quick-grid { display: grid; gap: 6px; }
.quick-item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 11px 10px;
  border-radius: 12px;
  border: 1px solid transparent;
  text-decoration: none;
  color: var(--ink);
  transition:
    background-color var(--dur-hover) var(--ease-out),
    border-color var(--dur-hover) var(--ease-out),
    transform var(--dur-hover) var(--ease-out);
}
.quick-item:hover {
  background: rgb(255 255 255 / 72%);
  border-color: var(--line);
  transform: translateX(2px);
}
.quick-copy { flex: 1; min-width: 0; }
.quick-copy strong { display: block; font-size: 14px; font-weight: 600; color: var(--ink); }
.quick-copy small { display: block; margin-top: 2px; font-size: 12px; color: var(--muted); }
.row-arrow {
  flex: none;
  color: var(--muted-subtle);
  transition: transform var(--dur-hover) var(--ease-out), color var(--dur-hover) var(--ease-out);
}
.quick-item:hover .row-arrow { transform: translateX(3px); color: var(--teal); }

/* ── 容器响应式 ── */
@container (max-width: 980px) {
  .bento-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .bento-grid.member-bento { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .bento-grid.member-bento .kpi-featured { grid-column: 1 / -1; }
  .workspace-grid { grid-template-columns: 1fr; }
}
@container (max-width: 620px) {
  .bento-grid,
  .bento-grid.member-bento { grid-template-columns: 1fr; }
  .period-chip + .period-chip { padding-left: 0; border-left: 0; }
  .team-row { grid-template-columns: minmax(0, 1fr) auto; gap: 8px 12px; padding: 14px 4px; }
  .person { grid-column: 1; grid-row: 1; }
  .person-copy { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
  .person small { margin: 0; }
  .file-cell { grid-column: 1 / -1; grid-row: 2; }
  .ai-link { grid-column: 1 / -1; grid-row: 3; justify-self: start; margin-left: 0; padding: 4px 0; }
  .mobile-only { display: inline; }
  .row-actions { grid-column: 2; grid-row: 1; }
  .column-head, .missing-file { display: none; }
  .person .avatar { width: 30px; height: 30px; font-size: 12px; border-radius: 8px; }
  .upload-zone { padding: 16px 14px; }
}
</style>

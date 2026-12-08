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
  FolderGit2,
  Mail,
  Presentation,
  Sparkles,
  UploadCloud,
  Users,
  AlertCircle,
} from "lucide-vue-next";
import ReportOriginalDrawer from "@/components/report/ReportOriginalDrawer.vue";
import UploadProgressCard from "@/components/report/UploadProgressCard.vue";
import { useUserStore } from "@/stores/user";
import api from "@/utils/api";
import { enterPresentationFullscreen } from "@/utils/presentation";
import {
  describeUploadError,
  reportFileAccept,
  sendReportFile,
  validateReportFile,
  type UploadProgress,
} from "@/utils/reportUpload";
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
const uploadProgress = ref<UploadProgress | null>(null);
const uploadError = ref("");
const loading = ref(true);
const error = ref("");
const hasAnimated = ref(false);

const { play: playEntrance } = useStaggerEntrance(dashboardEl, "[data-stagger]");

const period = computed(() => report.value?.period);
const editable = computed(() => report.value?.status === "draft" || report.value?.status === "resubmitted");
const ownPublished = computed(() =>
  overview.value?.submitted.find((r) => r.id === report.value?.id && r.current_revision_id)
  || history.value.find((r) => r.id === report.value?.id && r.current_revision_id),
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

// Count-up 数字增长动画
const animTotal = useCountUp(totalMembers, 0.72);
const animSubmitted = useCountUp(submittedCount, 0.78);
const animMissing = useCountUp(missingCount, 0.78);
const animRate = useCountUp(submissionRate, 0.88);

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
    const overviewEndpoint = user.isAdmin ? "/admin/reports/overview" : "/me/reports/team/overview";
    if (user.isAdmin) {
      const [currentRes, teamRes] = await Promise.all([
        api.get<CurrentReport>("/me/reports/current"),
        api.get<Overview>(overviewEndpoint),
      ]);
      report.value = currentRes.data;
      overview.value = teamRes.data;
    } else {
      const [currentRes, teamRes, histRes] = await Promise.all([
        api.get<CurrentReport>("/me/reports/current"),
        api.get<Overview>(overviewEndpoint),
        api.get<ReportRow[]>("/me/reports/"),
      ]);
      report.value = currentRes.data;
      overview.value = teamRes.data;
      history.value = histRes.data;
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
  const preCheck = validateReportFile(file, report.value.attachment_limits?.file_bytes);
  if (preCheck) {
    uploadError.value = preCheck;
    return;
  }
  uploadError.value = "";
  uploading.value = true;
  try {
    const uploaded = await sendReportFile(
      "/me/reports/" + report.value.id + "/attachments",
      file,
      (progress) => { uploadProgress.value = progress; },
    );
    report.value.attachment_count++;
    await router.push({ path: "/reports/current", query: { file: uploaded.id } });
  } catch (cause) {
    uploadError.value = describeUploadError(cause, report.value.attachment_limits?.file_bytes);
  } finally {
    uploading.value = false;
    uploadProgress.value = null;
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
      <div class="metrics-strip glass-panel">
        <div v-for="n in 4" :key="n" class="metric-cell">
          <div class="skeleton-shimmer" style="width: 48%; height: 12px; margin-bottom: 10px"></div>
          <div class="skeleton-shimmer" style="width: 42%; height: 28px"></div>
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
      <!-- 第二层：克制一体化本周概览条（单行 4 列，告别 4 张臃肿重复大卡片） -->
      <section v-if="overview" class="metrics-strip glass-panel" data-stagger aria-label="本周团队统计">
        <div class="metric-cell metric-rate">
          <div class="metric-top">
            <span class="metric-label">本周提交率</span>
            <span class="metric-ratio num-font">{{ animSubmitted }}/{{ animTotal }}</span>
          </div>
          <div class="metric-row">
            <strong class="metric-val num-font">{{ animRate }}<small>%</small></strong>
            <div class="progress-track" role="progressbar" :aria-valuenow="submissionRate" aria-valuemin="0" aria-valuemax="100">
              <div class="progress-fill" :style="{ width: submissionRate + '%' }"></div>
            </div>
          </div>
        </div>

        <div class="metric-cell">
          <div class="metric-top">
            <span class="metric-label">团队成员</span>
            <Users :size="14" :stroke-width="1.8" class="metric-ico" />
          </div>
          <strong class="metric-val num-font">{{ animTotal }}<small>人</small></strong>
        </div>

        <div class="metric-cell">
          <div class="metric-top">
            <span class="metric-label">已提交</span>
            <CheckCircle2 :size="14" :stroke-width="1.8" class="metric-ico good" />
          </div>
          <strong class="metric-val num-font accent">{{ animSubmitted }}<small>人</small></strong>
        </div>

        <div class="metric-cell">
          <div class="metric-top">
            <span class="metric-label">待提交</span>
            <AlertCircle :size="14" :stroke-width="1.8" class="metric-ico" :class="missingCount ? 'waiting' : 'good'" />
          </div>
          <strong class="metric-val num-font" :class="{ amber: missingCount > 0 }">{{ animMissing }}<small>人</small></strong>
        </div>
      </section>

      <!-- 第三层：不对称双列工作区（全员共享成员提交情况 + 个人提交与快捷工具） -->
      <div class="workspace-grid">
        <div class="main-stack">
          <!-- 左侧主栏：全员可见本周成员提交情况 -->
          <section v-if="overview && period" class="surface-card glass-panel" data-stagger aria-labelledby="team-title">
            <header class="card-head">
              <h2 id="team-title">成员提交情况</h2>
              <router-link class="link-button" to="/team-reports">
                全部团队周报 <ArrowRight :size="14" :stroke-width="1.9" />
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
              <router-link v-if="user.isAdmin && overview.missing.length" class="link-button" to="/reminders">
                <Mail :size="14" :stroke-width="1.85" /> 邮箱提醒
              </router-link>
            </div>

            <div class="team-row column-head" :class="{ 'member-view': !user.isAdmin }" aria-hidden="true">
              <span>成员</span><span>周报文件</span><span>AI 解析</span><span v-if="user.isAdmin">组会</span>
            </div>

            <div class="team-list" v-auto-animate>
              <template v-if="filter !== 'missing'">
                <article v-for="row in overview.submitted" :key="row.id" class="team-row" :class="{ 'member-view': !user.isAdmin }">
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
                  <div v-if="user.isAdmin" class="row-actions">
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
                <article v-for="member in overview.missing" :key="member.id" class="team-row missing-row" :class="{ 'member-view': !user.isAdmin }">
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

          <!-- 普通成员额外展示个人近期提交 -->
          <section v-if="!user.isAdmin && previous.length" class="surface-card glass-panel" data-stagger aria-labelledby="history-title">
            <header class="card-head">
              <h2 id="history-title">我的往期提交</h2>
              <router-link class="link-button" to="/reports">
                全部历史 <ArrowRight :size="14" :stroke-width="1.9" />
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
          </section>
        </div>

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
                  <strong>{{ uploading ? '正在上传文件…' : report.attachment_count ? '继续添加附件' : '拖放或选择周报文件' }}</strong>
                  <small>Word · Excel · PPT · PDF · MD</small>
                </span>
              </button>
              <UploadProgressCard v-if="uploadProgress" :progress="uploadProgress" class="dash-progress" />
              <el-alert
                v-if="uploadError"
                type="error"
                show-icon
                class="dash-upload-error"
                :title="'上传失败：' + uploadError"
                @close="uploadError = ''"
              />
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

          <!-- 第四层：精简工作流快捷入口 -->
          <section class="surface-card quick-links glass-panel" data-stagger aria-label="快捷入口">
            <header class="card-head compact-head">
              <h2>快捷入口</h2>
            </header>
            <div class="quick-grid">
              <router-link
                class="quick-item"
                :to="period ? { path: '/analysis', query: { period: period.id } } : '/analysis'"
              >
                <span class="soft-icon"><Sparkles :size="15" :stroke-width="1.8" /></span>
                <strong class="quick-label">AI 周报解析</strong>
                <ArrowRight :size="14" class="row-arrow" />
              </router-link>
              <router-link class="quick-item" to="/achievements">
                <span class="soft-icon blue"><FolderGit2 :size="15" :stroke-width="1.8" /></span>
                <strong class="quick-label">团队成果</strong>
                <ArrowRight :size="14" class="row-arrow" />
              </router-link>
              <router-link class="quick-item" to="/knowledge">
                <span class="soft-icon"><BookOpen :size="15" :stroke-width="1.8" /></span>
                <strong class="quick-label">组内知识库</strong>
                <ArrowRight :size="14" class="row-arrow" />
              </router-link>
              <router-link class="quick-item" :to="user.isAdmin ? '/admin/progress' : '/private-plans'">
                <span class="soft-icon amber"><Calendar :size="15" :stroke-width="1.8" /></span>
                <strong class="quick-label">{{ user.isAdmin ? '成员进度表' : '个人计划' }}</strong>
                <ArrowRight :size="14" class="row-arrow" />
              </router-link>
            </div>
          </section>
        </aside>
      </div>
    </template>

    <ReportOriginalDrawer
      :row="openRow"
      :admin="user.isAdmin"
      :team="!user.isAdmin"
      @close="openRow = undefined"
    />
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

/* ── 第二层 一体化本周概览条（紧凑、克制、不占满首屏） ── */
.metrics-strip {
  display: grid;
  grid-template-columns: 1.55fr repeat(3, minmax(0, 1fr));
  border: 1px solid var(--glass-edge);
  border-radius: var(--radius-lg);
  overflow: hidden;
}
.metric-cell {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
  padding: 15px 20px;
}
.metric-cell + .metric-cell {
  border-left: 1px solid var(--line);
}
.metric-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.metric-label {
  color: var(--muted);
  font-size: 12.5px;
  font-weight: 500;
}
.metric-ratio {
  font-size: 12px;
  font-weight: 600;
  color: var(--teal);
  background: var(--soft);
  padding: 1px 8px;
  border-radius: var(--radius-pill);
}
.metric-ico { color: var(--muted-subtle); flex: none; }
.metric-ico.good { color: var(--teal); }
.metric-ico.waiting { color: var(--amber); }

.metric-row {
  display: flex;
  align-items: center;
  gap: 14px;
}
.metric-val {
  font-size: clamp(24px, 2vw, 30px);
  font-weight: 700;
  line-height: 1.05;
  letter-spacing: -0.025em;
  color: var(--ink);
  white-space: nowrap;
}
.metric-val small {
  font-family: var(--font-sans);
  font-size: 12.5px;
  font-weight: 500;
  color: var(--muted);
  margin-left: 3px;
}
.metric-val.accent { color: var(--teal); }
.metric-val.amber { color: var(--amber); }

.progress-track {
  flex: 1;
  min-width: 60px;
  height: 6px;
  border-radius: var(--radius-pill);
  background: rgb(20 48 36 / 9%);
  overflow: hidden;
}
.progress-fill {
  height: 100%;
  border-radius: var(--radius-pill);
  background: linear-gradient(90deg, var(--teal) 0%, #2f8b68 100%);
  transition: width 820ms var(--ease-out);
}

/* ── 第三层不对称双列工作区（1280px 起稳稳呈现优雅双列） ── */
.workspace-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 308px;
  gap: var(--space-4);
  align-items: start;
}
.side-stack,
.main-stack {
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

/* 成员表格行（姓名列加宽防 4-5 字中文折行） */
.team-row {
  display: grid;
  grid-template-columns: minmax(144px, 1.25fr) minmax(140px, 2.15fr) minmax(88px, 0.85fr) minmax(54px, 0.45fr);
  column-gap: 12px;
  align-items: center;
  padding: 12px 10px;
  border-top: 1px solid var(--line);
  min-width: 0;
  border-radius: 0;
  transition: background-color var(--dur-hover) var(--ease-out);
}
.team-row.member-view {
  grid-template-columns: minmax(144px, 1.25fr) minmax(150px, 2.35fr) minmax(88px, 0.85fr);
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
.dash-progress { margin-bottom: 12px; }
.dash-upload-error { margin-bottom: 12px; border-radius: 10px; }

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
.quick-links { padding-bottom: 12px; }
.quick-grid { display: grid; gap: 4px; }
.quick-item {
  display: flex;
  align-items: center;
  gap: 11px;
  padding: 8px 9px;
  border-radius: 10px;
  border: 1px solid transparent;
  text-decoration: none;
  color: var(--ink);
  transition:
    background-color var(--dur-hover) var(--ease-out),
    border-color var(--dur-hover) var(--ease-out),
    transform var(--dur-hover) var(--ease-out);
}
.quick-item .soft-icon { width: 32px; height: 32px; border-radius: 9px; }
.quick-item:hover {
  background: rgb(255 255 255 / 72%);
  border-color: var(--line);
  transform: translateX(2px);
}
.quick-label { flex: 1; min-width: 0; font-size: 13.5px; font-weight: 500; color: var(--ink); }
.row-arrow {
  flex: none;
  color: var(--muted-subtle);
  transition: transform var(--dur-hover) var(--ease-out), color var(--dur-hover) var(--ease-out);
}
.quick-item:hover .row-arrow { transform: translateX(3px); color: var(--teal); }

/* ── 容器响应式 ── */
@container (max-width: 820px) {
  .metrics-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .metric-cell:nth-child(3) { border-left: 0; }
  .metric-cell:nth-child(n + 3) { border-top: 1px solid var(--line); }
  .workspace-grid { grid-template-columns: 1fr; }
}
@container (max-width: 560px) {
  .metrics-strip { grid-template-columns: 1fr; }
  .metric-cell + .metric-cell { border-left: 0; border-top: 1px solid var(--line); }
  .period-chip + .period-chip { padding-left: 0; border-left: 0; }
  .team-row,
  .team-row.member-view { grid-template-columns: minmax(0, 1fr) auto; gap: 8px 12px; padding: 14px 4px; }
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

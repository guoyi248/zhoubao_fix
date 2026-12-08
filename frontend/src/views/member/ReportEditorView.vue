<script setup lang="ts">
import { ref, watch, onUnmounted, computed } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import { FileText, UploadCloud } from "lucide-vue-next";
import ProgressSummary from "@/components/report/ProgressSummary.vue";
import PresentationDocument from "@/components/report/PresentationDocument.vue";
import UploadProgressCard from "@/components/report/UploadProgressCard.vue";
import { weekRange } from "@/utils/week";
import api from "@/utils/api";
import {
  describeUploadError,
  reportFileAccept,
  sendReportFile,
  validateReportFile,
  type ReportAttachment as AttInfo,
  type UploadProgress,
} from "@/utils/reportUpload";

const router = useRouter();
const route = useRoute();
let requestedFile = typeof route.query.file === "string" ? route.query.file : "";
const report = ref<any>(null);
const attachments = ref<AttInfo[]>([]);
const loading = ref(true);
const busy = ref(false);
const submitting = ref(false);
const replacementInput = ref<HTMLInputElement>();
const replacementId = ref("");
const error = ref("");
const uploadError = ref("");
const uploadProgress = ref<UploadProgress | null>(null);
const selectedId = ref("");
const previewAttId = ref("");
const previewHidden = ref(false);
const pending = new Set(["uploading", "quarantined", "scanning", "compatibility_check", "converting"]);
const weekLabel = computed(() => report.value ? `第 ${report.value.period.iso_week} 周` : "");
const isEditable = computed(() => ["draft", "resubmitted"].includes(report.value?.status));
const available = computed(() => attachments.value.filter(a => a.preview_status?.available));
const submittedId = computed(() => report.value?.revisions?.[0]?.confirmed_pdf_attachment_id);
const displayedFile = computed(() => previewHidden.value ? null : previewAttId.value || (
  !isEditable.value && available.value.some(a => a.id === submittedId.value) ? submittedId.value : null
));
const hasText = computed(() => Object.values(report.value?.draft_content_json || {}).some(value =>
  (Array.isArray(value) ? value : [value]).some(line => typeof line === "string" && line.trim())));
const atLimit = computed(() => !!report.value?.attachment_limits && attachments.value.length >= report.value.attachment_limits.count);
const selectedFile = computed(() => available.value.find(a => a.id === selectedId.value));
const processing = computed(() => attachments.value.some(a => pending.has(a.status)));
const rejected = computed(() => attachments.value.some(a => a.status === "rejected"));
const canSubmit = computed(() => !processing.value && !rejected.value && (!!selectedFile.value || hasText.value));
const submitHint = computed(() => {
  if (rejected.value) return "请移除未通过安全检查的附件";
  if (processing.value) return "正在处理附件，完成后可提交";
  if (selectedFile.value) return "提交文件 · " + (selectedFile.value.uploaded_filename || selectedFile.value.original_filename);
  if (hasText.value) return "将提交已填写的正文";
  return attachments.value.length ? "附件尚无可用预览，请重新生成或替换" : "上传一份文件即可开始";
});
let timer: ReturnType<typeof setTimeout> | undefined;
let generation = 0;
let active = true;
let reportRequest = 0;

function stopPolling() {
  clearTimeout(timer);
  generation++;
}

async function loadAttachments() {
  stopPolling();
  const request = generation;
  try {
    const { data } = await api.get<AttInfo[]>(`/me/reports/${report.value.id}/attachments`);
    if (!active || request !== generation) return;
    attachments.value = data;
    if (!available.value.some(a => a.id === selectedId.value)) {
      selectedId.value = (available.value.find(a => a.id === submittedId.value)
        || available.value.find(a => a.status === "user_confirmed") || available.value[0])?.id || "";
    }
    if (!available.value.some(a => a.id === previewAttId.value)) previewAttId.value = "";
    if (requestedFile && available.value.some(a => a.id === requestedFile)) {
      selectedId.value = requestedFile;
      previewHidden.value = false;
      previewAttId.value = requestedFile;
      requestedFile = "";
    }
  } catch (e: any) {
    if (active && request === generation) ElMessage.error(e.message || "附件列表加载失败");
  }
  if (active && request === generation && attachments.value.some(a => pending.has(a.status))) {
    timer = setTimeout(loadAttachments, 3000);
  }
}

function togglePreview(id: string) {
  previewHidden.value = displayedFile.value === id;
  previewAttId.value = previewHidden.value ? "" : id;
}

async function loadReport() {
  const request = ++reportRequest;
  stopPolling();
  report.value = null;
  attachments.value = [];
  selectedId.value = "";
  previewAttId.value = "";
  previewHidden.value = false;
  uploadError.value = "";
  uploadProgress.value = null;
  loading.value = true;
  error.value = "";
  try {
    const reportId = typeof route.query.report === "string" ? route.query.report : "";
    const { data } = await api.get(reportId ? `/me/reports/${reportId}` : "/me/reports/current", {
      params: reportId ? undefined : { week: route.query.week === "previous" ? "previous" : "current" },
    });
    if (!active || request !== reportRequest) return;
    report.value = data;
    await loadAttachments();
  } catch (e: any) { if (active && request === reportRequest) error.value = e.message || "周报加载失败"; }
  finally { if (active && request === reportRequest) loading.value = false; }
}
watch(() => route.fullPath, loadReport, { immediate: true });
onUnmounted(() => { active = false; stopPolling(); });

async function changeFiles(action: () => Promise<void>, isUpload = false) {
  if (busy.value || !report.value) return;
  busy.value = true;
  if (isUpload) uploadError.value = "";
  stopPolling();
  try {
    await action();
  } catch (e: any) {
    if (e !== "cancel" && e !== "close") {
      const reason = isUpload
        ? describeUploadError(e, report.value?.attachment_limits?.file_bytes)
        : (e.message || "操作失败");
      if (isUpload) uploadError.value = reason;
      ElMessage.error(reason);
    }
  } finally {
    uploadProgress.value = null;
    if (active) await loadAttachments();
    busy.value = false;
  }
}

async function sendFile(url: string, file: File) {
  const preCheck = validateReportFile(file, report.value?.attachment_limits?.file_bytes);
  if (preCheck) {
    throw new Error(preCheck);
  }
  const data = await sendReportFile(url, file, (progress) => {
    uploadProgress.value = progress;
  });
  if (data.preview_status?.available) selectedId.value = data.id;
  return data;
}

function handleUpload(file: { raw?: File }) {
  const raw = file.raw;
  if (!raw) return;
  return changeFiles(async () => {
    const data = await sendFile(`/me/reports/${report.value.id}/attachments`, raw);
    requestedFile = data.id;
    const displayName = data.uploaded_filename || data.original_filename;
    if (data.status === "failed") {
      uploadError.value = `${displayName} 原件已保存，但在线预览生成失败，请点击「重试预览」或导出为 PDF 后重新上传。`;
      ElMessage.warning("原件已上传，但在线预览生成失败");
    } else if (data.status === "rejected") {
      uploadError.value = `${displayName} 未通过安全扫描，请移除后更换安全文件。`;
      ElMessage.error("文件未通过安全扫描");
    } else {
      ElMessage.success(`${displayName} 上传成功`);
    }
  }, true);
}

function removeAttachment(att: AttInfo) {
  return changeFiles(async () => { await api.delete(`/attachments/${att.id}/delete`); });
}

function retryPreview(att: AttInfo) {
  return changeFiles(async () => {
    await api.post(`/attachments/${att.id}/retry`);
    selectedId.value = att.id;
    ElMessage.success("预览已生成");
  });
}

function replaceAttachment(att: AttInfo, file: File) {
  return changeFiles(async () => {
    const preCheck = validateReportFile(file, report.value?.attachment_limits?.file_bytes);
    if (preCheck) throw new Error(preCheck);
    await ElMessageBox.confirm(`用“${file.name}”替换这个附件？`, "确认替换", { type: "warning" });
    const replacement = await sendFile(`/attachments/${att.id}/replace`, file);
    requestedFile = replacement.id;
    ElMessage.success("附件已替换");
  }, true);
}

function chooseReplacement(att: AttInfo) {
  replacementId.value = att.id;
  replacementInput.value?.click();
}

function onReplacement(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  const target = attachments.value.find(att => att.id === replacementId.value);
  if (target && file) void replaceAttachment(target, file);
  input.value = "";
}

function handleSubmit() {
  if (!canSubmit.value) return;
  return changeFiles(async () => {
    await ElMessageBox.confirm(selectedFile.value
      ? "本次提交使用“" + (selectedFile.value.uploaded_filename || selectedFile.value.original_filename) + "”。"
      : "本次提交使用已填写的正文。", `提交${weekLabel.value}周报`, { confirmButtonText: "提交", cancelButtonText: "返回" });
    submitting.value = true;
    try {
      await api.post(`/me/reports/${report.value.id}/submit`, { confirmed_pdf_attachment_id: selectedId.value || null });
      ElMessage.success("周报已提交");
      await router.push("/");
    } finally { submitting.value = false; }
  });
}

function correctReport() {
  return changeFiles(async () => {
    await ElMessageBox.confirm("要重新编辑这份周报吗？再次提交后将生成一个新版本。", "更正周报");
    const { data } = await api.post(`/me/reports/${report.value.id}/resubmit`, {});
    report.value.status = data.status;
  });
}

function limitSize(bytes: number) {
  if (bytes >= 1048576 && bytes % 1048576 === 0) return (bytes / 1048576) + " MB";
  if (bytes >= 1024 && bytes % 1024 === 0) return (bytes / 1024) + " KB";
  return bytes.toLocaleString() + " B";
}
function formatSize(b: number) { if (!b) return ""; return b < 1024 ? `${b}B` : b < 1048576 ? `${(b/1024).toFixed(1)}KB` : `${(b/1048576).toFixed(1)}MB`; }
const sl: Record<string,string> = { quarantined:"等待扫描",scanning:"扫描中",rejected:"已拒绝",stored:"已存储",compatibility_check:"检测中",converting:"转PDF中",preview_ready:"可预览",preview_warning:"可预览(警告)",user_confirmed:"已确认",ready:"就绪",ready_with_warning:"就绪(警告)",failed:"失败" };
const sc: Record<string,string> = { quarantined:"info",scanning:"warning",rejected:"danger",stored:"success",preview_ready:"",preview_warning:"warning",user_confirmed:"success",ready:"success",failed:"danger",converting:"warning" };
</script>

<template>
  <div class="editor" v-loading="loading" :aria-busy="loading">
    <el-alert v-if="error" type="error" :closable="false">
      <template #title>{{ error }} <button class="link-button" @click="loadReport">重试</button></template>
    </el-alert>
    <template v-if="report">
      <header class="editor-header glass-heading">
        <div>
          <h1 class="page-title">{{ route.query.week==='previous' ? '上周周报' : route.query.report ? '历史周报' : '本周周报' }}</h1>
          <p class="page-sub">{{ report.period.iso_year }} 年{{ weekLabel }} · {{ weekRange(report.period) }}</p>
        </div>
        <div class="action-row">
          <router-link v-if="!busy && !submitting" class="link-button" :to="route.query.week==='previous' || route.query.report ? '/reports/current' : '/reports/current?week=previous'">{{ route.query.week==='previous' || route.query.report ? '返回本周' : '补交上周周报' }}</router-link>
          <span class="pill" :class="isEditable ? 'waiting' : 'good'">{{ report.status === 'archived' ? '已归档' : report.status === 'resubmitted' ? '更正中' : isEditable ? '待提交' : '已提交' }}</span>
          <el-button v-if="report.status === 'submitted'" :disabled="busy" @click="correctReport">更正周报</el-button>
        </div>
      </header>

      <section v-if="isEditable || attachments.length" class="panel files-panel">
        <header class="panel-head">
          <div>
            <h2>周报附件<span v-if="attachments.length" class="file-count">{{ attachments.length }}</span></h2>
            <p v-if="isEditable && report.attachment_limits" class="limits-inline">
              支持 Word、Excel、PPT、PDF、TXT、Markdown · 单文件 ≤ {{ limitSize(report.attachment_limits.file_bytes) }} · 最多 {{ report.attachment_limits.count }} 个（合计 ≤ {{ limitSize(report.attachment_limits.total_bytes) }}）
            </p>
          </div>
        </header>
        <el-upload v-if="isEditable && !atLimit" drag :auto-upload="false" :show-file-list="false" :on-change="handleUpload" :disabled="busy" :accept="reportFileAccept">
          <span class="upload-glyph"><UploadCloud :size="20" :stroke-width="1.8" /></span>
          <span class="upload-copy"><strong>{{ uploadProgress ? '正在上传文件…' : attachments.length ? '添加附件' : '选择周报文件' }}</strong><span>或拖放文件到这里</span></span>
        </el-upload>
        <p v-else-if="isEditable && atLimit" class="muted">附件数量已达上限，可替换已有文件。</p>
        <UploadProgressCard v-if="uploadProgress" :progress="uploadProgress" class="editor-progress" />
        <el-alert
          v-if="uploadError"
          type="error"
          show-icon
          class="upload-fail-alert"
          :title="'上传失败：' + uploadError"
          @close="uploadError = ''"
        />
        <input ref="replacementInput" type="file" hidden :accept="reportFileAccept" @change="onReplacement" />
        <div v-auto-animate class="file-list">
          <article v-for="att in attachments" :key="att.id" class="att-row">
            <div class="att-info">
              <span class="soft-icon" aria-hidden="true"><FileText :size="17" :stroke-width="1.75" /></span>
              <div class="file-meta">
                <strong>{{ att.uploaded_filename || att.original_filename }}</strong>
                <small>{{ formatSize(att.file_size_bytes) }}</small>
              </div>
              <el-tag :type="sc[att.status] as any || 'info'" size="small">{{ sl[att.status] || att.status }}</el-tag>
            </div>
            <p v-if="att.status === 'failed' && /\.docx?$/i.test(att.original_filename)" class="preview-help">Word 原件已保存，可重试预览或改传 Word 导出的 PDF。</p>
            <div class="att-actions">
              <button v-if="att.preview_status?.available" type="button" class="link-button" :aria-expanded="displayedFile === att.id"
                @click="togglePreview(att.id)">{{ displayedFile === att.id ? '收起预览' : '预览' }}</button>
              <button v-if="isEditable && !att.preview_status?.available && ['stored','failed'].includes(att.status)" class="link-button" :disabled="busy" @click="retryPreview(att)">重试预览</button>
              <a v-if="!['uploading','quarantined','scanning','rejected'].includes(att.status)" class="link-button" :href="`/api/v1/attachments/${att.id}/download`">下载</a>
              <button v-if="isEditable" class="link-button" :disabled="busy" @click="chooseReplacement(att)">替换</button>
              <button v-if="isEditable" class="link-button danger" :disabled="busy" @click="removeAttachment(att)">删除</button>
              <el-radio v-if="isEditable && available.length > 1 && att.preview_status?.available" v-model="selectedId" :value="att.id" :disabled="busy">设为主文件</el-radio>
            </div>
          </article>
        </div>
      </section>

      <section v-if="displayedFile || hasText" class="panel preview-panel">
        <header class="panel-head preview-header">
          <h2>{{ displayedFile ? '文件预览' : '周报正文' }}</h2>
          <a v-if="displayedFile" class="link-button" :href="`/api/v1/attachments/${displayedFile}/preview-content`" target="_blank" rel="noopener">打开原 PDF</a>
        </header>
        <PresentationDocument :attachment-id="displayedFile" :content="report.draft_content_json || {}" :author="report.owner_name" />
      </section>
      <ProgressSummary v-if="report.current_revision_id && !isEditable" :revision-id="report.current_revision_id" />
      <footer v-if="isEditable" class="submit-bar glass-panel">
        <span>{{ submitHint }}</span>
        <el-button type="primary" :loading="submitting" :disabled="busy || !canSubmit" @click="handleSubmit">提交周报</el-button>
      </footer>
    </template>
  </div>
</template>

<style scoped>
.editor { display:grid; gap:20px; min-width:0; min-height:160px; align-content:start; }
.editor-header { display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:12px; }
.files-panel .panel-head, .preview-header { margin-bottom:12px; }
.file-count { margin-left: 7px; font-size: 13px; color: var(--muted); font-weight: 500; }
.limits-inline { margin-top: 4px; font-size: 12.5px; color: var(--muted); line-height: 1.5; }
.editor :deep(.el-upload) { width: 100%; }
.editor :deep(.el-upload-dragger) {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 14px;
  background: var(--glass-inset);
  border: 1.5px dashed rgb(26 94 69 / 34%);
  border-radius: 14px;
  padding: 24px 16px;
  transition: border-color var(--dur-hover) var(--ease-out), background-color var(--dur-hover) var(--ease-out), box-shadow var(--dur-hover) var(--ease-out);
}
.editor :deep(.el-upload-dragger:hover), .editor :deep(.el-upload-dragger.is-dragover) {
  border-color: var(--teal);
  background: rgb(255 255 255 / 86%);
  box-shadow: 0 8px 22px -12px rgb(26 94 69 / 28%);
}
.upload-glyph { display: grid; place-items: center; background: var(--soft); border-radius: 11px; width: 42px; height: 42px; color: var(--teal); font-size: 21px; }
.upload-copy { display: grid; gap: 4px; text-align: left; }
.upload-copy strong { color: var(--ink); font-size: 15px; font-weight: 600; }
.upload-copy > span, .file-meta small { color: var(--muted); font-size: 12.5px; }
.editor-progress { margin-top: 12px; }
.upload-fail-alert { margin-top: 12px; border-radius: 10px; }
.att-row { border-top: 1px solid var(--line); padding: 15px 6px; border-radius: var(--radius-md); transition: background-color var(--dur-hover) var(--ease-out); }
.att-row:hover { background: rgb(255 255 255 / 54%); }
.att-row:first-child { margin-top: 12px; }
.att-row:last-child { padding-bottom: 6px; }
.att-info { display: flex; align-items: center; gap: 11px; }
.file-meta { flex: 1; min-width: 0; }
.file-meta strong { overflow-wrap: anywhere; font-size: 14.5px; font-weight: 600; }
.file-meta small { display: block; margin-top: 3px; font-family: var(--font-num); font-variant-numeric: tabular-nums; }
.att-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 16px; margin: 7px 0 0 49px; }
.att-actions button:disabled { opacity: 0.55; }
.att-actions .danger { color: var(--danger); }
.att-actions .danger:hover { background: var(--danger-bg); color: var(--danger); }
.preview-help { margin: 7px 0; color: var(--muted); font-size: 13px; }
.preview-header { flex-wrap: wrap; }
.submit-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 14px 20px;
  position: sticky;
  bottom: 12px;
  z-index: 3;
  border: 1px solid var(--glass-edge);
  border-radius: 14px;
}
.submit-bar span { font-size:13px; color:var(--muted); overflow-wrap:anywhere; }
@media (max-width:550px) { .att-actions { margin-left:0; } .submit-bar { bottom:4px; } }
</style>

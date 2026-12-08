<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ArrowRight, FileText } from "lucide-vue-next";
import ReportDetail from "@/components/report/ReportDetail.vue";
import api from "@/utils/api";
import { dateText, reportStatus, type ReportRow } from "@/utils/week";

const route = useRoute();
const router = useRouter();
const reports = ref<ReportRow[]>([]);
const selected = ref("");
const loading = ref(true);
const error = ref("");

function readSelection() {
  const id = route.query.report;
  selected.value = typeof id === "string" && reports.value.some(row => row.id === id) ? id : "";
}

async function load() {
  loading.value = true;
  error.value = "";
  try {
    reports.value = (await api.get<ReportRow[]>("/me/reports/")).data;
    readSelection();
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : "周报读取失败";
  } finally {
    loading.value = false;
  }
}

function close() {
  selected.value = "";
  if (route.query.report) {
    const query = { ...route.query };
    delete query.report;
    void router.replace({ query });
  }
}

function weekName(row: ReportRow) {
  const [year, week] = row.period_label.split("-W");
  return year + " 年第 " + Number(week) + " 周";
}
watch(() => route.query.report, readSelection);
onMounted(load);
</script>

<template>
  <div class="my-reports" v-loading="loading" :aria-busy="loading">
    <header class="page-heading">
      <h1 class="page-title">历史周报</h1>
      <div class="action-row header-actions">
        <el-button size="small" @click="router.push('/reports/current?week=previous')">补交上周周报</el-button>
        <router-link class="link-button" to="/analysis">查看 AI 解析 <ArrowRight :size="14" :stroke-width="1.9" /></router-link>
      </div>
    </header>
    <el-alert v-if="error" type="error" :closable="false">
      <template #title>{{ error }} <button class="link-button" @click="load">重试</button></template>
    </el-alert>
    <section v-else class="panel history-list" aria-label="我的历史周报">
      <button v-for="row in reports" :key="row.id" class="history-item" @click="row.current_revision_id ? selected=row.id : router.push({path:'/reports/current',query:{report:row.id}})">
        <span class="soft-icon" aria-hidden="true"><FileText :size="17" :stroke-width="1.75" /></span>
        <span class="report-name">
          <strong>{{ row.published_filename || weekName(row) }}</strong>
          <small><template v-if="row.published_filename">{{ weekName(row) }} · </template>{{ dateText(row.submitted_at || row.updated_at, true) }} {{ row.submitted_at ? '提交' : '更新' }}</small>
        </span>
        <span class="pill" :class="{ good: row.status==='submitted' || row.status==='archived', waiting: row.status==='resubmitted' }">{{ reportStatus[row.status] }}</span>
        <ArrowRight :size="15" :stroke-width="1.8" class="open-icon" aria-hidden="true" />
      </button>
      <p v-if="!loading && !reports.length" class="empty-copy">暂无历史周报。<router-link to="/reports/current">提交本周周报</router-link></p>
    </section>
    <el-drawer :model-value="!!selected" title="周报详情" size="min(760px,100%)" @close="close">
      <ReportDetail v-if="selected" :report-id="selected" />
    </el-drawer>
  </div>
</template>

<style scoped>
.my-reports { min-width:0; min-height:150px; }
.header-actions { gap:14px; }
.history-list { padding: 8px clamp(14px, 2vw, 24px); }
.history-item {
  display: flex;
  align-items: center;
  gap: 13px;
  width: 100%;
  padding: 15px 10px;
  border: 0;
  border-radius: var(--radius-md);
  background: transparent;
  color: var(--ink);
  text-align: left;
  transition: background-color var(--dur-hover) var(--ease-out), transform var(--dur-press) var(--ease-out);
}
.history-item + .history-item { border-top: 1px solid var(--line); border-top-left-radius: 0; border-top-right-radius: 0; }
.history-item:hover, .history-item:focus-visible { background: rgb(255 255 255 / 66%); }
.history-item:hover strong { color: var(--teal); }
.history-item:hover .open-icon { color: var(--teal); transform: translateX(3px); }
.report-name { flex: 1; min-width: 0; }
.report-name strong, .report-name small { display: block; }
.report-name strong { font-size: 14.5px; font-weight: 600; overflow-wrap: anywhere; transition: color var(--dur-hover) var(--ease-out); }
.report-name small { margin-top: 4px; font-size: 12.5px; color: var(--muted); font-family: var(--font-num); font-variant-numeric: tabular-nums; }
.open-icon { color: var(--muted-subtle); transition: transform var(--dur-hover) var(--ease-out), color var(--dur-hover) var(--ease-out); }
@media (max-width:500px) { .history-item { gap:8px; } .open-icon { display:none; } }
</style>

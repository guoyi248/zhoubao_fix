<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ArrowRight } from "lucide-vue-next";
import api from "@/utils/api";
import { useUserStore } from "@/stores/user";
import ProgressSummary from "@/components/report/ProgressSummary.vue";
import { serviceLabel, analysisLabels as labels, type ServiceState } from "@/utils/weeklyServices";
import type { Overview } from "@/utils/week";

interface ModelService extends ServiceState { provider?: string; model?: string }
interface Choice { id: string; label: string }
interface Source { id: string; ownerId?: number; name: string; revision: string; status?: string }
const route = useRoute();
const router = useRouter();
const store = useUserStore();
const service = ref<ModelService>();
const choices = ref<Choice[]>([]);
const rows = ref<Source[]>([]);
const period = ref("");
const selected = ref("");
const error = ref("");
const loading = ref(false);
const current = computed(() => rows.value.find(row => row.revision === selected.value));
const canManageCurrent = computed(
  () => store.isAdmin || !current.value?.ownerId || current.value.ownerId === store.user?.id,
);
const active = computed(() => service.value?.enabled && service.value?.configured);
let generation = 0;
async function load() {
  const token = ++generation;
  const requested = typeof route.query.period === "string" ? route.query.period : "";
  const requestedRevision = typeof route.query.revision === "string" ? route.query.revision : "";
  loading.value = true;
  error.value = "";
  try {
    const endpoint = store.isAdmin ? "/admin/reports/overview" : "/me/reports/team/overview";
    const [{ data: state }, { data }] = await Promise.all([
      api.get<ModelService>("/reports/analysis-service"),
      api.get<Overview>(endpoint, { params: requested ? { period: requested } : {} }),
    ]);
    if (token !== generation) return;
    service.value = state;
    choices.value = data.periods.map(p => ({id:p.id, label:p.iso_year+" 年 · 第 "+p.iso_week+" 周"}));
    period.value = data.period.id;
    rows.value = data.submitted.flatMap(r => r.current_revision_id ? [{
      id:r.id, ownerId: (r as any).owner_id, name:r.owner_name, revision:r.current_revision_id, status:r.analysis_status,
    }] : []);
    selected.value = rows.value.find(r => r.revision===requestedRevision)?.revision
      || rows.value.find(r => r.ownerId === store.user?.id)?.revision
      || rows.value[0]?.revision || "";
  } catch (e: any) {
    if (token === generation) { error.value = e.message || "解析信息加载失败"; rows.value = []; }
  } finally { if (token === generation) loading.value = false; }
}
function choosePeriod(id: string) {
  void router.replace({ path: "/analysis", query: { period:id } });
}
function updateStatus(revision: string, status: string) {
  const row = rows.value.find(r => r.revision === revision);
  if (row) row.status = status;
}
watch(() => [route.query.period, route.query.revision], load);
onMounted(load);
</script>

<template>
  <div v-loading="loading" class="analysis">
    <header class="page-heading">
      <h1 class="page-title">AI 周报解析</h1>
      <el-select v-if="choices.length" :model-value="period" aria-label="选择解析周次" class="period-picker" @change="choosePeriod">
        <el-option v-for="p in choices" :key="p.id" :value="p.id" :label="p.label" />
      </el-select>
    </header>
    <el-alert v-if="error" type="error" :closable="false">
      <template #title>{{ error }} <button class="link-button" @click="load">重试</button></template>
    </el-alert>
    <template v-if="service">
      <div class="service-line glass-panel" :class="{inactive:!active}">
        <span class="service-name"><i aria-hidden="true"></i>{{ active ? '自动解析已启用' : '自动解析' + serviceLabel(service) }}</span>
        <span v-if="service.model" class="model-name">{{ service.provider === 'ollama' ? 'Ollama' : '在线模型' }} · {{ service.model }}</span>
        <span v-if="!active && !store.isAdmin" class="model-name">请联系管理员启用模型服务</span>
        <router-link v-if="service.setup" class="link-button config-link" :to="{path:'/admin/settings',query:{section:'model'}}">配置模型</router-link>
      </div>
      <section v-if="!error && current" class="analysis-panel glass-panel">
        <nav class="members" aria-label="选择成员总结">
          <h2>成员 <small>{{ rows.length }}</small></h2>
          <div class="member-list">
            <button v-for="r in rows" :key="r.revision" type="button" :class="{chosen:selected===r.revision}" :aria-pressed="selected===r.revision" @click="selected=r.revision">
              <strong>{{ r.name }}</strong><small>{{ labels[r.status || 'available'] || '等待生成' }}</small>
            </button>
          </div>
        </nav>
        <div class="result">
          <div class="mobile-selector">
            <label for="analysis-member">成员</label>
            <select id="analysis-member" v-model="selected"><option v-for="r in rows" :key="r.revision" :value="r.revision">{{ r.name }}</option></select>
          </div>
          <h2 class="selected-name">{{ current.name }}</h2>
          <ProgressSummary :revision-id="current.revision" :readonly="!canManageCurrent" @loaded="updateStatus" />
        </div>
      </section>
      <section v-else-if="!error" class="panel empty-result">
        <h2>这周还没有已提交的周报</h2>
        <router-link class="link-button" :to="{path:'/team-reports',query:{period}}">
          查看团队周报 <ArrowRight :size="14" :stroke-width="1.9" />
        </router-link>
      </section>
    </template>
  </div>
</template>

<style scoped>
.period-picker { max-width: 100%; width: 196px; }
.service-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 14px;
  margin-bottom: 18px;
  padding: 12px 18px;
  color: var(--muted);
  border: 1px solid var(--glass-edge);
  border-radius: var(--radius-md);
  font-size: 13px;
}
.service-line.inactive { background: var(--amber-bg); border-color: rgb(148 98 22 / 20%); }
.service-name { display: inline-flex; align-items: center; gap: 8px; color: var(--ink); font-weight: 600; }
.service-name i {
  position: relative;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--teal);
  box-shadow: 0 0 0 3px rgb(26 94 69 / 16%);
}
.inactive .service-name i { background: var(--amber); box-shadow: 0 0 0 3px rgb(148 98 22 / 16%); }
.model-name { min-width: 0; overflow-wrap: anywhere; font-family: var(--font-num); }
.config-link { margin-left: auto; }
.analysis-panel {
  display: grid;
  grid-template-columns: minmax(156px, 218px) minmax(0, 1fr);
  min-width: 0;
  overflow: hidden;
  border: 1px solid var(--glass-edge);
  border-radius: var(--radius-lg);
}
.analysis-panel.personal { grid-template-columns: 1fr; }
.members { min-width: 0; padding: 18px 12px; border-right: 1px solid var(--line); }
.members h2 { display: flex; align-items: baseline; gap: 7px; margin: 0 10px 14px; font-family: var(--font-serif); font-size: 15px; }
.members h2 small { color: var(--muted); font-family: var(--font-num); font-size: 12px; font-weight: 500; }
.member-list { display: grid; gap: 4px; }
.member-list button {
  display: grid;
  gap: 3px;
  width: 100%;
  border: 1px solid transparent;
  border-radius: 10px;
  padding: 10px 12px;
  text-align: left;
  background: transparent;
  color: var(--ink);
  overflow-wrap: anywhere;
  transition: background-color var(--dur-hover) var(--ease-out), border-color var(--dur-hover) var(--ease-out), transform var(--dur-press) var(--ease-out);
}
.member-list button:hover { background: rgb(255 255 255 / 66%); }
.member-list button.chosen {
  background: rgb(255 255 255 / 92%);
  border-color: rgb(26 94 69 / 18%);
  color: var(--teal-hover);
  box-shadow: 0 2px 8px -2px rgb(16 48 35 / 12%);
}
.member-list strong { font-size: 14px; font-weight: 600; }
.member-list small { color: var(--muted); font-size: 12px; }
.result { min-width: 0; padding: clamp(20px, 2.4vw, 32px); overflow-wrap: anywhere; }
.selected-name { margin: 0 0 18px; font-family: var(--font-serif); font-size: 22px; font-weight: 600; color: var(--ink); }
.result :deep(.summary-box) { padding: 0; background: transparent; border: 0; }
.result :deep(.summary-lead) { margin: 12px 0; }
.mobile-selector { display: none; }
.empty-result { text-align: center; padding: 40px 16px; }
.empty-result h2 { margin: 0 0 10px; font-size: 17px; }
@media (max-width: 720px) {
  .analysis-panel { display: block; }
  .members, .selected-name { display: none; }
  .mobile-selector { display: flex; align-items: center; gap: 10px; padding-bottom: 15px; margin-bottom: 15px; border-bottom: 1px solid var(--line); }
  .mobile-selector label { font-size: 13px; color: var(--muted); }
  .mobile-selector select { min-width: 0; max-width: 100%; flex: 1; border: 1px solid var(--line-strong); border-radius: 10px; background: var(--glass-field); color: var(--ink); padding: 8px 10px; }
}
@media (max-width: 420px) { .period-picker { width: 155px; } }
</style>

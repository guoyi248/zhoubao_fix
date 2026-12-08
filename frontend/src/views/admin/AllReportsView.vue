<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ArrowRight, Presentation } from "lucide-vue-next";
import { useUserStore } from "@/stores/user";
import api from "@/utils/api";
import ReportDetail from "@/components/report/ReportDetail.vue";
import { dateText, weekRange, type Overview } from "@/utils/week";
import { enterPresentationFullscreen } from "@/utils/presentation";

interface MeetingRecord { id: string; created_at: string; snapshot_count: number }
const route = useRoute();
const router = useRouter();
const userStore = useUserStore();
const overview = ref<Overview>();
const records = ref<MeetingRecord[]>([]);
const tab = ref("submitted");
const selected = ref("");
const error = ref("");
const historyError = ref("");
const loading = ref(false);
const refresh = ref(0);
const periodId = computed(() => overview.value?.period.id || "");
watch(() => [route.query.period, refresh.value] as const, async ([id], _, cleanup) => {
  const request = new AbortController();
  cleanup(() => request.abort());
  loading.value = true;
  error.value = "";
  historyError.value = "";
  overview.value = undefined;
  tab.value = "submitted";
  selected.value = "";
  records.value = [];
  try {
    const endpoint = userStore.isAdmin ? "/admin/reports/overview" : "/me/reports/team/overview";
    const { data } = await api.get<Overview>(endpoint, {
      params: typeof id === "string" ? { period:id } : {}, signal: request.signal,
    });
    if (request.signal.aborted) return;
    overview.value = data;
    loading.value = false;
    if (userStore.isAdmin) {
      const history = await api.get<MeetingRecord[]>("/admin/meetings/list", { params:{ period:data.period.id }, signal:request.signal });
      if (!request.signal.aborted) records.value = history.data;
    }
  } catch (e:any) {
    if (!request.signal.aborted) {
      if (overview.value) historyError.value = e.message || "组会记录加载失败";
      else error.value = e.message || "周报加载失败";
    }
  } finally { if (!request.signal.aborted) loading.value = false; }
}, { immediate: true });

function choosePeriod(id: string) { void router.replace({ path: route.path, query:{period:id} }); }
</script>

<template>
  <div class="team-reports" v-loading="loading">
    <header class="page-heading">
      <div>
        <h1 class="page-title">团队周报</h1>
        <p v-if="overview" class="page-sub num-font">{{ overview.period.iso_year }} 年第 {{ overview.period.iso_week }} 周 · {{ weekRange(overview.period) }}</p>
      </div>
      <div v-if="overview" class="report-actions">
        <el-select :model-value="periodId" class="period-picker" aria-label="选择周报周期" @change="choosePeriod">
          <el-option v-for="p in overview.periods" :key="p.id" :label="p.iso_year+' 年第 '+p.iso_week+' 周'" :value="p.id" />
        </el-select>
        <template v-if="userStore.isAdmin">
          <router-link v-if="overview.submitted.length" class="present-link" :to="{path:'/admin/presentation',query:{period:periodId}}" @click="enterPresentationFullscreen($event)">
            <Presentation :size="15" :stroke-width="1.85" /> 组会展示
          </router-link>
          <el-button v-else disabled><Presentation :size="15" :stroke-width="1.85" style="margin-right:6px" />组会展示</el-button>
        </template>
      </div>
    </header>
    <el-alert v-if="error" type="error" :closable="false">
      <template #title>{{ error }} <button class="link-button" @click="refresh++">重试</button></template>
    </el-alert>
    <section v-if="overview" class="panel report-list" aria-label="成员提交情况">
      <header class="list-head">
        <div class="seg-tabs" role="group" aria-label="提交状态">
          <button type="button" :class="{chosen:tab==='submitted'}" :aria-pressed="tab==='submitted'" @click="tab='submitted'">
            已提交 <b class="num-font">{{ overview.submitted.length }}</b>
          </button>
          <button v-if="overview.is_current" type="button" :class="{chosen:tab==='missing'}" :aria-pressed="tab==='missing'" @click="tab='missing'">
            待提交 <b class="num-font">{{ overview.missing.length }}</b>
          </button>
        </div>
        <router-link class="link-button" :to="{path:'/analysis',query:{period:periodId}}">AI 周进展 <ArrowRight :size="14" :stroke-width="1.9" /></router-link>
      </header>
      <template v-if="tab==='submitted'">
        <button v-for="r in overview.submitted" :key="r.id" class="data-row action report-row" :aria-label="'查看'+r.owner_name+'的周报'" @click="selected=r.id">
          <span class="avatar" aria-hidden="true">{{ Array.from(r.owner_name)[0] }}</span>
          <span class="report-info">
            <strong>{{ r.owner_name }}</strong>
            <small v-if="r.published_filename" class="filename">{{ r.published_filename }}</small>
          </span>
          <span class="row-end report-meta"><time :datetime="r.submitted_at || r.updated_at">{{ dateText(r.submitted_at || r.updated_at,true) }} {{ r.submitted_at ? '提交' : '更新' }}</time><ArrowRight :size="14" :stroke-width="1.9" class="meta-arrow" /></span>
        </button>
        <p v-if="!overview.submitted.length" class="empty-copy">这周还没有已提交的周报。</p>
      </template>
      <template v-else>
        <div v-for="m in overview.missing" :key="m.id" class="data-row"><span class="avatar quiet-avatar" aria-hidden="true">{{ Array.from(m.name)[0] }}</span><strong class="member-name">{{ m.name }}</strong><span class="row-end pill waiting">待提交</span></div>
        <p v-if="!overview.missing.length" class="empty-copy">本周已全员提交。</p>
        <router-link v-if="userStore.isAdmin && overview.missing.length" to="/reminders" class="link-button reminders-link">查看邮箱提醒 <ArrowRight :size="14" :stroke-width="1.9" /></router-link>
      </template>
    </section>
    <p v-if="userStore.isAdmin && historyError" role="alert" class="history-error glass-panel">{{ historyError }} <button class="link-button" @click="refresh++">重试</button></p>
    <details v-else-if="userStore.isAdmin && records.length" class="past glass-panel">
      <summary>组会记录 <small>{{ records.length }}</small></summary>
      <router-link v-for="m in records" :key="m.id" class="data-row action" :to="'/admin/meetings/'+m.id" @click="enterPresentationFullscreen($event)">
        <time :datetime="m.created_at">{{ dateText(m.created_at,true) }}</time> · {{ m.snapshot_count }} 份周报 <ArrowRight :size="14" :stroke-width="1.9" class="row-end" />
      </router-link>
    </details>
    <el-drawer :model-value="!!selected" title="成员周报" size="min(760px,100%)" @close="selected=''">
      <ReportDetail v-if="selected" :report-id="selected" :admin-view="userStore.isAdmin" :team-view="!userStore.isAdmin" />
    </el-drawer>
  </div>
</template>
<style scoped>
.report-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 9px; }
.period-picker { width: 184px; max-width: 100%; }
.present-link {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  min-height: 36px;
  padding: 7px 16px;
  border-radius: 10px;
  background: linear-gradient(180deg, #217052 0%, #18583f 100%);
  border: 1px solid #16523b;
  color: #fff;
  font-size: 14px;
  font-weight: 600;
  text-decoration: none;
  white-space: nowrap;
  box-shadow: inset 0 1px 0 rgb(255 255 255 / 20%), 0 3px 10px -2px rgb(20 78 55 / 34%);
  transition: transform var(--dur-press) var(--ease-out), box-shadow var(--dur-hover) var(--ease-out), background-color var(--dur-hover) var(--ease-out);
}
.present-link:hover {
  color: #fff;
  background: linear-gradient(180deg, #257c5b 0%, #1b6347 100%);
  box-shadow: inset 0 1px 0 rgb(255 255 255 / 24%), 0 6px 16px -3px rgb(20 78 55 / 42%);
}
.present-link:active { transform: scale(0.97); }
.report-list { padding-top: 16px; padding-bottom: 12px; }
.list-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding-bottom: 14px; border-bottom: 1px solid var(--line); }
.seg-tabs {
  display: inline-flex;
  gap: 4px;
  padding: 3px;
  border-radius: 10px;
  background: var(--glass-inset);
  border: 1px solid var(--line);
}
.seg-tabs button {
  background: transparent;
  border: 0;
  border-radius: 7px;
  color: var(--muted);
  padding: 6px 12px;
  font-size: 13px;
  font-weight: 500;
  transition: background-color var(--dur-hover) var(--ease-out), color var(--dur-hover) var(--ease-out), box-shadow var(--dur-hover) var(--ease-out);
}
.seg-tabs button:hover { color: var(--ink); }
.seg-tabs button.chosen {
  background: #ffffff;
  color: var(--teal);
  font-weight: 600;
  box-shadow: 0 1px 4px rgb(16 44 32 / 10%);
}
.seg-tabs b { margin-left: 3px; font-weight: 600; opacity: 0.85; }
.quiet-avatar { background: rgb(238 236 226 / 90%); color: #756b49; }
.report-row { padding: 14px 10px; }
.report-info { min-width: 0; }
.report-info strong,.member-name { overflow-wrap: anywhere; }
.filename { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.report-meta { display: flex; align-items: center; gap: 13px; flex-shrink: 0; color: var(--muted); font-size: 12.5px; }
.report-meta .meta-arrow { color: var(--teal); transition: transform var(--dur-hover) var(--ease-out); }
.report-row:hover .report-meta .meta-arrow { transform: translateX(3px); }
.reminders-link { margin: 8px 0 12px; }
.past,.history-error {
  margin-top: 18px;
  padding: 10px 18px;
  color: var(--muted);
  font-size: 13.5px;
  border: 1px solid var(--glass-edge);
  border-radius: var(--radius-lg);
}
.past summary { cursor: pointer; padding: 8px 0; font-family: var(--font-serif); font-weight: 600; color: var(--ink); }
.past summary small { margin-left: 6px; font-family: var(--font-num); color: var(--muted); font-weight: 500; }
.past a { text-decoration: none; }
@media(max-width: 640px) {
  .report-actions { width: 100%; }
  .period-picker { flex: 1; min-width: 124px; }
  .report-row { display: grid; grid-template-columns: auto minmax(0,1fr) auto; column-gap: 9px; }
  .report-meta { flex-direction: column; align-items: flex-end; gap: 4px; }
  .list-head { flex-wrap: wrap; gap: 3px 8px; }
}
</style>

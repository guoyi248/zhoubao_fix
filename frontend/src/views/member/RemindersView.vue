<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { ElMessage } from "element-plus";
import { Settings } from "lucide-vue-next";
import { useUserStore } from "@/stores/user";
import api from "@/utils/api";
import { serviceLabel, type ServiceState } from "@/utils/weeklyServices";
import type { Period } from "@/utils/week";

interface Member { id: number; name: string; email: string; sent_at: string | null; reminder_enabled: boolean; submitted: boolean }
interface MailState extends ServiceState {
  weekday: number; time: string; timezone: string; period: Period; email: string; submitted: boolean; sent_at: string | null;
  preview: { subject: string; body: string };
  team?: { members: Member[]; sent: { name: string; sent_at: string }[] };
}
const weekDays = ["周一","周二","周三","周四","周五","周六","周日"];
const service = ref<MailState>();
const store = useUserStore();
const email = ref("");
const tab = ref<"missing" | "sent">("missing");
const error = ref("");
const loading = ref(false);
const saving = ref(false);
const updating = ref<number[]>([]);
async function toggleMember(member: Member) {
  if (updating.value.includes(member.id)) return false;
  updating.value.push(member.id);
  try {
    await api.patch(`/admin/reports/reminders/${member.id}`, { enabled: !member.reminder_enabled });
    return true;
  } catch (e: any) { ElMessage.error(e.message || "提醒设置保存失败"); return false; }
  finally { updating.value = updating.value.filter(id => id !== member.id); }
}
const active = computed(() => service.value?.enabled && service.value?.configured);
const zone = computed(() => service.value?.timezone === "Asia/Shanghai" ? "北京时间" : service.value?.timezone);
function sentTime(value: string) {
  return new Intl.DateTimeFormat("zh-CN", { month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit",hourCycle:"h23",timeZone:service.value?.timezone }).format(new Date(value));
}
async function load() {
  loading.value = true;
  error.value = "";
  try {
    const { data } = await api.get<MailState>("/me/reports/reminders");
    service.value = data;
    email.value = data.email;
  } catch (e: any) { error.value = e.message || "提醒信息加载失败"; }
  finally { loading.value = false; }
}
async function save() {
  if (saving.value) return;
  saving.value = true;
  try {
    const { data } = await api.patch<MailState>("/me/reports/reminders", { email: email.value.trim() });
    service.value = data;
    email.value = data.email;
    ElMessage.success("提醒邮箱已保存");
  } catch (e: any) { ElMessage.error(e.message || "邮箱保存失败"); }
  finally { saving.value = false; }
}
onMounted(load);
</script>

<template>
  <div class="reminders" v-loading="loading">
    <header class="page-heading">
      <h1 class="page-title">邮箱提醒</h1>
      <router-link v-if="store.isAdmin" class="link-button" :to="{path:'/admin/settings',query:{section:'mail'}}">
        <Settings :size="14" :stroke-width="1.85" /> 发件配置
      </router-link>
    </header>
    <el-alert v-if="error" type="error" :closable="false">
      <template #title>{{ error }} <button class="link-button" @click="load">重试</button></template>
    </el-alert>
    <div v-if="service" class="stack">
      <div class="mail-grid">
        <section class="panel receiver">
          <h2><label for="my-reminder-email">我的收件邮箱</label></h2>
          <form class="mail-form" @submit.prevent="save">
            <input id="my-reminder-email" v-model="email" type="email" autocomplete="email" maxlength="254" placeholder="输入接收提醒的邮箱" />
            <el-button type="primary" native-type="submit" :loading="saving" :disabled="email.trim()===service.email">保存</el-button>
          </form>
          <p class="muted">本周周报：{{ service.submitted ? '已提交' : '待提交' }}<span v-if="service.sent_at"> · {{ sentTime(service.sent_at) }} 已提醒</span></p>
        </section>
        <section class="panel schedule">
          <header class="panel-head">
            <h2>提醒时间</h2>
            <span class="service-state" :class="{active}">{{ serviceLabel(service) }}</span>
          </header>
          <p class="schedule-time">每{{ weekDays[service.weekday-1] }} {{ service.time }}<small>{{ zone }}</small></p>
          <p class="muted">自动提醒未交成员</p>
        </section>
      </div>
      <section v-if="service.team" class="panel team">
        <header class="panel-head">
          <h2>团队提醒 <small>第 {{ service.period.iso_week }} 周</small></h2>
          <router-link to="/admin/members" class="link-button">管理邮箱</router-link>
        </header>
        <div class="tabline" aria-label="团队提醒记录">
          <button :aria-pressed="tab==='missing'" :class="{chosen:tab==='missing'}" @click="tab='missing'">成员设置 <b>{{ service.team.members.length }}</b></button>
          <button :aria-pressed="tab==='sent'" :class="{chosen:tab==='sent'}" @click="tab='sent'">已发提醒 <b>{{ service.team.sent.length }}</b></button>
        </div>
        <template v-if="tab==='missing'">
          <div v-for="m in service.team.members" :key="m.id" class="data-row">
            <span class="avatar" aria-hidden="true">{{ m.name.slice(-1) }}</span>
            <span class="person"><strong>{{ m.name }}</strong><small>{{ m.email || '未填邮箱' }}</small></span>
            <span class="row-end muted">{{ m.submitted ? '已交' : m.sent_at ? '已提醒' : '未交' }}</span>
            <el-switch v-model="m.reminder_enabled" :loading="updating.includes(m.id)" :before-change="()=>toggleMember(m)" :aria-label="m.name+'的定时提醒'" />
          </div>
          <p v-if="!service.team.members.length" class="empty-copy">暂无成员。</p>
        </template>
        <template v-else>
          <div v-for="(r,i) in service.team.sent" :key="i" class="data-row">
            <strong class="person">{{ r.name }}</strong><time class="row-end muted" :datetime="r.sent_at">{{ sentTime(r.sent_at) }}</time>
          </div>
          <p v-if="!service.team.sent.length" class="empty-copy">本周还没有发送记录。</p>
        </template>
      </section>
    </div>
  </div>
</template>

<style scoped>
.reminders h2 { font-family: var(--font-serif); font-size: 17px; font-weight: 600; }
.settings-link { display: inline-flex; align-items: center; gap: 7px; padding: 8px 14px; border: 1px solid var(--line); border-radius: 10px; color: var(--teal); background: var(--paper); text-decoration: none; font-size: 14px; font-weight: 600; }
.settings-link:hover { background: var(--soft); }
.mail-grid { display: grid; grid-template-columns: minmax(0, 1.35fr) minmax(260px, 0.95fr); gap: var(--space-5); align-items: start; }
.receiver { border-top: 3px solid var(--teal); }
.mail-form { display: flex; align-items: stretch; gap: 10px; margin: 18px 0 12px; }
.mail-form input {
  width: 0;
  min-width: 0;
  flex: 1;
  padding: 10px 13px;
  border: 1px solid var(--line-strong);
  border-radius: 10px;
  color: var(--ink);
  background: var(--glass-field);
  font-size: 14px;
  transition: border-color var(--dur-hover) var(--ease-out), box-shadow var(--dur-hover) var(--ease-out), background-color var(--dur-hover) var(--ease-out);
}
.mail-form input:focus {
  outline: none;
  background: #ffffff;
  border-color: var(--teal);
  box-shadow: 0 0 0 3.5px rgb(26 94 69 / 12%);
}
.mail-form .el-button { height: auto; min-height: 40px; }
.schedule .panel-head { margin-bottom: 14px; }
.schedule-time {
  display: flex;
  align-items: baseline;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 6px;
  font-family: var(--font-num);
  font-size: 26px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--ink);
}
.schedule-time small, .team h2 small { font-family: var(--font-sans); font-size: 12.5px; font-weight: 500; color: var(--muted); }
.team h2 small { margin-left: 8px; }
.service-state { display: inline-flex; align-items: center; gap: 6px; color: var(--muted); font-size: 12.5px; font-weight: 500; }
.service-state::before { content: ""; width: 7px; height: 7px; border-radius: 50%; background: var(--amber); }
.service-state.active::before { background: var(--teal); box-shadow: 0 0 0 3px rgb(26 94 69 / 16%); }
.mail-preview { border-top: 1px solid var(--line); margin-top: 15px; padding-top: 12px; font-size: 13px; }
.mail-preview summary { cursor: pointer; color: var(--teal); }
.mail-preview strong { display: block; margin: 12px 0 5px; }
.mail-preview p { white-space: pre-line; overflow-wrap: anywhere; color: var(--muted); line-height: 1.7; }
.person { min-width: 0; overflow-wrap: anywhere; }
.team .row-end { flex: none; }
@media (max-width: 900px) { .mail-grid { grid-template-columns: 1fr; gap: 14px; } }
@media (max-width: 450px) { .team .panel-head { flex-wrap: wrap; gap: 6px; } }
</style>

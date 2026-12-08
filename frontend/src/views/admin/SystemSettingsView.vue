<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import api from "@/utils/api";
import AttachmentLimitsForm from "./AttachmentLimitsForm.vue";
import AppearanceSettingsForm from "./AppearanceSettingsForm.vue";
import GitHubSettingsForm from "./GitHubSettingsForm.vue";

type Section = "model" | "mail";
type Provider = "openai_compatible" | "ollama" | "glm";
interface Service {
  enabled: boolean; version: number; source: "environment" | "database"; has_secret: boolean;
}
interface Model extends Service {
  provider: Provider; base_url: string; model: string; thinking: boolean;
}
interface Mail extends Service {
  weekday: number; time: string; site_url: string; host: string; port: number;
  username: string; from_email: string; use_tls: boolean; use_ssl: boolean;
  subject_template: string; body_template: string;
}
const templateVars = [
  { token: "{name}", label: "姓名" },
  { token: "{year}", label: "年份" },
  { token: "{week}", label: "周数" },
  { token: "{deadline}", label: "截止时间" },
  { token: "{link}", label: "提交链接" },
];
const bodyInput = ref<HTMLTextAreaElement>();
function insertToken(token: string) {
  if (!draft.value) return;
  const el = bodyInput.value;
  const current = draft.value.mail.body_template || "";
  if (el && typeof el.selectionStart === "number") {
    const start = el.selectionStart;
    const end = el.selectionEnd;
    draft.value.mail.body_template = current.slice(0, start) + token + current.slice(end);
    requestAnimationFrame(() => {
      if (!el.isConnected) return;
      el.focus();
      el.setSelectionRange(start + token.length, start + token.length);
    });
  } else {
    draft.value.mail.body_template = current + token;
  }
}
interface Services { model: Model; mail: Mail }

const onlineVendors = [
  { id: "glm", label: "GLM（智谱）", provider: "glm" as Provider, base_url: "https://open.bigmodel.cn/api/paas/v4", models: ["glm-4.7-flash", "glm-4.7"] },
  { id: "deepseek", label: "DeepSeek", provider: "openai_compatible" as Provider, base_url: "https://api.deepseek.com", models: ["deepseek-flash", "deepseek-v4-pro"] },
];
const onlineVendor = ref("custom");
const modelNames = computed(() => draft.value?.model.provider === "ollama" ? [] : onlineVendors.find(item => item.id === onlineVendor.value)?.models || []);
function identifyVendor(model: Model) {
  const address = model.base_url.replace(/\/+$/, "");
  return onlineVendors.find(item => item.base_url === address || (item.id === "deepseek" && address === item.base_url + "/v1"))?.id || "custom";
}

const path = "/admin/config/integrations";
const route = useRoute();
const router = useRouter();
const section = computed<Section>(() => route.query.section === "mail" ? "mail" : "model");
const original = ref<Services>();
const draft = ref<Services>();
const newSecrets = ref({model:"", mail:""});
const clearSecrets = ref({model:false, mail:false});
const issues = ref({model:"", mail:""});
const loading = ref(false);
const saving = ref(false);
const loadError = ref("");
const week = ["星期一","星期二","星期三","星期四","星期五","星期六","星期日"];
const showLimits = computed(() => route.query.section === "attachments");
const showAppearance = computed(() => route.query.section === "appearance");
const showGitHub = computed(() => route.query.section === "github");
const showIntegration = computed(() => !showLimits.value && !showAppearance.value && !showGitHub.value);
const active = computed(() => draft.value?.[section.value]);
function chooseOnlineVendor(id: string) {
  if (!draft.value) return;
  onlineVendor.value = id;
  const preset = onlineVendors.find(item => item.id === id);
  if (!preset) {
    draft.value.model.provider = "openai_compatible";
    return;
  }
  const different = draft.value.model.provider !== preset.provider || draft.value.model.base_url !== preset.base_url;
  Object.assign(draft.value.model, { provider: preset.provider, model: preset.models[0], base_url: preset.base_url, thinking: false });
  if (different) newSecrets.value.model = "";
}
function chooseService(online: boolean) {
  if (!online) { providerChanged("ollama"); return; }
  if (!draft.value || !original.value || draft.value.model.provider !== "ollama") return;
  if (original.value.model.provider !== "ollama") {
    draft.value.model = { ...original.value.model };
    onlineVendor.value = identifyVendor(draft.value.model);
    newSecrets.value.model = "";
  } else chooseOnlineVendor("glm");
}
const mailSecurity = computed({
  get: () => draft.value?.mail.use_ssl ? "ssl" : draft.value?.mail.use_tls ? "tls" : "none",
  set: value => {
    if (draft.value) {
      draft.value.mail.use_tls = value === "tls";
      draft.value.mail.use_ssl = value === "ssl";
    }
  },
});
const differentAddress = computed(() => {
  if (!draft.value || !original.value) return false;
  if (section.value === "model") return draft.value.model.provider !== original.value.model.provider ||
    draft.value.model.base_url.replace(/\/+$/, "") !== original.value.model.base_url.replace(/\/+$/, "");
  const a = draft.value.mail, b = original.value.mail;
  return a.host !== b.host || a.port !== b.port || a.username !== b.username || a.use_tls !== b.use_tls || a.use_ssl !== b.use_ssl;
});
watch(differentAddress, changed => {
  if (changed) clearSecrets.value[section.value] = false;
});
function changes(group: Section): Record<string, unknown> {
  const values: Record<string, unknown> = {};
  if (!draft.value || !original.value) return values;
  const current = draft.value[group];
  const baseline = original.value[group];
  for (const field of Object.keys(current) as (keyof typeof current)[]) {
    if (current[field] !== baseline[field]) values[field] = current[field];
  }
  const secretField = group === "model" ? "api_key" : "password";
  if (newSecrets.value[group]) values[secretField] = newSecrets.value[group];
  else if (clearSecrets.value[group]) values[secretField] = "";
  return values;
}
const dirty = computed(() => Object.keys(changes(section.value)).length > 0);
async function load() {
  loading.value = true;
  loadError.value = "";
  try {
    const {data} = await api.get<Services>(path);
    original.value = data;
    draft.value = {model:{...data.model}, mail:{...data.mail}};
    onlineVendor.value = identifyVendor(data.model);
    issues.value = {model:"",mail:""};
    newSecrets.value = {model:"",mail:""};
    clearSecrets.value = {model:false,mail:false};
  } catch (e: any) { loadError.value = e.message || "配置读取失败"; }
  finally { loading.value = false; }
}
function choose(group: Section | "attachments" | "appearance" | "github") {
  void router.replace({query:{...route.query,section:group}});
}
function providerChanged(provider: Provider) {
  if (!draft.value || !original.value || draft.value.model.provider === provider) return;
  const same = original.value.model.provider === provider;
  Object.assign(draft.value.model, {
    provider, base_url: same ? original.value.model.base_url : provider === "glm" ? "https://open.bigmodel.cn/api/paas/v4" : "", model: same ? original.value.model.model : "",
    thinking: same ? original.value.model.thinking : false,
  });
  newSecrets.value.model = "";
  clearSecrets.value.model = false;
}
async function save(reset = false) {
  if (!draft.value || !original.value || saving.value) return;
  const group = section.value;
  if (reset) {
    try {
      await ElMessageBox.confirm("恢复后，该服务将使用部署环境中的配置。", "恢复环境默认值", {
        confirmButtonText:"恢复", cancelButtonText:"取消", type:"warning",
      });
    } catch { return; }
  }
  saving.value = true;
  issues.value[group] = "";
  try {
    const {data} = await api.patch(path, {
      section:group, version:original.value[group].version,
      ...(reset ? {reset:true} : {values:changes(group)}),
    });
    if (group === "model") {
      original.value.model = data as Model;
      draft.value.model = {...original.value.model};
      onlineVendor.value = identifyVendor(draft.value.model);
    } else {
      original.value.mail = data as Mail;
      draft.value.mail = {...original.value.mail};
    }
    newSecrets.value[group] = "";
    clearSecrets.value[group] = false;
    ElMessage.success(reset ? "已恢复环境默认值" : "配置已保存，将在下一次任务中生效");
  } catch (e:any) { issues.value[group] = e.message || "保存失败"; }
  finally { saving.value = false; }
}
onMounted(load);
</script>

<template>
  <div class="settings-page stack">
    <header class="glass-panel settings-heading">
      <h1 class="page-title">系统配置</h1>
      <nav class="settings-tabs" aria-label="配置分区">
        <button type="button" :aria-pressed="showIntegration && section==='model'" @click="choose('model')">AI 模型</button>
        <button type="button" :aria-pressed="showIntegration && section==='mail'" @click="choose('mail')">邮箱提醒</button>
        <button type="button" :aria-pressed="showLimits" @click="choose('attachments')">附件限制</button>
        <button type="button" :aria-pressed="showAppearance" @click="choose('appearance')">外观与命名</button>
        <button type="button" :aria-pressed="showGitHub" @click="choose('github')">GitHub 仓库</button>
      </nav>
    </header>
    <KeepAlive><AttachmentLimitsForm v-if="showLimits" /></KeepAlive>
    <KeepAlive><AppearanceSettingsForm v-if="showAppearance" /></KeepAlive>
    <KeepAlive><GitHubSettingsForm v-if="showGitHub" /></KeepAlive>
    <template v-if="showIntegration">
    <p v-if="loadError" role="alert" class="panel">{{ loadError }} <button class="link-button" @click="load">重试</button></p>
    <p v-else-if="loading || !draft || !active" class="panel" role="status">正在读取设置…</p>
    <form v-else class="panel settings-panel" @submit.prevent="save()">
      <fieldset :disabled="saving">
        <div class="enable-row">
          <div><h2 id="enable-service">{{ section==='model' ? '启用 AI 服务' : '启用定时邮件提醒' }}</h2>
            <p id="enable-hint">{{ section==='model' ? '周报总结与桌宠对话共用' : '按时提醒未交成员' }}</p></div>
          <el-switch v-model="active.enabled" aria-labelledby="enable-service" />
        </div>
        <template v-if="section==='model'">
          <fieldset class="provider-field"><legend>服务类型</legend>
          <div class="provider-options">
            <label :class="{chosen:draft.model.provider!=='ollama'}">
              <input type="radio" name="provider" value="online" :checked="draft.model.provider!=='ollama'" @change="chooseService(true)">
              <span>在线模型</span>
            </label>
            <label :class="{chosen:draft.model.provider==='ollama'}">
              <input type="radio" name="provider" value="ollama" :checked="draft.model.provider==='ollama'" @change="chooseService(false)">
              <span>本地 Ollama</span>
            </label>
          </div></fieldset>
          <div class="setting-fields">
            <label v-if="draft.model.provider!=='ollama'" class="wide">服务商<select :value="onlineVendor" @change="chooseOnlineVendor(($event.target as HTMLSelectElement).value)"><option v-for="item in onlineVendors" :key="item.id" :value="item.id">{{ item.label }}</option><option value="custom">其他（OpenAI 兼容）</option></select></label>
            <label class="wide">服务地址<input v-model.trim="draft.model.base_url" type="url" :required="active.enabled"
              :placeholder="draft.model.provider==='ollama' ? 'http://127.0.0.1:11434' : 'https://api.example.com/v1'"></label>
            <label class="wide">模型名称<el-select v-model="draft.model.model" filterable allow-create default-first-option :reserve-keyword="false" aria-label="模型名称" placeholder="选择或输入模型名称"><el-option v-for="name in modelNames" :key="name" :label="name" :value="name" /></el-select></label>
            <div v-if="draft.model.provider!=='openai_compatible' || /^(glm|deepseek)-/i.test(draft.model.model)" class="wide thinking-row"><span>思考模式</span><el-switch v-model="draft.model.thinking" aria-label="启用思考模式" /></div>
          </div>
        </template>
        <template v-else>
          <div class="setting-fields mail-schedule">
            <label>每周提醒日<select v-model.number="draft.mail.weekday"><option v-for="(name,i) in week" :key="name" :value="i+1">{{ name }}</option></select></label>
            <label>发送时间<input v-model="draft.mail.time" type="time" required></label>
            <label class="wide">站点网址<input v-model.trim="draft.mail.site_url" type="url" :required="active.enabled" placeholder="https://weekly.example.com"></label>
          </div>
          <h3>提醒邮件内容</h3>
          <div class="setting-fields">
            <label class="wide">邮件主题<input v-model="draft.mail.subject_template" maxlength="160" placeholder="周报提醒 · {year} 年第 {week} 周"></label>
            <label class="wide">邮件正文
              <textarea ref="bodyInput" v-model="draft.mail.body_template" rows="5" maxlength="2000" placeholder="{name}，你好！&#10;&#10;你本周的周报仍待提交，请在 {deadline} 前完成。&#10;提交周报：{link}"></textarea>
            </label>
            <div class="wide token-bar">
              <span>插入变量：</span>
              <button v-for="item in templateVars" :key="item.token" type="button" class="token-chip" @click="insertToken(item.token)">
                {{ item.label }} {{ item.token }}
              </button>
            </div>
          </div>
          <h3>SMTP 发件</h3>
          <div class="setting-fields">
            <label>SMTP 服务器<input v-model.trim="draft.mail.host" :required="active.enabled" placeholder="smtp.example.com"></label>
            <label>端口<input v-model.number="draft.mail.port" type="number" min="1" max="65535" required></label>
            <label>加密方式<select v-model="mailSecurity"><option value="tls">STARTTLS</option><option value="ssl">SSL / TLS</option><option value="none">不加密</option></select></label>
            <label>发件邮箱<input v-model.trim="draft.mail.from_email" type="email" :required="active.enabled" placeholder="team@example.com"></label>
          </div>
        </template>
        <div class="setting-fields credentials">
          <label v-if="section==='mail'">SMTP 用户名<input v-model.trim="draft.mail.username" autocomplete="off"></label>
          <label :class="{wide:section==='model'}">
            <span class="field-label-row">
              <span>{{ section==='model'?'API 密钥':'SMTP 授权码' }}</span>
              <button
                v-if="active.has_secret && !differentAddress"
                type="button"
                class="link-button clear-secret-btn"
                @click="clearSecrets[section] = !clearSecrets[section]; newSecrets[section] = ''"
              >
                {{ clearSecrets[section] ? '撤销清除' : '清除' }}
              </button>
            </span>
            <input :key="section" v-model="newSecrets[section]" type="password" autocomplete="new-password" maxlength="4096"
              :disabled="clearSecrets[section]" :placeholder="clearSecrets[section] ? '保存后清除已有密钥' : active.has_secret && !differentAddress ? '已配置，留空保持不变' : '请输入'">
            <small v-if="differentAddress && active.has_secret">地址已变更，请重新填写密钥</small>
          </label>
        </div>
        <div v-if="issues[section]" class="error-row" role="alert">{{ issues[section] }} <button type="button" class="link-button" @click="load">重试</button></div>
        <footer>
          <button v-if="active.source==='database'" type="button" class="link-button" @click="save(true)">恢复默认</button>
          <span v-else></span>
          <el-button type="primary" native-type="submit" :disabled="!dirty || saving" :loading="saving">保存</el-button>
        </footer>
      </fieldset>
    </form>
    </template>
  </div>
</template>

<style scoped>
.settings-page{max-width:860px}
.settings-heading{display:grid;gap:10px;border:1px solid var(--glass-edge);border-radius:13px;padding:clamp(16px,2.3vw,26px) clamp(18px,3vw,32px) 0}
.settings-tabs{display:flex;flex-wrap:wrap;gap:0 18px}
.settings-tabs button{border:0;border-bottom:2px solid transparent;padding:8px 3px 12px;background:transparent;color:var(--muted);font-weight:600}
.settings-tabs button[aria-pressed=true]{color:var(--teal);border-color:var(--teal)}.settings-panel{padding:clamp(18px,3vw,32px);max-width:860px}
fieldset{border:0;margin:0;padding:0;min-width:0}.enable-row,footer{display:flex;align-items:center;justify-content:space-between;gap:16px}
.enable-row{border-bottom:1px solid var(--line);padding-bottom:16px}.enable-row h2{font-size:17px;margin:0}.enable-row p,.setting-fields small{font-size:13px;font-weight:400;color:var(--muted);margin:4px 0 0;line-height:1.5}
.switch-label{display:inline-flex;align-items:center;gap:7px;white-space:nowrap;font-size:13px}
.switch-label input{appearance:none;position:relative;width:36px;height:21px;margin:0;border:1px solid #899a91;border-radius:15px;background:#e1e7e2}
.switch-label input:before{content:'';position:absolute;top:2px;left:2px;width:15px;height:15px;border-radius:100%;background:#fff;box-shadow:0 1px 3px #59685b50}
.switch-label input:checked{background:var(--teal);border-color:var(--teal)}.switch-label input:checked:before{left:17px}
.settings-panel h3{font-size:15px;margin:22px 0 10px}.provider-options,.setting-fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.provider-field{margin:18px 0}.provider-field legend{font-size:13px;font-weight:600;margin-bottom:7px;padding:0}
.provider-options{display:flex;gap:8px;flex-wrap:wrap}.provider-options label{cursor:pointer;display:flex;align-items:center;gap:6px;border:1px solid var(--line-strong);padding:8px 12px;border-radius:10px;font-size:13px;background:var(--glass-field)}
.provider-options label.chosen{border-color:var(--teal);background:var(--soft);color:var(--teal);font-weight:600}.provider-options input,.check-field input{accent-color:var(--teal)}.mail-schedule{margin-top:18px}.config-source{color:var(--muted)}
.setting-fields>label{display:flex;flex-direction:column;gap:5px;font-size:13px;font-weight:600}.setting-fields .wide{grid-column:1/-1}
.setting-fields input:not([type=checkbox]),.setting-fields select,.setting-fields textarea{border:1px solid var(--line-strong);border-radius:10px;background:var(--glass-field);color:var(--ink);width:100%;padding:9px 12px;min-height:39px;font:inherit;font-weight:400}
.setting-fields textarea{resize:vertical;line-height:1.6}
.token-bar{display:flex;flex-wrap:wrap;align-items:center;gap:6px;font-size:12px;color:var(--muted)}
.token-chip{border:1px solid var(--line);border-radius:99px;background:var(--glass-field);color:var(--teal);padding:3px 9px;font-size:12px;font-weight:500}
.token-chip:hover{background:var(--soft);border-color:var(--teal)}
.settings-panel :is(input,select,button):focus-visible{outline:2px solid #41815f;outline-offset:2px}.setting-fields small{margin:0}.credentials{margin-top:15px}
.setting-fields .check-field{flex-direction:row;align-items:center;font-weight:400}.thinking-row{display:flex;align-items:center;justify-content:space-between;gap:12px;font-size:13px}.field-label-row{display:flex;align-items:center;justify-content:space-between;gap:8px}.clear-secret-btn{padding:0;font-size:12px;font-weight:500}.error-row{color:#9e3529;margin:12px 0;font-size:14px}
footer{border-top:1px solid var(--line);padding-top:17px;margin-top:22px;font-size:13px}.save-actions{display:flex;align-items:center;gap:14px;flex-wrap:wrap}
.save{background:#276447;color:white;border:0;border-radius:7px;padding:9px 17px;font-size:14px;font-weight:650}.save:disabled{background:#dae4dc;color:#627169}
@media(max-width:620px){.setting-fields,.provider-options{grid-template-columns:1fr}.enable-row{align-items:flex-start}footer{align-items:flex-start;flex-direction:column}.provider-options{gap:8px}.settings-page{min-width:0}}
</style>

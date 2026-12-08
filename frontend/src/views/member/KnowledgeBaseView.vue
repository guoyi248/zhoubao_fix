<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import {
  ArrowRight,
  BookOpen,
  ChevronRight,
  FileText,
  Folder,
  MoreHorizontal,
  PanelLeftOpen,
  Pencil,
  Plus,
  Search,
} from "lucide-vue-next";
import KnowledgeDirectory from "@/components/KnowledgeDirectory.vue";
import KnowledgeEditor from "@/components/KnowledgeEditor.vue";
import KnowledgeMarkdown from "@/components/KnowledgeMarkdown.vue";
import KnowledgeHistory from "@/components/KnowledgeHistory.vue";
import { useUserStore } from "@/stores/user";
import api from "@/utils/api";
import { indexKnowledge, knowledgeLocation, type Article, type Entry, type Topic } from "@/utils/knowledgeTree";
const route = useRoute();
const router = useRouter();
const user = useUserStore();
const topics = ref<Topic[]>([]);
const catalog = computed(() => indexKnowledge(topics.value));
const catalogLoading = ref(true);
const catalogError = ref("");
const selected = computed(() => catalog.value.byDocument.get(String(route.query.doc || "")));
const topic = computed(() => catalog.value.byId.get(selected.value?.module || String(route.query.module || "")));
const path = computed(() => topic.value ? catalog.value.path(topic.value.id) : []);
const root = computed(() => path.value[0]);
const children = computed(() => topic.value ? catalog.value.children(topic.value.id) : []);
const article = ref<Article>();
const articleError = ref("");
const missing = computed(() => (route.query.doc && !selected.value) || (route.query.module && !topic.value));
const directoryOpen = ref(false);
const editor = ref<InstanceType<typeof KnowledgeEditor>>();
const searchInput = ref<HTMLInputElement>();
const query = computed({ get: () => String(route.query.q || ""), set: value => {
        void router.replace({ query: { ...route.query, q: value || undefined, doc: undefined, page: undefined } });
    } });
const searchScope = computed(() => String(route.query.scope || ""));
const searchPage = computed(() => Math.max(1, Number(route.query.page) || 1));
const totalResults = ref(0);
const historyPanel = ref<InstanceType<typeof KnowledgeHistory>>();
const importing = ref(false);
const exporting = ref(false);
const importOpen = ref(false);
const archiveFile = ref<File>();
const importTarget = ref("");
const importError = ref("");
const importLocations = computed(() => Array.from(catalog.value.byId.values()).map(folder => ({ id: folder.id, name: catalog.value.path(folder.id).map(node => node.name).join(" / ") })));
function searchLocation(moduleId: string, docId: string) {
    const location = knowledgeLocation(moduleId, docId);
    return { ...location, query: { ...location.query, q: term.value, scope: searchScope.value || undefined, page: searchPage.value > 1 ? searchPage.value : undefined } };
}
function changeScope(event: Event) {
    void router.replace({ query: { ...route.query, scope: (event.target as HTMLSelectElement).value || undefined, page: undefined, doc: undefined } });
}
function changePage(page: number) {
    void router.push({ query: { ...route.query, page: page > 1 ? page : undefined, doc: undefined } });
}
async function importArchive() {
    if (!archiveFile.value || importing.value)
        return;
    importing.value = true;
    importError.value = "";
    try {
        const form = new FormData();
        form.append("file", archiveFile.value);
        if (importTarget.value)
            form.append("module", importTarget.value);
        const { data } = await api.post("/knowledge/import", form, { headers: { "Content-Type": "multipart/form-data" } });
        importOpen.value = false;
        archiveFile.value = undefined;
        await saved(data.module);
        ElMessage.success(`已导入 ${data.documents} 篇文档、${data.images} 张图片`);
    }
    catch (e) {
        importError.value = errorMessage(e);
    }
    finally {
        importing.value = false;
    }
}
async function exportSpace() {
    if (!root.value || exporting.value)
        return;
    exporting.value = true;
    try {
        const { data } = await api.get(`/knowledge/modules/${root.value.id}/export`, { responseType: "blob" });
        const url = URL.createObjectURL(data);
        const link = document.createElement("a");
        link.href = url;
        link.download = root.value.name + ".zip";
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
    catch {
        ElMessage.error("导出失败，请检查文档图片是否完整后重试");
    }
    finally {
        exporting.value = false;
    }
}
const term = computed(() => query.value.trim());
const results = ref<(Entry & {
    excerpt: string;
})[]>([]);
const searching = ref(false);
const searchError = ref("");
const searchRevision = ref(0);
let catalogRequest = 0;
function errorMessage(e: any) {
    return e.response?.data?.message || e.response?.data?.detail || e.message || "请求失败，请重试。";
}
async function loadCatalog() {
    const request = ++catalogRequest;
    catalogLoading.value = true;
    catalogError.value = "";
    try {
        const { data } = await api.get<Topic[]>("/knowledge/");
        if (request === catalogRequest)
            topics.value = data;
    }
    catch (e) {
        if (request === catalogRequest)
            catalogError.value = errorMessage(e);
    }
    finally {
        if (request === catalogRequest)
            catalogLoading.value = false;
    }
}
watch(selected, async (entry, _, cleanup) => {
    const ctl = new AbortController();
    cleanup(() => ctl.abort());
    article.value = undefined;
    articleError.value = "";
    if (!entry)
        return;
    try {
        const { data } = await api.get<Article>("/knowledge/documents/" + entry.id, { signal: ctl.signal });
        if (!ctl.signal.aborted)
            article.value = data;
    }
    catch (e) {
        if (!ctl.signal.aborted)
            articleError.value = errorMessage(e);
    }
}, { immediate: true });
watch([term, searchRevision, searchScope, searchPage], ([q], _, cleanup) => {
    results.value = [];
    totalResults.value = 0;
    searchError.value = "";
    searching.value = !!q;
    if (!q)
        return;
    const ctl = new AbortController();
    const timer = window.setTimeout(async () => {
        try {
            const { data } = await api.get("/knowledge/search", { params: { q, scope: searchScope.value || undefined, page: searchPage.value }, signal: ctl.signal });
            if (!ctl.signal.aborted) {
                results.value = data.results;
                totalResults.value = data.total;
            }
        }
        catch (e) {
            if (!ctl.signal.aborted)
                searchError.value = errorMessage(e);
        }
        finally {
            if (!ctl.signal.aborted)
                searching.value = false;
        }
    }, 220);
    cleanup(() => {
        clearTimeout(timer);
        ctl.abort();
    });
}, { immediate: true });
watch(() => [route.query.module, route.query.doc], async () => {
    directoryOpen.value = false;
    await nextTick();
    window.scrollTo(0, 0);
});
async function saved(moduleId: string, docId?: string) {
    await loadCatalog();
    await router.replace(knowledgeLocation(moduleId, docId));
}
function folderAction(command: string) {
    const current = topic.value;
    if (!current)
        return;
    if (command === "folder")
        editor.value?.edit("folder", current.id);
    if (command === "document")
        editor.value?.edit("document", current.id);
    if (command === "edit")
        editor.value?.edit(current.parent ? "folder" : "space", current.parent || "", current);
    if (command === "remove")
        removeItem(false);
}
function manageKnowledge(command: string) {
    if (command === "trash") {
        void historyPanel.value?.showTrash();
        return;
    }
    importTarget.value = topic.value?.id || "";
    importError.value = "";
    importOpen.value = true;
}
function highlightParts(text: string) {
    const escaped = term.value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    return text.split(new RegExp("(" + escaped + ")", "gi")).map(part => ({
        text: part, matched: part.toLocaleLowerCase() === term.value.toLocaleLowerCase(),
    }));
}
async function removeItem(isDoc: boolean) {
    const current = topic.value;
    const item = isDoc ? article.value : current;
    if (!current || !item)
        return;
    const label = isDoc ? "文档" : current.parent ? "目录" : "空间";
    const itemName = "title" in item ? item.title : item.name;
    try {
        await ElMessageBox.confirm("删除「" + itemName + "」？", "删除" + label, { type: "warning", confirmButtonText: isDoc ? "移入回收站" : "删除", cancelButtonText: "取消" });
    }
    catch {
        return;
    }
    try {
        await api.delete((isDoc ? "/knowledge/documents/" : "/knowledge/modules/") + item.id, { data: { version: item.version } });
        const returnTo = isDoc ? current.id : current.parent;
        await loadCatalog();
        await router.replace(returnTo ? knowledgeLocation(returnTo) : { path: "/knowledge" });
        ElMessage.success(label + "已删除");
    }
    catch (e) {
        ElMessage.error(errorMessage(e));
        await loadCatalog();
    }
}
function updated(value: string) {
    return new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", year: "numeric", month: "long", day: "numeric" }).format(new Date(value));
}
onMounted(loadCatalog);
</script>

<template>
  <div class="kb">
    <header class="page-heading kb-heading">
      <h1 class="page-title">组内知识库</h1>
      <div class="kb-tools">
        <label class="searchbox"><Search :size="15" :stroke-width="1.8" />
          <input ref="searchInput" v-model="query" type="search" placeholder="搜索全部文档" aria-label="搜索全部文档" maxlength="160" @keydown.esc="query = ''" />
        </label>
        <select v-if="term" class="search-scope" :value="searchScope" aria-label="搜索范围" @change="changeScope"><option value="">全部空间</option><option v-for="space in catalog.roots" :key="space.id" :value="space.id">{{ space.name }}</option></select>
        <el-button v-if="root" :loading="exporting" @click="exportSpace">导出空间</el-button>
        <el-dropdown v-if="user.isAdmin" trigger="click" @command="manageKnowledge"><el-button>管理</el-button><template #dropdown><el-dropdown-menu><el-dropdown-item command="import">导入 ZIP 文档包</el-dropdown-item><el-dropdown-item command="trash">回收站</el-dropdown-item></el-dropdown-menu></template></el-dropdown>
        <el-button v-if="user.isAdmin && !topic && !term && !missing && !catalogLoading && !catalogError" type="primary" @click="editor?.edit('space')"><Plus :size="15" :stroke-width="2" style="margin-right:4px" />新建空间</el-button>
      </div>
    </header>
    <p v-if="catalogError" class="panel" role="alert">{{ catalogError }} <button type="button" class="link-button" @click="loadCatalog">重新载入</button></p>
    <p v-else-if="catalogLoading && !topics.length" class="panel empty-copy" role="status">正在读取知识目录…</p>
    <section v-else-if="term&&!selected" class="panel search-results" aria-label="搜索结果">
      <header class="panel-head"><h2>搜索结果</h2><button type="button" class="link-button" @click="query = ''; searchInput?.focus()">清除搜索</button></header>
      <p v-if="searching" class="empty-copy" role="status">正在搜索…</p>
      <p v-else-if="searchError" class="empty-copy" role="alert">{{ searchError }} <button type="button" class="link-button" @click="searchRevision++">重试</button></p>
      <p v-else-if="!results.length" class="empty-copy">没有找到与“{{ term }}”匹配的文档。</p>
      <router-link v-for="item in results" :key="item.id" :to="searchLocation(item.module, item.id)" class="result-link">
        <FileText :size="16" :stroke-width="1.8" class="result-ico" /><div><strong><template v-for="(part,index) in highlightParts(item.title)" :key="index"><mark v-if="part.matched">{{ part.text }}</mark><template v-else>{{ part.text }}</template></template></strong>
          <p class="location">{{ catalog.path(item.module).map(t => t.name).join(" / ") }}</p>
          <p v-if="item.excerpt" class="excerpt"><template v-for="(part,index) in highlightParts(item.excerpt)" :key="index"><mark v-if="part.matched">{{ part.text }}</mark><template v-else>{{ part.text }}</template></template></p></div>
      </router-link>
      <el-pagination v-if="totalResults>25&&!searching" layout="total,prev,pager,next" :total="totalResults" :page-size="25" :current-page="searchPage" @current-change="changePage" />
    </section>
    <p v-else-if="missing" class="panel empty-copy" role="status">找不到这个位置，内容可能已经移动或删除。<router-link to="/knowledge">返回全部空间</router-link></p>
    <section v-else-if="!topic || !root" aria-label="知识空间" class="space-home">
      <div v-if="catalog.roots.length" v-auto-animate class="space-grid">
        <router-link v-for="space in catalog.roots" :key="space.id" :to="knowledgeLocation(space.id)" class="glass-panel space-card">
          <span class="space-icon"><BookOpen :size="20" :stroke-width="1.8" /></span>
          <div><h2>{{ space.name }}</h2><p>{{ catalog.spaceSizes.get(space.id)?.folders }} 个目录 · {{ catalog.spaceSizes.get(space.id)?.documents }} 篇文档</p></div>
          <ArrowRight :size="15" :stroke-width="1.8" class="card-arrow" />
        </router-link>
      </div>
      <p v-else class="panel empty-copy">暂无知识空间。</p>
    </section>
    <div v-else class="glass-panel library">
      <button type="button" class="directory-toggle" aria-controls="knowledge-directory" :aria-expanded="directoryOpen" @click="directoryOpen = !directoryOpen">
        <PanelLeftOpen :size="16" :stroke-width="1.8" />{{ directoryOpen ? "收起空间目录" : "浏览空间目录" }}
      </button>
      <KnowledgeDirectory id="knowledge-directory" :class="{ opened: directoryOpen }"
        :catalog="catalog" :root="root" :topic-id="topic.id" :doc-id="selected?.id" @navigate="directoryOpen = false" />
      <section class="reading-pane" :aria-label="selected ? '文档阅读' : '目录内容'">
        <nav aria-label="当前位置" class="crumbs">
          <router-link v-if="term" :to="{path:'/knowledge',query:{q:term,scope:searchScope||undefined,page:searchPage>1?searchPage:undefined}}">返回搜索结果</router-link>
          <router-link to="/knowledge" aria-current-value="false">全部空间</router-link>
          <template v-for="(item, index) in path" :key="item.id"><ChevronRight :size="12" class="crumb-ico" />
            <router-link :to="knowledgeLocation(item.id)" :aria-current="!selected && index === path.length-1 ? 'page' : undefined">{{ item.name }}</router-link>
          </template>
          <span v-if="selected" class="reader-only" aria-current="page">{{ selected.title }}</span>
        </nav>
        <article v-if="article" :key="article.id" class="article">
          <header class="content-head"><div><h2>{{ article.title }}</h2><time :datetime="article.updated_at">更新于 {{ updated(article.updated_at) }}</time></div>
            <div v-if="user.isAdmin" class="content-actions">
              <button class="link-button" type="button" @click="historyPanel?.showHistory(article)">历史版本</button>
              <button class="link-button" type="button" @click="editor?.edit('document', article.module, article)"><Pencil :size="14" :stroke-width="1.85" />编辑</button>
              <el-dropdown trigger="click" @command="removeItem(true)">
                <button class="icon-button" type="button" aria-label="更多文档操作"><MoreHorizontal :size="16" /></button>
                <template #dropdown><el-dropdown-menu><el-dropdown-item>移入回收站</el-dropdown-item></el-dropdown-menu></template>
              </el-dropdown>
            </div>
          </header>
          <KnowledgeMarkdown v-if="article.markdown.trim()" :source="article.markdown" :title="article.title" />
          <p v-else class="muted">这篇文档还没有正文。</p>
        </article>
        <p v-else-if="articleError" role="alert" class="empty-copy">{{ articleError }} <button class="link-button" @click="loadCatalog">重新载入</button></p>
        <p v-else-if="selected" role="status" class="empty-copy">正在打开文档…</p>
        <div v-else class="folder-overview">
          <header class="content-head"><div><h2>{{ topic.name }}</h2>
            <p>{{ children.filter(c => c.isFolder).length }} 个子目录 · {{ topic.documents.length }} 篇文档</p></div>
            <div v-if="user.isAdmin" class="content-actions">
              <el-dropdown trigger="click" @command="folderAction">
                <el-button type="primary" size="small"><Plus :size="14" :stroke-width="2" style="margin-right:4px" />新建</el-button>
                <template #dropdown><el-dropdown-menu><el-dropdown-item command="folder">新建子目录</el-dropdown-item>
                  <el-dropdown-item command="document">新建文档</el-dropdown-item></el-dropdown-menu></template>
              </el-dropdown>
              <el-dropdown trigger="click" @command="folderAction">
                <button type="button" class="icon-button" aria-label="管理当前位置"><MoreHorizontal :size="16" /></button>
                <template #dropdown><el-dropdown-menu><el-dropdown-item command="edit">编辑{{ topic.parent ? "目录" : "空间" }}</el-dropdown-item>
                  <el-dropdown-item command="remove" :disabled="children.length > 0">删除空{{ topic.parent ? "目录" : "空间" }}</el-dropdown-item></el-dropdown-menu></template>
              </el-dropdown>
            </div>
          </header>
          <router-link v-for="item in children" :key="item.id" class="child-link" :to="knowledgeLocation(item.module, item.isFolder ? undefined : item.id)">
            <component :is="item.isFolder ? Folder : FileText" :size="16" :stroke-width="1.8" class="child-ico" :class="{ 'folder-ink': item.isFolder }" /><span>{{ item.title }}</span>
            <small v-if="item.isFolder">{{ catalog.children(item.id).length }} 项内容</small>
            <small v-else-if="catalog.byDocument.has(item.id)">{{ updated(catalog.byDocument.get(item.id)!.updated_at) }}</small>
            <ArrowRight :size="14" :stroke-width="1.8" class="card-arrow" />
          </router-link>
          <p v-if="!children.length" class="empty-copy">此位置还没有目录或文档。</p>
        </div>
      </section>
    </div>
    <KnowledgeEditor v-if="user.isAdmin" ref="editor" :catalog="catalog" @saved="saved" />
    <KnowledgeHistory v-if="user.isAdmin" ref="historyPanel" :catalog="catalog" @restored="saved" />
    <el-dialog v-model="importOpen" title="导入知识库" width="min(500px,94vw)" :close-on-click-modal="false" :show-close="!importing" :close-on-press-escape="!importing"><form class="archive-form" @submit.prevent="importArchive"><label>ZIP 文档包<input type="file" accept=".zip,application/zip" :disabled="importing" @change="archiveFile=($event.target as HTMLInputElement).files?.[0]" /></label><p class="muted">支持本系统导出的 ZIP，或包含 Markdown 和图片的文件夹压缩包。</p><label>导入到<select v-model="importTarget" :disabled="importing"><option value="">新知识空间</option><option v-for="folder in importLocations" :key="folder.id" :value="folder.id">{{ folder.name }}</option></select></label><p v-if="importError" role="alert" class="form-error">{{ importError }}</p></form><template #footer><el-button :disabled="importing" @click="importOpen=false">取消</el-button><el-button type="primary" :loading="importing" :disabled="!archiveFile" @click="importArchive">导入</el-button></template></el-dialog>
  </div>
</template>

<style scoped>
.kb { max-width:1370px; min-width:0; }
.search-scope,.archive-form select{padding:8px;border:1px solid var(--line);border-radius:7px;background:var(--glass-field);color:var(--ink);max-width:180px}.kb-tools{flex-wrap:nowrap}.archive-form{display:grid;gap:14px}.archive-form label{display:grid;gap:7px;font-size:14px}.archive-form select{max-width:100%}.form-error{color:#9e3529}.result-link mark{background:rgb(206 229 163 / 60%);color:inherit;border-radius:2px}
.kb-heading { margin-bottom:24px; }
.searchbox { display:flex; align-items:center; gap:9px; width:min(255px,100%); padding:8px 11px; border:1px solid var(--line); background:var(--glass-field); border-radius:8px; color:var(--muted); }
.searchbox:focus-within { border-color:var(--teal); outline:2px solid var(--soft); }
.searchbox input { flex:1; min-width:0; border:0; outline:0; background:none; color:var(--ink); font-size:14px; line-height:1.4; }
.kb-tools { display:flex; align-items:center; gap:9px; min-width:0; }
.reader-only { position:absolute; width:1px; height:1px; padding:0; margin:-1px; overflow:hidden; clip-path:inset(50%); white-space:nowrap; }
.space-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 320px), 1fr)); gap: 16px; }
.space-card {
  display: flex;
  align-items: center;
  gap: 16px;
  min-width: 0;
  border: 1px solid var(--glass-edge);
  border-radius: var(--radius-lg);
  color: var(--ink);
  text-decoration: none;
  padding: 22px 20px;
  transition: transform var(--dur-hover) var(--ease-out), border-color var(--dur-hover) var(--ease-out), box-shadow var(--dur-hover) var(--ease-out);
}
.space-card:hover {
  transform: translateY(-2px);
  border-color: var(--glass-edge-hover);
  box-shadow: var(--glass-shadow-hover);
}
.space-card:hover .card-arrow { transform: translateX(3px); color: var(--teal); }
.space-icon { flex: none; display: grid; place-items: center; width: 44px; height: 48px; color: var(--teal); background: var(--soft); border-radius: 10px; font-size: 22px; }
.space-card h2 { font-family: var(--font-serif); font-size: 17.5px; line-height: 1.4; overflow-wrap: anywhere; }
.space-card p, .content-head p, .content-head time { display: block; color: var(--muted); font-size: 12.5px; margin-top: 5px; }
.card-arrow { margin-left: auto; flex: none; font-size: 13px; color: var(--muted-subtle); transition: transform var(--dur-hover) var(--ease-out), color var(--dur-hover) var(--ease-out); }
.library { display: grid; grid-template-columns: clamp(210px, 22%, 278px) minmax(0, 1fr); border: 1px solid var(--glass-edge); border-radius: var(--radius-lg); overflow: clip; min-height: min(65vh, 560px); }
.directory-toggle { display: none; }
.reading-pane { min-width: 0; padding: clamp(20px, 2.8vw, 40px); background: transparent; }
.crumbs { display:flex; flex-wrap:wrap; gap:5px 7px; align-items:center; margin-bottom:22px; color:var(--muted); font-size:12px; line-height:1.6; }
.crumbs a { text-decoration:none; color:#2c4437; }
.crumbs a:hover { text-decoration:underline; }
.crumbs span, .crumbs a { overflow-wrap:anywhere; }
.crumbs [aria-current=page] { color:var(--ink); }
.content-head { display:flex; flex-wrap:wrap; align-items:flex-start; justify-content:space-between; gap:8px; padding-bottom:18px; margin-bottom:18px; border-bottom:1px solid var(--line); }
.content-head h2 { font-size:clamp(21px,2vw,30px); line-height:1.45; overflow-wrap:anywhere; }
.content-actions { display:flex; flex:none; align-items:center; gap:9px; }
.child-link { display: flex; align-items: center; gap: 11px; padding: 12px 8px; border-radius: 8px; border-bottom: 1px solid var(--line); color: var(--ink); text-decoration: none; font-size: 14px; overflow-wrap: anywhere; transition: background-color 140ms var(--ease-out); }
.child-link:hover, .result-link:hover { background: rgb(255 255 255 / 66%); }
.child-ico { color: var(--muted); flex: none; }
.child-ico.folder-ink { color: var(--teal); }
.child-link small { margin-left: auto; flex: none; color: var(--muted); font-size: 12px; }
.child-link .card-arrow { margin-left: 0; }
.result-link { display: flex; gap: 10px; padding: 14px 8px; border-top: 1px solid var(--line); color: var(--ink); text-decoration: none; overflow-wrap: anywhere; }
.result-ico { flex: none; margin-top: 3px; color: var(--teal); }
.crumb-ico { color: var(--muted-subtle); flex: none; }
.result-link strong { font-size:15px; }
.location, .excerpt { font-size:12px; color:var(--muted); line-height:1.55; margin-top:4px; }
.excerpt { color:#455a4c; font-size:13px; white-space:normal; }
@media(max-width:780px) {
  .library { grid-template-columns:1fr; grid-template-rows:auto auto 1fr; align-content:start; min-height:370px; }
  #knowledge-directory { display:none; }
  #knowledge-directory.opened { display:block; padding-top:11px; }
  .directory-toggle { display:flex; gap:8px; align-items:center; padding:12px 15px; border:0; border-bottom:1px solid var(--line); color:var(--teal); background:var(--glass-inset); font-size:14px; text-align:left; }
  .reading-pane { grid-row:3; padding:18px 15px; }
  .crumbs { margin-bottom:16px; }
}
@media(max-width:540px) {
  .kb-tools { flex-wrap:wrap; width:100%; }
  .kb-heading { align-items:stretch; flex-direction:column; gap:13px; margin-bottom:17px; }
  .searchbox { width:100%; }
  .space-card { padding:16px 14px; }
}
</style>

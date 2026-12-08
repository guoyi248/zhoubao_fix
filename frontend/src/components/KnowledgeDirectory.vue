<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { BookOpen, ChevronRight, FileText, Folder, FolderOpen, Home } from "lucide-vue-next";
import { knowledgeLocation, type KnowledgeIndex, type Topic } from "@/utils/knowledgeTree";

const props = defineProps<{ catalog: KnowledgeIndex; root: Topic; topicId: string; docId?: string }>();
const emit = defineEmits<{ navigate: [] }>();
const router = useRouter();
const expanded = ref(new Set<string>());
watch(() => [props.topicId, props.docId, props.catalog] as const, () => {
  for (const ancestor of props.catalog.path(props.topicId)) expanded.value.add(ancestor.id);
}, { immediate: true });

const rows = computed(() => {
  type Row = ReturnType<KnowledgeIndex["children"]>[number] & {depth: number};
  const visible: Row[] = [];
  function visit(id: string, depth: number) {
    for (const child of props.catalog.children(id)) {
      visible.push({ ...child, depth });
      if (child.isFolder && expanded.value.has(child.id)) visit(child.id, depth + 1);
    }
  }
  visit(props.root.id, 0);
  return visible;
});
function toggle(id: string) {
  if (expanded.value.has(id)) expanded.value.delete(id);
  else expanded.value.add(id);
}
function switchSpace(id: string) {
  router.push(id ? knowledgeLocation(id) : { path: "/knowledge" });
}
</script>

<template>
  <aside class="directory">
    <div class="space-switch">
      <BookOpen :size="16" :stroke-width="1.8" class="switch-icon" aria-hidden="true" />
      <el-select :model-value="root.id" class="space-select" aria-label="切换知识空间" @change="switchSpace">
        <el-option value="" label="全部空间" />
        <el-option v-for="item in catalog.roots" :key="item.id" :value="item.id" :label="item.name" />
      </el-select>
    </div>
    <nav aria-label="空间目录" class="tree-nav">
      <router-link :to="knowledgeLocation(root.id)" class="root-link" :aria-current="root.id === topicId && !docId ? 'page' : undefined" @click="emit('navigate')">
        <Home :size="15" :stroke-width="1.8" class="tree-ico" /><span>空间首页</span>
      </router-link>
      <div v-for="row in rows" :key="row.id" class="tree-row"
        :class="{ current: row.isFolder ? topicId === row.id && !docId : docId === row.id }"
        :style="{ paddingInlineStart: Math.min(row.depth, 8) * 10 + 'px' }">
        <button v-if="row.isFolder" type="button" class="branch" :aria-expanded="expanded.has(row.id)"
          :aria-label="(expanded.has(row.id) ? '收起' : '展开') + row.title" @click="toggle(row.id)">
          <ChevronRight :size="12" :stroke-width="2" class="branch-ico" /></button>
        <router-link :to="knowledgeLocation(row.module, row.isFolder ? undefined : row.id)"
          :class="{ 'doc-link': !row.isFolder }" @click="emit('navigate')"
          :aria-current="(row.isFolder ? row.id === topicId && !docId : row.id === docId) ? 'page' : undefined" :title="row.title">
          <component :is="row.isFolder ? (expanded.has(row.id) ? FolderOpen : Folder) : FileText" :size="15" :stroke-width="1.75" class="tree-ico" />
          <span>{{ row.title }}</span>
        </router-link>
      </div>
      <p v-if="!rows.length" class="tree-empty">空间目录为空</p>
    </nav>
  </aside>
</template>

<style scoped>
.directory { min-width:0; background:var(--glass-inset); border-right:1px solid var(--line); }
.space-switch {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 14px 12px 10px;
}
.switch-icon {
  flex: none;
  color: var(--teal);
  font-size: 16px;
}
.space-select {
  flex: 1;
  min-width: 0;
}
.space-select :deep(.el-select__wrapper) {
  min-height: 34px;
  font-weight: 600;
}
.tree-nav { position:sticky; top:8px; max-height:calc(100dvh - 24px); overflow:auto; scrollbar-width:thin; padding:0 7px 16px; }
.tree-row, .root-link { display: flex; align-items: stretch; border-radius: 7px; margin: 1.5px 0; transition: background-color 140ms var(--ease-out); }
.tree-row:hover, .root-link:hover { background: rgb(255 255 255 / 65%); }
.root-link, .tree-row a { display: flex; align-items: center; gap: 8px; min-width: 0; text-decoration: none; color: var(--ink-soft); font-size: 13px; line-height: 1.5; }
.root-link { padding: 8px 10px; margin-bottom: 5px; }
.tree-row a { flex: 1; padding: 6px 6px 6px 0; }
.tree-row a.doc-link { padding-left: 20px; }
.tree-row a span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.tree-ico { flex: none; opacity: 0.8; }
.tree-row.current, .root-link[aria-current] { background: rgb(255 255 255 / 92%); box-shadow: 0 1px 4px rgb(16 44 32 / 8%); }
.tree-row.current a, .root-link[aria-current] { color: var(--teal); font-weight: 600; }
.tree-row.current .tree-ico, .root-link[aria-current] .tree-ico { opacity: 1; color: var(--teal); }
.branch { flex: 0 0 20px; display: grid; place-items: center; padding: 0; border: 0; background: transparent; color: var(--muted); }
.branch-ico { transition: transform 160ms var(--ease-out); }
.branch[aria-expanded=true] .branch-ico { transform: rotate(90deg); }
.tree-empty { padding:9px 12px; color:var(--muted); font-size:13px; }
@media(max-width:780px) {
  .directory { border:0; border-bottom:1px solid var(--line); }
  .tree-nav { position:static; max-height:48dvh; }
  .space-switch { margin-top:0; }
  .tree-row a { padding-block:9px; }
  .branch { flex-basis:32px; }
  .tree-row a.doc-link { padding-left:32px; }
}
</style>

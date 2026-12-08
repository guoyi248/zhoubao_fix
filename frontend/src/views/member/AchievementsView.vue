<script setup lang="ts">
import { computed } from "vue";
import { useRoute, useRouter } from "vue-router";
import { Award, FolderGit2 } from "lucide-vue-next";
import RepoListPanel from "@/components/achievements/RepoListPanel.vue";
import AcademicPanel from "@/components/achievements/AcademicPanel.vue";

const route = useRoute();
const router = useRouter();

const activeTab = computed<"repos" | "academic">(() =>
  route.query.tab === "academic" ? "academic" : "repos",
);

function switchTab(tab: "repos" | "academic") {
  if (tab === activeTab.value) return;
  void router.replace({ path: "/achievements", query: tab === "repos" ? {} : { tab } });
}
</script>

<template>
  <div class="achievements-page stack">
    <header class="page-heading ach-heading">
      <h1 class="page-title">团队成果</h1>
      <div class="top-switch" role="tablist" aria-label="团队成果分类">
        <button
          type="button"
          role="tab"
          :aria-selected="activeTab === 'repos'"
          :class="{ chosen: activeTab === 'repos' }"
          @click="switchTab('repos')"
        >
          <FolderGit2 :size="15" :stroke-width="1.85" />
          代码仓库
        </button>
        <button
          type="button"
          role="tab"
          :aria-selected="activeTab === 'academic'"
          :class="{ chosen: activeTab === 'academic' }"
          @click="switchTab('academic')"
        >
          <Award :size="15" :stroke-width="1.85" />
          论文 · 软著 · 专利
        </button>
      </div>
    </header>

    <KeepAlive>
      <RepoListPanel v-if="activeTab === 'repos'" />
      <AcademicPanel v-else />
    </KeepAlive>
  </div>
</template>

<style scoped>
.achievements-page { min-width: 0; }
.ach-heading { flex-wrap: wrap; }
.top-switch {
  display: inline-flex;
  gap: 4px;
  padding: 4px;
  border-radius: 12px;
  background: var(--glass-inset);
  border: 1px solid var(--line);
}
.top-switch button {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  border: 0;
  border-radius: 8px;
  padding: 8px 16px;
  background: transparent;
  color: var(--muted);
  font-size: 13.5px;
  font-weight: 500;
  transition: background-color var(--dur-hover) var(--ease-out), color var(--dur-hover) var(--ease-out), box-shadow var(--dur-hover) var(--ease-out);
}
.top-switch button:hover { color: var(--ink); }
.top-switch button.chosen {
  background: #ffffff;
  color: var(--teal);
  font-weight: 600;
  box-shadow: 0 2px 6px rgb(16 44 32 / 10%);
}
</style>

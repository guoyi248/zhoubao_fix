<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  LayoutDashboard,
  FilePenLine,
  FolderArchive,
  FolderGit2,
  Lock,
  BookOpen,
  Sparkles,
  Mail,
  BarChart3,
  Table2,
  Presentation,
  Users,
  ScrollText,
  Settings,
  PanelLeftOpen,
  PanelLeftClose,
  X,
  KeyRound,
  LogOut,
  Menu,
} from "lucide-vue-next";
import { ElMessage } from "element-plus";
import zhCn from "element-plus/es/locale/lang/zh-cn";
import { useUserStore } from "@/stores/user";
import { useBrandingStore } from "@/stores/branding";
import { enterPresentationFullscreen } from "@/utils/presentation";
import PageWallpaper from "@/components/PageWallpaper.vue";
import ChangePasswordDialog from "@/components/ChangePasswordDialog.vue";

const WhalePet = defineAsyncComponent(() => import("@/components/WhalePet.vue"));
const petReady = ref(false);
let petTimer: ReturnType<typeof setTimeout> | undefined;

const route = useRoute();
const router = useRouter();
const store = useUserStore();
const branding = useBrandingStore();
const mobileOpen = ref(false);
const changePasswordOpen = ref(false);
const menuButton = ref<HTMLButtonElement>();
const closeButton = ref<HTMLButtonElement>();
const rail = ref<HTMLElement>();
const workspace = ref<HTMLElement>();
const desktop = window.matchMedia("(min-width:781px)");
const isDesktop = ref(desktop.matches);
const compact = ref(false);
try { compact.value = localStorage.getItem("weekly.compactNav") === "1"; } catch { /* Storage can be disabled. */ }
function toggleCompact() {
  compact.value = !compact.value;
  try { localStorage.setItem("weekly.compactNav", compact.value ? "1" : "0"); } catch { /* Keep the session preference. */ }
}
const personal = [
  { path: "/", label: "本周工作台", icon: LayoutDashboard },
  { path: "/reports/current", label: "提交周报", icon: FilePenLine },
  { path: "/reports", label: "历史周报", icon: FolderArchive },
  { path: "/private-plans", label: "个人计划", icon: Lock },
];
const reports = [
  { path: "/team-reports", label: "团队周报", icon: BarChart3 },
  { path: "/knowledge", label: "组内知识库", icon: BookOpen },
  { path: "/achievements", label: "团队成果", icon: FolderGit2 },
  { path: "/analysis", label: "AI 周报解析", icon: Sparkles },
  { path: "/reminders", label: "邮箱提醒", icon: Mail },
];
const team = [
  { path: "/admin/progress", label: "成员进度表", icon: Table2 },
  { path: "/admin/presentation", label: "组会展示", icon: Presentation },
  { path: "/admin/members", label: "用户管理", icon: Users },
  { path: "/admin/audit", label: "操作记录", icon: ScrollText },
  { path: "/admin/settings", label: "系统配置", icon: Settings },
];
const groups = computed(() => [
  { name: "个人空间", links: personal },
  { name: "资料与工具", links: reports },
  ...(store.isAdmin ? [{ name: "团队管理", links: team }] : []),
]);
const standaloneRoute = computed(() =>
  !route.name ||
  ["login", "activate", "forgot-password", "reset-password", "meeting-mode", "presentation"].includes(String(route.name)),
);
watch(() => route.fullPath, async () => {
  if (mobileOpen.value) {
    mobileOpen.value = false;
    await nextTick();
    workspace.value?.focus({ preventScroll: true });
  }
});
async function openMenu() {
  mobileOpen.value = true;
  await nextTick();
  closeButton.value?.focus();
}
async function closeMenu() {
  mobileOpen.value = false;
  await nextTick();
  menuButton.value?.focus();
}
function onLayoutChange() {
  isDesktop.value = desktop.matches;
  if (isDesktop.value) mobileOpen.value = false;
}
function keepMenuFocus(event: KeyboardEvent) {
  if (!mobileOpen.value || !rail.value) return;
  const items = Array.from(rail.value.querySelectorAll<HTMLElement>("a[href], button:not([disabled])"))
    .filter(item => item.getClientRects().length);
  const first = items[0], last = items.at(-1);
  if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
  if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
}
function navClick(event: MouseEvent, path: string) {
  if (path === "/admin/presentation") enterPresentationFullscreen(event);
  if (mobileOpen.value && route.path === path) closeMenu();
}
onMounted(() => {
  void branding.load();
  desktop.addEventListener("change", onLayoutChange);
  // 首屏稳定后再挂载桌宠动图，避免与业务数据争抢带宽
  petTimer = window.setTimeout(() => { petReady.value = true; }, 1500);
});
onUnmounted(() => {
  if (petTimer !== undefined) clearTimeout(petTimer);
  desktop.removeEventListener("change", onLayoutChange);
});
async function logout() {
  try { await store.logout(); await router.replace("/login"); }
  catch { ElMessage.error("退出失败，请重试"); }
}
</script>
<template>
  <el-config-provider :locale="zhCn">
    <router-view v-if="standaloneRoute" />
    <div v-else class="shell" :class="{ compact: compact && isDesktop }" @keydown.esc="mobileOpen && closeMenu()">
      <PageWallpaper />
      <a class="skip-link" href="#workspace" @click.prevent="workspace?.focus()">跳到正文</a>
      <Transition name="scrim">
        <div v-if="mobileOpen" class="nav-scrim" aria-hidden="true" @click="closeMenu"></div>
      </Transition>
      <aside
        id="primary-rail"
        ref="rail"
        class="rail"
        :class="{ opened: mobileOpen }"
        :inert="!isDesktop && !mobileOpen"
        :role="mobileOpen ? 'dialog' : undefined"
        :aria-modal="mobileOpen || undefined"
        aria-label="工作区导航"
        @keydown.tab="keepMenuFocus"
      >
        <div class="rail-head">
          <router-link to="/" class="wordmark" :aria-label="branding.siteName + '首页'" @click="navClick($event, '/')">
            <span class="brand-mark" aria-hidden="true"></span>
            <span class="brand-name">{{ branding.siteName }}</span>
          </router-link>
          <button
            class="icon-button rail-toggle"
            type="button"
            aria-controls="primary-links"
            :aria-expanded="!compact"
            :title="compact ? '展开侧栏' : '收起侧栏'"
            :aria-label="compact ? '展开侧栏' : '收起侧栏'"
            @click="toggleCompact"
          >
            <component :is="compact ? PanelLeftOpen : PanelLeftClose" :stroke-width="1.75" />
          </button>
          <button ref="closeButton" class="icon-button rail-close" type="button" aria-label="关闭菜单" @click="closeMenu">
            <X :stroke-width="1.75" />
          </button>
        </div>
        <nav id="primary-links" aria-label="主导航">
          <section v-for="group in groups" :key="group.name">
            <h2 class="nav-caption">{{ group.name }}</h2>
            <router-link
              v-for="link in group.links"
              :key="link.path"
              :to="link.path"
              class="nav-link"
              :class="{
                selected:
                  route.path === link.path
                  || (link.path === '/team-reports' && route.path === '/admin/reports')
                  || (link.path === '/achievements' && route.path.startsWith('/achievements/')),
              }"
              :aria-label="link.label"
              :title="compact && isDesktop ? link.label : undefined"
              @click="navClick($event, link.path)"
            >
              <component :is="link.icon" class="nav-icon" :stroke-width="1.75" aria-hidden="true" />
              <span class="nav-label">{{ link.label }}</span>
            </router-link>
          </section>
        </nav>
        <div class="rail-user">
          <span class="avatar" :title="store.user?.display_name">{{ store.user?.display_name.charAt(0) || '我' }}</span>
          <div>
            <strong>{{ store.user?.display_name }}</strong>
            <small>{{ store.isAdmin ? '管理员' : '成员' }}</small>
          </div>
          <div class="rail-user-actions">
            <button
              class="icon-button"
              type="button"
              title="修改密码"
              aria-label="修改密码"
              @click="changePasswordOpen = true"
            >
              <KeyRound :stroke-width="1.75" />
            </button>
            <button class="icon-button logout" type="button" title="退出登录" aria-label="退出登录" @click="logout">
              <LogOut :stroke-width="1.75" />
            </button>
          </div>
        </div>
      </aside>
      <ChangePasswordDialog v-model="changePasswordOpen" />
      <main id="workspace" ref="workspace" tabindex="-1" class="workspace scenic" :inert="mobileOpen || undefined">
        <header class="topline">
          <button
            ref="menuButton"
            class="icon-button menu-toggle"
            type="button"
            aria-label="打开导航"
            aria-controls="primary-rail"
            :aria-expanded="mobileOpen"
            @click="openMenu"
          >
            <Menu :stroke-width="1.75" />
          </button>
          <span class="wordmark"><span class="brand-mark" aria-hidden="true"></span>{{ branding.siteName }}</span>
        </header>
        <div class="surface">
          <router-view v-slot="{ Component }">
            <Transition name="page-fade" mode="out-in">
              <component :is="Component" :key="route.path" />
            </Transition>
          </router-view>
        </div>
      </main>
      <WhalePet v-if="store.user && petReady" :key="store.user.id" :inert="mobileOpen || undefined" />
    </div>
  </el-config-provider>
</template>

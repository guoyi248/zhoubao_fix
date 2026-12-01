<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import api from "@/utils/api";
import { PRESET_WALLPAPERS, useBrandingStore, type WallpaperMode } from "@/stores/branding";

interface AppearanceState {
  site_name: string;
  wallpaper_mode: WallpaperMode;
  custom_wallpaper_url: string;
  has_custom_wallpaper: boolean;
  version: number;
  source: "default" | "database";
}

const endpoint = "/admin/config/appearance";
const branding = useBrandingStore();
const state = ref<AppearanceState>();
const siteName = ref("周报空间");
const wallpaperMode = ref<WallpaperMode>("forest");
const busy = ref(false);
const uploading = ref(false);
const error = ref("");
const fileInput = ref<HTMLInputElement>();

function accept(data: AppearanceState) {
  state.value = data;
  siteName.value = data.site_name;
  wallpaperMode.value = data.wallpaper_mode;
  branding.apply({
    site_name: data.site_name,
    wallpaper_mode: data.wallpaper_mode,
    custom_wallpaper_url: data.custom_wallpaper_url,
  });
}

const changes = computed(() => {
  const diff: Record<string, string> = {};
  if (!state.value) return diff;
  const trimmed = siteName.value.trim();
  if (trimmed !== state.value.site_name) diff.site_name = trimmed;
  if (wallpaperMode.value !== state.value.wallpaper_mode) diff.wallpaper_mode = wallpaperMode.value;
  return diff;
});

async function load() {
  busy.value = true;
  error.value = "";
  try {
    const { data } = await api.get<AppearanceState>(endpoint);
    accept(data);
  } catch (e: any) {
    error.value = e.message || "读取外观配置失败";
  } finally {
    busy.value = false;
  }
}

async function save(reset = false) {
  if (!state.value || busy.value) return;
  if (!reset && !siteName.value.trim()) {
    error.value = "系统名称不能为空";
    return;
  }
  if (reset) {
    try {
      await ElMessageBox.confirm("恢复后将重置为默认名称「周报空间」和默认静态壁纸。", "恢复默认外观", {
        confirmButtonText: "恢复",
        cancelButtonText: "取消",
        type: "warning",
      });
    } catch {
      return;
    }
  }
  busy.value = true;
  error.value = "";
  try {
    const { data } = await api.patch<AppearanceState>(endpoint, {
      version: state.value.version,
      ...(reset ? { reset: true } : { values: changes.value }),
    });
    accept(data);
    ElMessage.success(reset ? "已恢复默认外观" : "外观与命名已保存");
  } catch (e: any) {
    error.value = e.message || "保存失败";
  } finally {
    busy.value = false;
  }
}

function pickFile() {
  fileInput.value?.click();
}

async function onFileSelected(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file) return;
  if (file.size > 10 * 1024 * 1024) {
    ElMessage.warning("壁纸文件不能超过 10 MB");
    return;
  }
  uploading.value = true;
  error.value = "";
  try {
    const form = new FormData();
    form.append("file", file);
    const { data } = await api.post<AppearanceState>(`${endpoint}/wallpaper`, form, {
      headers: { "Content-Type": "multipart/form-data" },
    });
    accept(data);
    ElMessage.success("自定义壁纸已上传并生效");
  } catch (e: any) {
    error.value = e.message || "上传壁纸失败";
  } finally {
    uploading.value = false;
  }
}

onMounted(load);
</script>

<template>
  <form class="panel appearance-form" aria-label="外观与命名设置" @submit.prevent="save()">
    <fieldset v-if="state" :disabled="busy || uploading">
      <div class="section-block">
        <h2>站点命名</h2>
        <p class="hint">显示在左上角导航栏、登录页和浏览器标签页中（最多 24 个字）。</p>
        <label class="name-field">
          <span>系统名称</span>
          <input v-model="siteName" type="text" maxlength="24" required placeholder="周报空间" />
        </label>
      </div>

      <div class="section-block">
        <div class="wallpaper-head">
          <div>
            <h2>静态壁纸</h2>
            <p class="hint">全站统一使用轻量静态壁纸，不再加载大体积动态视频，节省服务器带宽。</p>
          </div>
          <div>
            <input ref="fileInput" type="file" accept="image/png,image/jpeg,image/webp" hidden @change="onFileSelected" />
            <el-button type="default" :loading="uploading" @click="pickFile">上传自定义壁纸</el-button>
          </div>
        </div>
        <div class="wallpaper-grid" role="radiogroup" aria-label="选择页面壁纸">
          <button
            v-for="item in PRESET_WALLPAPERS"
            :key="item.id"
            type="button"
            class="wallpaper-card"
            :class="{ selected: wallpaperMode === item.id }"
            :aria-pressed="wallpaperMode === item.id"
            @click="wallpaperMode = item.id"
          >
            <img :src="item.image" :alt="item.label" />
            <span>{{ item.label }}</span>
          </button>
          <button
            v-if="state.has_custom_wallpaper && state.custom_wallpaper_url"
            type="button"
            class="wallpaper-card"
            :class="{ selected: wallpaperMode === 'custom' }"
            :aria-pressed="wallpaperMode === 'custom'"
            @click="wallpaperMode = 'custom'"
          >
            <img :src="state.custom_wallpaper_url" alt="自定义壁纸" />
            <span>自定义壁纸</span>
          </button>
        </div>
        <small class="upload-tip">支持 PNG / JPG / WebP，最大 10 MB；服务端会自动压缩为轻量 WebP（最大 1920×1080）并开启 24 小时浏览器缓存。</small>
      </div>
    </fieldset>

    <p v-if="error" class="problem" role="alert">{{ error }} <button type="button" class="link-button" @click="load">重试</button></p>
    <p v-else-if="!state" role="status">正在读取…</p>

    <footer v-if="state">
      <button v-if="state.source === 'database'" type="button" class="link-button" :disabled="busy || uploading" @click="save(true)">恢复默认</button>
      <span v-else></span>
      <el-button type="primary" native-type="submit" :disabled="busy || uploading || !Object.keys(changes).length" :loading="busy">保存</el-button>
    </footer>
  </form>
</template>

<style scoped>
.appearance-form { max-width: 860px; padding: clamp(18px, 3vw, 32px); }
fieldset { border: 0; margin: 0; padding: 0; min-width: 0; display: grid; gap: 24px; }
h2 { margin: 0; font-size: 16px; }
.hint, .upload-tip { color: var(--muted); font-size: 13px; margin: 4px 0 0; line-height: 1.5; display: block; }
.section-block { display: grid; gap: 12px; padding-bottom: 20px; border-bottom: 1px solid var(--line); }
.name-field { display: grid; gap: 6px; font-size: 13px; font-weight: 600; max-width: 380px; }
.name-field input {
  border: 1px solid #a7b9ad;
  border-radius: 6px;
  background: rgb(255 255 255 / 72%);
  color: var(--ink);
  padding: 9px 11px;
  min-height: 39px;
  font: inherit;
  font-weight: 400;
}
.wallpaper-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 14px; flex-wrap: wrap; }
.wallpaper-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(168px, 1fr)); gap: 12px; }
.wallpaper-card {
  display: grid;
  gap: 8px;
  padding: 6px;
  border: 2px solid var(--line);
  border-radius: 10px;
  background: rgb(255 255 255 / 65%);
  color: var(--ink);
  text-align: left;
  cursor: pointer;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}
.wallpaper-card:hover { border-color: #7ca58c; }
.wallpaper-card.selected { border-color: var(--teal); box-shadow: 0 0 0 2px rgb(31 110 88 / 18%); }
.wallpaper-card img { width: 100%; aspect-ratio: 16 / 10; object-fit: cover; border-radius: 6px; display: block; background: #d8e4da; }
.wallpaper-card span { font-size: 13px; font-weight: 600; padding: 0 4px 2px; }
.problem { color: #9e3529; margin: 12px 0; font-size: 14px; }
footer { display: flex; align-items: center; justify-content: space-between; gap: 14px; margin-top: 18px; font-size: 13px; }
</style>

import { computed, ref } from "vue";
import { defineStore } from "pinia";
import api from "@/utils/api";
import forest from "@/assets/wallpapers/forest.webp";
import workspacePoster from "@/assets/wallpapers/workspace-poster.webp";
import teamPoster from "@/assets/wallpapers/team-poster.webp";

export type WallpaperMode = "forest" | "workspace" | "team" | "custom";

export interface BrandingPayload {
  site_name: string;
  wallpaper_mode: WallpaperMode;
  custom_wallpaper_url: string;
}

export const PRESET_WALLPAPERS: Array<{ id: Exclude<WallpaperMode, "custom">; label: string; image: string }> = [
  { id: "forest", label: "森林静景（默认）", image: forest },
  { id: "workspace", label: "工作台静图", image: workspacePoster },
  { id: "team", label: "团队静图", image: teamPoster },
];

const STORAGE_KEY = "weekly.branding.v1";

function readCached(): Partial<BrandingPayload> {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) return JSON.parse(raw);
  } catch { /* ignore storage errors */ }
  return {};
}

export const useBrandingStore = defineStore("branding", () => {
  const cached = readCached();
  const siteName = ref(cached.site_name || "周报空间");
  const wallpaperMode = ref<WallpaperMode>(cached.wallpaper_mode || "forest");
  const customWallpaperUrl = ref(cached.custom_wallpaper_url || "");
  const loaded = ref(false);

  const wallpaperUrl = computed(() => {
    if (wallpaperMode.value === "custom" && customWallpaperUrl.value) return customWallpaperUrl.value;
    if (wallpaperMode.value === "workspace") return workspacePoster;
    if (wallpaperMode.value === "team") return teamPoster;
    return forest;
  });

  function apply(payload: Partial<BrandingPayload>) {
    if (typeof payload.site_name === "string" && payload.site_name.trim()) {
      siteName.value = payload.site_name.trim();
    }
    if (payload.wallpaper_mode) {
      wallpaperMode.value = payload.wallpaper_mode;
    }
    if (typeof payload.custom_wallpaper_url === "string") {
      customWallpaperUrl.value = payload.custom_wallpaper_url;
    }
    document.title = siteName.value;
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify({
        site_name: siteName.value,
        wallpaper_mode: wallpaperMode.value,
        custom_wallpaper_url: customWallpaperUrl.value,
      }));
    } catch { /* ignore storage errors */ }
  }

  async function load() {
    if (loaded.value) return;
    loaded.value = true;
    document.title = siteName.value;
    try {
      const { data } = await api.get<BrandingPayload>("/branding/");
      apply(data);
    } catch {
      // 失败时保持默认值或本地缓存，不影响正常使用
    }
  }

  return {
    siteName,
    wallpaperMode,
    customWallpaperUrl,
    wallpaperUrl,
    apply,
    load,
  };
});

/** GitHub 标准编程语言色彩映射与仓库格式化工具。 */

export const LANGUAGE_COLORS: Record<string, string> = {
  Java: "#b07219",
  Vue: "#41b883",
  TypeScript: "#3178c6",
  JavaScript: "#f1e05a",
  Python: "#3572A5",
  CSS: "#563d7c",
  SCSS: "#c6538c",
  HTML: "#e34c26",
  PowerShell: "#012456",
  Shell: "#89e051",
  Go: "#00ADD8",
  Rust: "#dea584",
  "C++": "#f34b7d",
  C: "#555555",
  "C#": "#178600",
  Kotlin: "#A97BFF",
  Jupyter: "#DA5B0B",
  "Jupyter Notebook": "#DA5B0B",
  Dockerfile: "#384d54",
  Makefile: "#427819",
  SQL: "#e38c00",
  R: "#198CE7",
  MATLAB: "#e16737",
  Other: "#8b949e",
};

export function languageColor(lang?: string): string {
  if (!lang) return "#8b949e";
  return LANGUAGE_COLORS[lang] || "#6e7781";
}

export interface LanguageSlice {
  name: string;
  bytes: number;
  percent: number;
  color: string;
}

export function computeLanguageSlices(languages: Record<string, number> | undefined): LanguageSlice[] {
  if (!languages) return [];
  const entries = Object.entries(languages).filter(([, bytes]) => typeof bytes === "number" && bytes > 0);
  const total = entries.reduce((sum, [, bytes]) => sum + bytes, 0);
  if (!total) return [];
  entries.sort((a, b) => b[1] - a[1]);

  const top = entries.slice(0, 6);
  const restBytes = entries.slice(6).reduce((sum, [, bytes]) => sum + bytes, 0);
  const slices: LanguageSlice[] = top.map(([name, bytes]) => ({
    name,
    bytes,
    percent: Math.round((bytes / total) * 1000) / 10,
    color: languageColor(name),
  }));
  if (restBytes > 0) {
    slices.push({
      name: "Other",
      bytes: restBytes,
      percent: Math.max(0.1, Math.round((restBytes / total) * 1000) / 10),
      color: LANGUAGE_COLORS.Other,
    });
  }
  return slices;
}

export function relativeTimeZh(iso?: string | null): string {
  if (!iso) return "";
  const time = new Date(iso).getTime();
  if (Number.isNaN(time)) return "";
  const diffSec = Math.max(0, Math.floor((Date.now() - time) / 1000));
  if (diffSec < 60) return "刚刚";
  const mins = Math.floor(diffSec / 60);
  if (mins < 60) return `${mins} 分钟前`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours} 小时前`;
  const days = Math.floor(hours / 24);
  if (days < 30) return `${days} 天前`;
  const months = Math.floor(days / 30);
  if (months < 12) return `${months} 个月前`;
  const years = Math.floor(months / 12);
  return `${years} 年前`;
}

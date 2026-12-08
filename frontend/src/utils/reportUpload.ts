import axios from "axios";
import api from "@/utils/api";

export interface ReportAttachment {
  id: string;
  original_filename: string;
  uploaded_filename: string;
  status: string;
  file_size_bytes: number;
  preview_status: { available: boolean } | null;
}

export interface UploadProgress {
  filename: string;
  loaded: number;
  total: number;
  percent: number;
  stage: "uploading" | "processing";
}

export const reportFileAccept = ".docx,.doc,.xlsx,.xls,.pptx,.ppt,.pdf,.txt,.md";

export function formatBytes(bytes: number): string {
  if (!bytes || bytes < 0) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1048576) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1048576).toFixed(2)} MB`;
}

export function validateReportFile(file: File, maxBytes?: number): string | null {
  const lower = file.name.toLowerCase();
  if (!reportFileAccept.split(",").some((ext) => lower.endsWith(ext))) {
    return `不支持的文件格式（${file.name}），请选择 Word、Excel、PPT、PDF、TXT 或 Markdown 文件。`;
  }
  if (file.size <= 0) {
    return "所选文件内容为空（0 字节），请确认文件未损坏后重试。";
  }
  if (maxBytes && file.size > maxBytes) {
    return `文件体积（${formatBytes(file.size)}）超过单文件上限（${formatBytes(maxBytes)}），请压缩后重新上传。`;
  }
  return null;
}

export function describeUploadError(cause: unknown, maxBytes?: number): string {
  if (axios.isAxiosError(cause)) {
    const status = cause.response?.status;
    const data = cause.response?.data as { code?: string; message?: string; detail?: string } | undefined;
    if (data && typeof data === "object") {
      if (typeof data.message === "string" && data.message.trim()) return data.message.trim();
      if (typeof data.detail === "string" && data.detail.trim()) return data.detail.trim();
    }
    if (status === 413) {
      return maxBytes
        ? `文件超过服务器上传大小限制（上限 ${formatBytes(maxBytes)}），请压缩文件或联系管理员调大限制。`
        : "文件体积超过服务器上传大小限制（HTTP 413），请压缩文件或联系管理员。";
    }
    if (status === 401) return "登录状态已过期，请重新登录后再上传。";
    if (status === 403) return "没有上传权限或安全令牌已失效，请刷新页面后重试。";
    if (status === 409) return "当前周报状态已变更（可能已提交），请刷新页面后再试。";
    if (status === 422) return "文件无法生成在线预览，请检查文件是否损坏或导出为 PDF 后再试。";
    if (status === 502 || status === 503) return "文件扫描或存储服务暂不可用，请稍后重试。";
    if (status === 504 || cause.code === "ECONNABORTED") {
      return "上传或转码处理超时，大文件可能仍在后台处理，请稍后刷新查看。";
    }
    if (!cause.response) {
      return "网络连接中断或无法连接到服务器，请检查网络状态后重试。";
    }
    if (status && status >= 500) {
      return `服务器处理失败（HTTP ${status}），请稍后重试或联系管理员。`;
    }
  }
  if (cause instanceof Error && cause.message.trim()) {
    return cause.message.trim();
  }
  return "文件上传失败，请重试。";
}

export async function sendReportFile(
  url: string,
  file: File,
  onProgress?: (progress: UploadProgress) => void,
) {
  const form = new FormData();
  form.append("file", file);
  onProgress?.({
    filename: file.name,
    loaded: 0,
    total: file.size || 1,
    percent: 0,
    stage: "uploading",
  });
  const { data } = await api.post<ReportAttachment>(url, form, {
    headers: { "Content-Type": "multipart/form-data" },
    onUploadProgress(event) {
      const total = event.total || file.size || 1;
      const loaded = Math.min(event.loaded, total);
      const rawPercent = Math.round((loaded / total) * 100);
      const doneSending = rawPercent >= 100;
      onProgress?.({
        filename: file.name,
        loaded,
        total,
        percent: Math.min(rawPercent, 100),
        stage: doneSending ? "processing" : "uploading",
      });
    },
  });
  return data;
}

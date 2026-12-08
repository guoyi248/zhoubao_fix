<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref } from "vue";
import { ElDatePicker, ElMessage, ElMessageBox } from "element-plus";
import {
  AlertTriangle,
  Check,
  ChevronLeft,
  ChevronRight,
  Download,
  Loader2,
  Plus,
  Search,
  Sparkles,
} from "lucide-vue-next";
import api from "@/utils/api";
import { weekRange, type Period } from "@/utils/week";

interface ProgressPeriod extends Period {
  is_current: boolean;
}

interface ProgressMember {
  id: number;
  username: string;
  display_name: string;
  department_name: string;
  role: string;
}

interface ProgressCellData {
  member_id?: number;
  period_id?: string;
  content: string;
  version: number;
  updated_at: string | null;
  updated_by_name: string;
}

interface AiSummaryInfo {
  report_id: string;
  submitted: boolean;
  summary: string;
}

interface SheetResponse {
  current_period_id: string;
  anchor_date: string;
  weeks: number | "all";
  periods: ProgressPeriod[];
  members: ProgressMember[];
  entries: Record<string, ProgressCellData>;
  ai_summaries: Record<string, AiSummaryInfo>;
}

type CellSaveState = "idle" | "dirty" | "saving" | "saved" | "error";

const loading = ref(false);
const error = ref("");
const search = ref("");
const weeksMode = ref<string>("8");
const anchorDate = ref("");
const includePeriodId = ref("");

const periods = ref<ProgressPeriod[]>([]);
const members = ref<ProgressMember[]>([]);
const aiSummaries = ref<Record<string, AiSummaryInfo>>({});

// 单元格编辑值、服务端版本号与保存状态
const cellDrafts = reactive<Record<string, string>>({});
const cellVersions = reactive<Record<string, number>>({});
const cellSavedText = reactive<Record<string, string>>({});
const cellStates = reactive<Record<string, CellSaveState>>({});
const cellErrors = reactive<Record<string, string>>({});

const activeKey = ref("");
const lastSavedAt = ref("");
const scrollContainer = ref<HTMLElement>();
const addColumnOpen = ref(false);
const addColumnDate = ref("");
const addingColumn = ref(false);
const batchFilling = ref(false);

const debounceTimers = new Map<string, ReturnType<typeof setTimeout>>();
const inFlightSaves = new Map<string, Promise<void>>();
const pendingResave = new Set<string>();

function cellKey(memberId: number, periodId: string) {
  return `${memberId}:${periodId}`;
}

function parseKey(key: string): [number, string] {
  const sep = key.indexOf(":");
  return [Number(key.slice(0, sep)), key.slice(sep + 1)];
}

const filteredMembers = computed(() => {
  const q = search.value.trim().toLowerCase();
  if (!q) return members.value;
  return members.value.filter(
    (m) =>
      m.display_name.toLowerCase().includes(q) ||
      m.username.toLowerCase().includes(q) ||
      m.department_name.toLowerCase().includes(q),
  );
});

const dateRangeLabel = computed(() => {
  if (!periods.value.length) return "暂无周期";
  const first = periods.value[0];
  const last = periods.value[periods.value.length - 1];
  return `${first.start_date} 至 ${last.end_date} · 共 ${members.value.length} 名成员 · ${periods.value.length} 周`;
});

const savingCount = computed(() => Object.values(cellStates).filter((s) => s === "saving").length);
const dirtyCount = computed(() => Object.values(cellStates).filter((s) => s === "dirty").length);
const errorKeys = computed(() => Object.keys(cellStates).filter((k) => cellStates[k] === "error"));

const globalStatus = computed(() => {
  if (errorKeys.value.length) return { kind: "error", text: `${errorKeys.value.length} 格保存失败` };
  if (savingCount.value > 0) return { kind: "saving", text: "保存中…" };
  if (dirtyCount.value > 0) return { kind: "dirty", text: "待保存…" };
  if (lastSavedAt.value) return { kind: "saved", text: `已保存 ${lastSavedAt.value}` };
  return null;
});

function formatNowTime() {
  return new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
  }).format(new Date());
}

function clearMap(obj: Record<string, any>) {
  for (const key of Object.keys(obj)) delete obj[key];
}

function autoResize(el: HTMLTextAreaElement | null) {
  if (!el) return;
  el.style.height = "auto";
  el.style.height = `${Math.max(56, el.scrollHeight)}px`;
}

function resizeAllTextareas() {
  nextTick(() => {
    const root = scrollContainer.value;
    if (!root) return;
    root.querySelectorAll<HTMLTextAreaElement>("textarea.cell-input").forEach(autoResize);
  });
}

async function flushAllPending() {
  for (const [key, timer] of debounceTimers.entries()) {
    clearTimeout(timer);
    debounceTimers.delete(key);
    void saveCell(key);
  }
  if (inFlightSaves.size) {
    await Promise.allSettled(Array.from(inFlightSaves.values()));
  }
}

let sheetReqId = 0;

async function loadSheet(options: { scrollToEnd?: boolean } = {}) {
  const reqId = ++sheetReqId;
  await flushAllPending();
  if (reqId !== sheetReqId) return;
  loading.value = true;
  error.value = "";
  try {
    const params: Record<string, string> = { weeks: weeksMode.value };
    if (anchorDate.value && weeksMode.value !== "all") params.anchor = anchorDate.value;
    if (includePeriodId.value && weeksMode.value !== "all") params.include_period = includePeriodId.value;
    const { data } = await api.get<SheetResponse>("/admin/reports/progress", { params });
    if (reqId !== sheetReqId) return;
    periods.value = data.periods;
    members.value = data.members;
    aiSummaries.value = data.ai_summaries || {};
    anchorDate.value = data.anchor_date;

    clearMap(cellDrafts);
    clearMap(cellVersions);
    clearMap(cellSavedText);
    clearMap(cellStates);
    clearMap(cellErrors);

    for (const [key, entry] of Object.entries(data.entries || {})) {
      cellDrafts[key] = entry.content;
      cellSavedText[key] = entry.content;
      cellVersions[key] = entry.version;
      cellStates[key] = "idle";
    }

    resizeAllTextareas();
    if (options.scrollToEnd) {
      await nextTick();
      if (reqId === sheetReqId && scrollContainer.value) {
        scrollContainer.value.scrollLeft = scrollContainer.value.scrollWidth;
      }
    }
  } catch (e: any) {
    if (reqId === sheetReqId) error.value = e.response?.data?.message || e.message || "成员进度表加载失败";
  } finally {
    if (reqId === sheetReqId) loading.value = false;
  }
}

function onCellInput(memberId: number, periodId: string, event: Event) {
  const target = event.target as HTMLTextAreaElement;
  autoResize(target);
  const key = cellKey(memberId, periodId);
  const value = target.value;
  cellDrafts[key] = value;

  if (value === (cellSavedText[key] ?? "")) {
    const existingTimer = debounceTimers.get(key);
    if (existingTimer) {
      clearTimeout(existingTimer);
      debounceTimers.delete(key);
    }
    if (cellStates[key] !== "saving") cellStates[key] = "idle";
    return;
  }

  cellStates[key] = "dirty";
  delete cellErrors[key];

  const existing = debounceTimers.get(key);
  if (existing) clearTimeout(existing);
  debounceTimers.set(
    key,
    setTimeout(() => {
      debounceTimers.delete(key);
      void saveCell(key);
    }, 750),
  );
}

function onCellBlur(memberId: number, periodId: string) {
  const key = cellKey(memberId, periodId);
  if (activeKey.value === key) activeKey.value = "";
  const timer = debounceTimers.get(key);
  if (timer) {
    clearTimeout(timer);
    debounceTimers.delete(key);
  }
  if ((cellDrafts[key] ?? "") !== (cellSavedText[key] ?? "") || cellStates[key] === "error") {
    void saveCell(key);
  }
}

async function saveCell(key: string) {
  if (inFlightSaves.has(key)) {
    pendingResave.add(key);
    return inFlightSaves.get(key);
  }

  const contentToSave = cellDrafts[key] ?? "";
  const savedSoFar = cellSavedText[key] ?? "";
  if (contentToSave === savedSoFar && cellStates[key] !== "error") {
    cellStates[key] = "idle";
    return;
  }

  const [memberId, periodId] = parseKey(key);
  const expectedVersion = cellVersions[key] ?? 0;
  cellStates[key] = "saving";
  delete cellErrors[key];

  const job = (async () => {
    try {
      const { data } = await api.put<ProgressCellData>("/admin/reports/progress/cell", {
        member_id: memberId,
        period_id: periodId,
        content: contentToSave,
        expected_version: expectedVersion,
      });
      cellVersions[key] = data.version;
      cellSavedText[key] = data.content;
      // 仅当用户在请求期间未继续输入时，将状态标记为已保存
      if ((cellDrafts[key] ?? "") === contentToSave) {
        cellDrafts[key] = data.content;
        cellStates[key] = "saved";
      } else {
        cellStates[key] = "dirty";
      }
      lastSavedAt.value = formatNowTime();
    } catch (e: any) {
      if (e.response?.status === 409 && e.response?.data?.cell) {
        const latest: ProgressCellData = e.response.data.cell;
        cellVersions[key] = latest.version;
        cellSavedText[key] = latest.content;
        cellDrafts[key] = latest.content;
        cellStates[key] = "idle";
        resizeAllTextareas();
        ElMessage.warning(e.response.data.message || "该单元格已被其他管理员更新，已加载最新内容");
      } else {
        cellStates[key] = "error";
        cellErrors[key] = e.response?.data?.message || e.message || "保存失败";
        ElMessage.error(cellErrors[key]);
      }
    } finally {
      inFlightSaves.delete(key);
      if (pendingResave.has(key)) {
        pendingResave.delete(key);
        if ((cellDrafts[key] ?? "") !== (cellSavedText[key] ?? "")) {
          void saveCell(key);
        }
      }
    }
  })();

  inFlightSaves.set(key, job);
  return job;
}

function retryFailedCells() {
  for (const key of errorKeys.value) {
    void saveCell(key);
  }
}

async function applyAiSummary(member: ProgressMember, period: ProgressPeriod) {
  const key = cellKey(member.id, period.id);
  const summary = aiSummaries.value[key]?.summary?.trim();
  if (!summary) return;

  const existing = (cellDrafts[key] ?? "").trim();
  if (existing && existing !== summary) {
    try {
      await ElMessageBox.confirm(
        `将「${member.display_name}」第 ${period.iso_week} 周的 AI 总结填入当前单元格？已有内容将被替换。`,
        "引用 AI 周报总结",
        { confirmButtonText: "替换并保存", cancelButtonText: "取消" },
      );
    } catch {
      return;
    }
  }

  cellDrafts[key] = summary;
  cellStates[key] = "dirty";
  resizeAllTextareas();
  await saveCell(key);
}

async function fillCurrentWeekAiBlanks() {
  const current = periods.value.find((p) => p.is_current) || periods.value[periods.value.length - 1];
  if (!current || batchFilling.value) return;

  const targets = filteredMembers.value
    .map((m) => {
      const key = cellKey(m.id, current.id);
      const summary = aiSummaries.value[key]?.summary?.trim() || "";
      return !(cellDrafts[key] ?? "").trim() && summary ? { key, summary } : null;
    })
    .filter((item): item is { key: string; summary: string } => item !== null);

  if (!targets.length) {
    ElMessage.info(`第 ${current.iso_week} 周没有可自动填入的空白 AI 总结单元格`);
    return;
  }

  batchFilling.value = true;
  let savedCount = 0;
  try {
    for (const { key, summary } of targets) {
      cellDrafts[key] = summary;
      cellStates[key] = "dirty";
      await saveCell(key);
      if ((cellStates[key] as CellSaveState) === "saved") savedCount++;
    }
    resizeAllTextareas();
    if (savedCount === targets.length) {
      ElMessage.success(`已为 ${savedCount} 名成员填入第 ${current.iso_week} 周 AI 总结`);
    } else if (savedCount > 0) {
      ElMessage.warning(`已保存 ${savedCount}/${targets.length} 格，其余单元格请点击重试`);
    }
  } finally {
    batchFilling.value = false;
  }
}

function shiftWindow(deltaWeeks: number) {
  if (weeksMode.value === "all") weeksMode.value = "8";
  const base = anchorDate.value ? new Date(`${anchorDate.value}T00:00:00`) : new Date();
  base.setDate(base.getDate() + deltaWeeks * 7);
  const y = base.getFullYear();
  const m = String(base.getMonth() + 1).padStart(2, "0");
  const d = String(base.getDate()).padStart(2, "0");
  anchorDate.value = `${y}-${m}-${d}`;
  includePeriodId.value = "";
  void loadSheet();
}

function jumpToToday() {
  anchorDate.value = "";
  includePeriodId.value = "";
  void loadSheet({ scrollToEnd: true });
}

function onWeeksModeChange() {
  includePeriodId.value = "";
  void loadSheet({ scrollToEnd: true });
}

async function confirmAddColumn() {
  if (!addColumnDate.value || addingColumn.value) return;
  addingColumn.value = true;
  try {
    const { data } = await api.post<ProgressPeriod>("/admin/reports/progress/columns", {
      date: addColumnDate.value,
    });
    addColumnOpen.value = false;
    includePeriodId.value = data.id;
    addColumnDate.value = "";
    await loadSheet();
    ElMessage.success(`已添加 ${data.iso_year} 年第 ${data.iso_week} 周列`);
  } catch (e: any) {
    ElMessage.error(e.response?.data?.message || e.message || "添加周列失败");
  } finally {
    addingColumn.value = false;
  }
}

function exportExcel() {
  const params = new URLSearchParams({ weeks: weeksMode.value });
  if (anchorDate.value && weeksMode.value !== "all") params.set("anchor", anchorDate.value);
  if (includePeriodId.value && weeksMode.value !== "all") params.set("include_period", includePeriodId.value);
  window.location.href = `/api/v1/admin/reports/progress/export?${params.toString()}`;
}

function focusCellByCoords(rowIndex: number, colIndex: number) {
  const rowCount = filteredMembers.value.length;
  const colCount = periods.value.length;
  if (!rowCount || !colCount) return;
  const r = Math.min(Math.max(rowIndex, 0), rowCount - 1);
  const c = Math.min(Math.max(colIndex, 0), colCount - 1);
  const member = filteredMembers.value[r];
  const period = periods.value[c];
  if (!member || !period) return;
  const target = scrollContainer.value?.querySelector<HTMLTextAreaElement>(
    `textarea[data-cell="${cellKey(member.id, period.id)}"]`,
  );
  if (target) {
    target.focus();
    target.scrollIntoView({ block: "nearest", inline: "nearest" });
  }
}

function onCellKeydown(rowIndex: number, colIndex: number, event: KeyboardEvent) {
  if (event.key === "Tab") {
    event.preventDefault();
    const colCount = periods.value.length;
    const flat = rowIndex * colCount + colIndex + (event.shiftKey ? -1 : 1);
    const total = filteredMembers.value.length * colCount;
    if (flat >= 0 && flat < total) {
      focusCellByCoords(Math.floor(flat / colCount), flat % colCount);
    }
    return;
  }
  if (event.altKey) {
    if (event.key === "ArrowRight") { event.preventDefault(); focusCellByCoords(rowIndex, colIndex + 1); }
    else if (event.key === "ArrowLeft") { event.preventDefault(); focusCellByCoords(rowIndex, colIndex - 1); }
    else if (event.key === "ArrowDown") { event.preventDefault(); focusCellByCoords(rowIndex + 1, colIndex); }
    else if (event.key === "ArrowUp") { event.preventDefault(); focusCellByCoords(rowIndex - 1, colIndex); }
    return;
  }
  if (event.key === "Escape") {
    (event.target as HTMLTextAreaElement).blur();
  }
}

function onBeforeUnload(event: BeforeUnloadEvent) {
  if (savingCount.value > 0 || dirtyCount.value > 0) {
    event.preventDefault();
    event.returnValue = "";
  }
}

onMounted(() => {
  window.addEventListener("beforeunload", onBeforeUnload);
  void loadSheet({ scrollToEnd: true });
});

onBeforeUnmount(() => {
  window.removeEventListener("beforeunload", onBeforeUnload);
  void flushAllPending();
});
</script>

<template>
  <div class="progress-page stack">
    <header class="page-heading">
      <div>
        <h1 class="page-title">成员进度表</h1>
        <p class="page-sub">{{ dateRangeLabel }}</p>
      </div>
      <div class="action-row">
        <button
          v-if="globalStatus?.kind === 'error'"
          type="button"
          class="save-pill error"
          @click="retryFailedCells"
        >
          <AlertTriangle :size="13" />
          {{ globalStatus.text }} · 重试
        </button>
        <span v-else-if="globalStatus" class="save-pill" :class="globalStatus.kind">
          <Loader2 v-if="globalStatus.kind === 'saving'" :size="13" class="spin-icon" />
          <Check v-else-if="globalStatus.kind === 'saved'" :size="13" />
          {{ globalStatus.text }}
        </span>
        <el-button :icon="Download" :disabled="loading || !periods.length" @click="exportExcel">
          导出 Excel
        </el-button>
      </div>
    </header>

    <el-alert v-if="error" type="error" :closable="false">
      <template #title>
        {{ error }} <button type="button" class="link-button" @click="loadSheet()">重试</button>
      </template>
    </el-alert>

    <section class="panel sheet-panel" v-loading="loading" aria-label="成员周进度表">
      <div class="sheet-toolbar">
        <div class="toolbar-left">
          <el-input
            v-model="search"
            clearable
            class="member-search"
            placeholder="搜索成员或部门"
            :prefix-icon="Search"
          />
          <el-select v-model="weeksMode" class="range-select" aria-label="显示周期数" @change="onWeeksModeChange">
            <el-option label="最近 4 周" value="4" />
            <el-option label="最近 8 周" value="8" />
            <el-option label="最近 12 周" value="12" />
            <el-option label="全部已有周" value="all" />
          </el-select>
          <div v-if="weeksMode !== 'all'" class="pager-group">
            <el-button size="small" :icon="ChevronLeft" @click="shiftWindow(-Number(weeksMode))">更早</el-button>
            <el-button size="small" @click="jumpToToday">回到本周</el-button>
            <el-button size="small" @click="shiftWindow(Number(weeksMode))">
              更晚 <ChevronRight :size="14" class="btn-right-icon" />
            </el-button>
          </div>
        </div>
        <div class="toolbar-right">
          <el-button size="small" :icon="Plus" @click="addColumnOpen = true">添加周列</el-button>
          <el-button
            size="small"
            :icon="Sparkles"
            :loading="batchFilling"
            title="将本周已有 AI 总结且空白的单元格填入"
            @click="fillCurrentWeekAiBlanks"
          >
            AI 填入空白格
          </el-button>
        </div>
      </div>

      <div v-if="filteredMembers.length && periods.length" ref="scrollContainer" class="sheet-scroll">
        <table class="excel-grid">
          <thead>
            <tr>
              <th class="corner-cell" scope="col">
                <div class="corner-inner">
                  <span>成员</span>
                  <small>周次与日期</small>
                </div>
              </th>
              <th
                v-for="period in periods"
                :key="period.id"
                scope="col"
                class="week-head"
                :class="{ current: period.is_current }"
              >
                <div class="week-title">
                  <span>{{ period.iso_year }} 第 {{ period.iso_week }} 周</span>
                  <span v-if="period.is_current" class="current-badge">本周</span>
                </div>
                <div class="week-dates">{{ weekRange(period) }}</div>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(member, rIdx) in filteredMembers" :key="member.id">
              <th scope="row" class="member-cell">
                <div class="member-info">
                  <span class="row-num" aria-hidden="true">{{ rIdx + 1 }}</span>
                  <span class="avatar small-avatar" aria-hidden="true">{{ member.display_name.slice(0, 1) }}</span>
                  <div class="member-text">
                    <strong>{{ member.display_name }}</strong>
                    <small>{{ member.department_name || member.username }}</small>
                  </div>
                </div>
              </th>
              <td
                v-for="(period, cIdx) in periods"
                :key="period.id"
                class="data-cell"
                :class="{
                  active: activeKey === cellKey(member.id, period.id),
                  current: period.is_current,
                  saving: cellStates[cellKey(member.id, period.id)] === 'saving',
                  error: cellStates[cellKey(member.id, period.id)] === 'error',
                }"
              >
                <div class="cell-wrap">
                  <textarea
                    class="cell-input"
                    :data-cell="cellKey(member.id, period.id)"
                    :value="cellDrafts[cellKey(member.id, period.id)] ?? ''"
                    :aria-label="`${member.display_name} ${period.iso_year}年第${period.iso_week}周进度`"
                    rows="2"
                    placeholder="点击填写进度…"
                    @focus="activeKey = cellKey(member.id, period.id)"
                    @input="onCellInput(member.id, period.id, $event)"
                    @blur="onCellBlur(member.id, period.id)"
                    @keydown="onCellKeydown(rIdx, cIdx, $event)"
                  />
                  <div class="cell-meta">
                    <span
                      v-if="aiSummaries[cellKey(member.id, period.id)]?.submitted"
                      class="submitted-dot"
                      title="本周已交周报"
                    />
                    <button
                      v-if="aiSummaries[cellKey(member.id, period.id)]?.summary"
                      type="button"
                      class="ai-fill-btn"
                      title="引用当周 AI 周报总结"
                      @mousedown.prevent
                      @click="applyAiSummary(member, period)"
                    >
                      <Sparkles :size="12" />
                      引用 AI
                    </button>
                    <span
                      v-if="cellStates[cellKey(member.id, period.id)] === 'saving'"
                      class="cell-state-tag saving"
                    >
                      保存中…
                    </span>
                    <button
                      v-else-if="cellStates[cellKey(member.id, period.id)] === 'error'"
                      type="button"
                      class="cell-state-tag error"
                      :title="cellErrors[cellKey(member.id, period.id)]"
                      @mousedown.prevent
                      @click="saveCell(cellKey(member.id, period.id))"
                    >
                      重试
                    </button>
                  </div>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-else-if="!loading" class="empty-copy">
        {{ search ? "没有匹配的团队成员。" : "暂无活跃团队成员。" }}
      </p>
    </section>

    <el-dialog v-model="addColumnOpen" title="添加周列" width="360px">
      <el-form label-position="top" @submit.prevent="confirmAddColumn">
        <el-form-item label="选择该周任意一天">
          <el-date-picker
            v-model="addColumnDate"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="请选择日期"
            style="width: 100%"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="addColumnOpen = false">取消</el-button>
        <el-button type="primary" :loading="addingColumn" :disabled="!addColumnDate" @click="confirmAddColumn">
          添加
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.sheet-panel {
  padding: 0;
  overflow: hidden;
}
.sheet-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 12px;
  padding: 14px 18px;
  border-bottom: 1px solid var(--line);
  background: var(--glass-inset);
}
.toolbar-left,
.toolbar-right,
.pager-group {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.member-search {
  width: 210px;
}
.range-select {
  width: 132px;
}
.save-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 11px;
  border: 1px solid transparent;
  border-radius: 99px;
  font-size: 12px;
  font-weight: 600;
  background: #edf2ec;
  color: #475e4e;
}
.save-pill.saved {
  background: #e2f0de;
  color: #215e38;
}
.save-pill.saving,
.save-pill.dirty {
  background: #fbf0d8;
  color: #795719;
}
.save-pill.error {
  background: #fdecec;
  color: #b42318;
  border-color: #f3c1be;
  cursor: pointer;
}
.spin-icon {
  animation: progress-spin 1s linear infinite;
}
.btn-right-icon {
  margin-left: 4px;
}
@keyframes progress-spin {
  to { transform: rotate(360deg); }
}
.sheet-scroll {
  width: 100%;
  max-height: calc(100dvh - 280px);
  min-height: 320px;
  overflow: auto;
  background: rgb(255 255 255 / 78%);
}
.excel-grid {
  width: max-content;
  min-width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  table-layout: fixed;
}
.excel-grid th,
.excel-grid td {
  border-right: 1px solid #d5e0d8;
  border-bottom: 1px solid #d5e0d8;
  vertical-align: top;
  padding: 0;
}
.corner-cell {
  position: sticky;
  left: 0;
  top: 0;
  z-index: 4;
  width: 196px;
  min-width: 196px;
  background: #e5f0e7;
  box-shadow: 2px 1px 0 #c9d8cd;
  text-align: left;
}
.corner-inner {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  padding: 12px 14px;
  font-size: 13px;
  font-weight: 700;
  color: var(--ink);
}
.corner-inner small {
  font-weight: 500;
  color: var(--muted);
}
.week-head {
  position: sticky;
  top: 0;
  z-index: 3;
  width: 248px;
  min-width: 248px;
  padding: 10px 12px !important;
  background: #edf5ef;
  text-align: left;
  box-shadow: 0 1px 0 #c9d8cd;
}
.week-head.current {
  background: #dceddf;
}
.week-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 700;
  color: var(--ink);
}
.week-dates {
  margin-top: 3px;
  font-size: 12px;
  font-weight: 500;
  color: var(--muted);
}
.current-badge {
  padding: 1px 6px;
  border-radius: 99px;
  background: var(--teal);
  color: #fff;
  font-size: 11px;
  font-weight: 600;
}
.member-cell {
  position: sticky;
  left: 0;
  z-index: 2;
  width: 196px;
  min-width: 196px;
  background: #f6faf7;
  box-shadow: 2px 0 0 #d5e0d8;
  text-align: left;
}
.member-info {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 11px 12px;
}
.row-num {
  width: 18px;
  color: #7c8f83;
  font-size: 11px;
  font-weight: 600;
  text-align: right;
  flex-shrink: 0;
}
.small-avatar {
  width: 28px;
  height: 28px;
  border-radius: 8px;
  font-size: 12px;
}
.member-text {
  min-width: 0;
}
.member-text strong {
  display: block;
  font-size: 13.5px;
  font-weight: 650;
  color: var(--ink);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.member-text small {
  display: block;
  margin-top: 2px;
  font-size: 11.5px;
  font-weight: 450;
  color: var(--muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.data-cell {
  width: 248px;
  min-width: 248px;
  background: #ffffff;
  transition: background-color 0.12s ease;
}
.data-cell.current {
  background: #fafdfb;
}
.data-cell:hover {
  background: #f4faf6;
}
.data-cell.active {
  background: #ffffff;
  box-shadow: inset 0 0 0 2px var(--teal);
}
.data-cell.error {
  background: #fff7f7;
  box-shadow: inset 0 0 0 1.5px #d9463e;
}
.cell-wrap {
  display: flex;
  flex-direction: column;
  min-height: 82px;
}
.cell-input {
  width: 100%;
  min-height: 56px;
  padding: 9px 11px 4px;
  border: 0;
  outline: none;
  resize: none;
  overflow: hidden;
  background: transparent;
  color: var(--ink);
  font-size: 13px;
  line-height: 1.55;
  white-space: pre-wrap;
  word-break: break-word;
}
.cell-input::placeholder {
  color: transparent;
  transition: color 0.12s ease;
}
.data-cell:hover .cell-input::placeholder,
.data-cell.active .cell-input::placeholder {
  color: #9ab0a2;
}
.cell-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  min-height: 24px;
  padding: 2px 9px 6px;
  font-size: 11px;
}
.submitted-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #4b9468;
  flex-shrink: 0;
}
.ai-fill-btn {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 1px 6px;
  border: 1px solid #c4dccb;
  border-radius: 4px;
  background: #eef7f1;
  color: #1c5f3f;
  font-size: 11px;
  font-weight: 600;
  opacity: 0;
  pointer-events: none;
  transition: opacity 0.14s ease, background-color 0.12s ease;
}
.data-cell:hover .ai-fill-btn,
.data-cell.active .ai-fill-btn {
  opacity: 1;
  pointer-events: auto;
}
.ai-fill-btn:hover {
  background: #d8ecdf;
}
.cell-state-tag {
  margin-left: auto;
  font-size: 11px;
  font-weight: 600;
}
.cell-state-tag.saving {
  color: #8a641c;
}
.cell-state-tag.error {
  border: 0;
  padding: 1px 6px;
  border-radius: 4px;
  background: #fde2e1;
  color: #b42318;
}
.sheet-foot {
  padding: 10px 18px;
  border-top: 1px solid var(--line);
  background: var(--glass-inset);
  color: var(--muted);
  font-size: 12px;
}
@media (max-width: 780px) {
  .corner-cell,
  .member-cell {
    width: 146px;
    min-width: 146px;
  }
  .week-head,
  .data-cell {
    width: 210px;
    min-width: 210px;
  }
  .member-search {
    width: 100%;
  }
}
</style>

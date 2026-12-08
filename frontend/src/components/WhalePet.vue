<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from "vue";
import { ChevronDown, CornerDownRight, Footprints, MessageCircle, Minus, Moon, Send, Sun, X } from "lucide-vue-next";
import axios from "axios";
import api from "@/utils/api";
import WhalePetArt from "@/components/WhalePetArt.vue";
import {
  AMBIENT_ACTIONS,
  AMBIENT_LINES,
  BONK_LINES,
  CLICK_LINES,
  CLICK_REACTIONS,
  DRAG_LINES,
  petActions,
  pickRandom,
  type PetActionId,
  type PetAnimKey,
} from "@/components/whalePetActions";

interface Turn { question: string; reply: string; error: string }
interface Message { role: "user" | "assistant"; content: string }

const PET_SIZE_DESKTOP = 280;
const PET_SIZE_MOBILE = 180;
const MARGIN = 4;

function petSize() {
  return window.innerWidth <= 600 ? PET_SIZE_MOBILE : PET_SIZE_DESKTOP;
}
function defaultPos() {
  const s = petSize();
  return {
    x: Math.max(MARGIN, window.innerWidth - s - 12),
    y: Math.max(MARGIN, window.innerHeight - s - 6),
  };
}

const open = ref(false);
const compact = ref(false);
const roamEnabled = ref(true);
const sleeping = ref(false);
try { compact.value = localStorage.getItem("weekly.compactPet") === "1"; } catch { /* ignore */ }
try { roamEnabled.value = localStorage.getItem("weekly.petRoam") !== "0"; } catch { /* ignore */ }

const pos = ref(defaultPos());
const facingLeft = ref(false);
const tiltDeg = ref(0);
const squash = ref<"none" | "click" | "land" | "drag">("none");
const currentAnim = ref<PetAnimKey>("idle");
const bubble = ref("");
const menuOpen = ref(false);
const menuPos = ref({ x: 0, y: 0 });

const turns = ref<Turn[]>([]);
const draft = ref("");
const busy = ref(false);
const actionToggle = ref<HTMLButtonElement>();
const showActions = ref(false);
const panel = ref<HTMLElement>();
const input = ref<HTMLTextAreaElement>();
const transcript = ref<HTMLElement>();
let request: AbortController | undefined;

// 物理与交互计时器
let dragging = false;
let movedDuringDrag = false;
let dragStartX = 0;
let dragStartY = 0;
let dragOffsetX = 0;
let dragOffsetY = 0;
let vx = 0;
let vy = 0;
let lastMoveTs = 0;
let flying = false;
let walking = false;
let walkTargetX = 0;
let rafId: number | null = null;
let squashRafId: number | null = null;
let bubbleTimer: ReturnType<typeof setTimeout> | undefined;
let squashTimer: ReturnType<typeof setTimeout> | undefined;
let ambientTimer: ReturnType<typeof setTimeout> | undefined;
let lastClickTs = 0;

function showBubble(text: string, ms = 3600) {
  bubble.value = text;
  if (bubbleTimer) clearTimeout(bubbleTimer);
  bubbleTimer = setTimeout(() => { bubble.value = ""; }, ms);
}

function triggerSquash(kind: "click" | "land" | "drag", ms = 380) {
  squash.value = "none";
  if (squashTimer) { clearTimeout(squashTimer); squashTimer = undefined; }
  if (squashRafId !== null) { cancelAnimationFrame(squashRafId); squashRafId = null; }
  squashRafId = requestAnimationFrame(() => {
    squashRafId = null;
    squash.value = kind;
    if (kind !== "drag") {
      squashTimer = setTimeout(() => { squash.value = "none"; }, ms);
    }
  });
}

function setCompact(value: boolean) {
  compact.value = value;
  try { localStorage.setItem("weekly.compactPet", value ? "1" : "0"); } catch { /* ignore */ }
}

function toggleRoam() {
  roamEnabled.value = !roamEnabled.value;
  try { localStorage.setItem("weekly.petRoam", roamEnabled.value ? "1" : "0"); } catch { /* ignore */ }
  if (!roamEnabled.value && walking) {
    walking = false;
    if (!sleeping.value && !busy.value) currentAnim.value = "idle";
  }
  showBubble(roamEnabled.value ? "自由漫游已开启，我去溜达啦~" : "好哒，我乖乖待在这里不动~");
  menuOpen.value = false;
}

function clampPos() {
  const s = petSize();
  const maxX = Math.max(MARGIN, window.innerWidth - s - MARGIN);
  const maxY = Math.max(MARGIN, window.innerHeight - s - MARGIN);
  pos.value.x = Math.max(MARGIN, Math.min(maxX, pos.value.x));
  pos.value.y = Math.max(MARGIN, Math.min(maxY, pos.value.y));
}

function resetHome() {
  flying = false;
  walking = false;
  tiltDeg.value = 0;
  pos.value = defaultPos();
  facingLeft.value = false;
  if (!sleeping.value && !busy.value) currentAnim.value = "idle";
  menuOpen.value = false;
  showBubble("咻——回到右下角啦！");
}

function toggleSleep() {
  menuOpen.value = false;
  flying = false;
  walking = false;
  if (sleeping.value) {
    sleeping.value = false;
    currentAnim.value = "wake";
    showBubble("唔…早安！我醒啦~");
  } else {
    sleeping.value = true;
    currentAnim.value = "sleep_loop";
    showBubble("晚安，有事戳我叫醒哦… zZZ", 2600);
  }
}

function playAction(id: PetAnimKey) {
  if (sleeping.value) sleeping.value = false;
  walking = false;
  currentAnim.value = id;
}

function selectAction(id: PetActionId) {
  playAction(id);
  showActions.value = false;
  menuOpen.value = false;
  actionToggle.value?.focus({ preventScroll: true });
}

function onAnimEnded(anim: PetAnimKey) {
  if (busy.value) {
    currentAnim.value = "think";
  } else if (sleeping.value) {
    currentAnim.value = "sleep_loop";
  } else if (dragging) {
    currentAnim.value = "drag";
  } else if (walking) {
    currentAnim.value = "walk";
  } else if (anim !== "idle") {
    currentAnim.value = "idle";
  }
}

// ── 物理循环（甩抛反弹 + 底部漫游）──────────────────────────
function ensureLoop() {
  if (rafId !== null) return;
  let prev = performance.now();
  const step = (now: number) => {
    const dt = Math.min(0.04, Math.max(0.008, (now - prev) / 1000));
    prev = now;
    const s = petSize();
    const minX = MARGIN;
    const maxX = Math.max(MARGIN, window.innerWidth - s - MARGIN);
    const minY = MARGIN;
    const maxY = Math.max(MARGIN, window.innerHeight - s - MARGIN);

    if (flying) {
      vy += 1800 * dt; // 重力
      vx *= Math.pow(0.985, dt * 60);
      pos.value.x += vx * dt;
      pos.value.y += vy * dt;
      tiltDeg.value = Math.max(-18, Math.min(18, vx * 0.015));

      let hitWall = false;
      if (pos.value.x < minX) {
        pos.value.x = minX;
        if (Math.abs(vx) > 360) hitWall = true;
        vx = -vx * 0.52;
      } else if (pos.value.x > maxX) {
        pos.value.x = maxX;
        if (Math.abs(vx) > 360) hitWall = true;
        vx = -vx * 0.52;
      }
      if (pos.value.y < minY) {
        pos.value.y = minY;
        vy = -vy * 0.45;
      }
      if (hitWall) {
        currentAnim.value = "bonk";
        showBubble(pickRandom(BONK_LINES), 2800);
      }
      if (pos.value.y >= maxY) {
        pos.value.y = maxY;
        if (Math.abs(vy) > 260) {
          vy = -vy * 0.36;
          vx *= 0.72;
          triggerSquash("land");
        } else {
          flying = false;
          vx = 0;
          vy = 0;
          tiltDeg.value = 0;
          triggerSquash("land");
          if (currentAnim.value === "drag") currentAnim.value = "land";
        }
      }
    } else if (walking) {
      const dx = walkTargetX - pos.value.x;
      const speed = 74;
      if (Math.abs(dx) <= speed * dt + 2) {
        pos.value.x = walkTargetX;
        walking = false;
        if (!sleeping.value && !busy.value) currentAnim.value = "idle";
      } else {
        const dir = dx > 0 ? 1 : -1;
        // 开心小跑原动画默认朝左，向右跑时镜像翻转使其与行进方向一致
        facingLeft.value = dir > 0;
        pos.value.x = Math.max(minX, Math.min(maxX, pos.value.x + dir * speed * dt));
      }
    }

    if (flying || walking) {
      rafId = requestAnimationFrame(step);
    } else {
      rafId = null;
    }
  };
  rafId = requestAnimationFrame(step);
}

// ── 指针交互（点击 / 双击 / 拖拽甩抛）──────────────────────
function onPointerDown(event: PointerEvent) {
  if (event.button !== 0 || compact.value) return;
  menuOpen.value = false;
  dragging = true;
  movedDuringDrag = false;
  flying = false;
  walking = false;
  dragStartX = event.clientX;
  dragStartY = event.clientY;
  dragOffsetX = event.clientX - pos.value.x;
  dragOffsetY = event.clientY - pos.value.y;
  vx = 0;
  vy = 0;
  lastMoveTs = performance.now();
  (event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
}

function onPointerMove(event: PointerEvent) {
  if (!dragging) return;
  const dist = Math.hypot(event.clientX - dragStartX, event.clientY - dragStartY);
  if (!movedDuringDrag && dist > 6) {
    movedDuringDrag = true;
    if (sleeping.value) sleeping.value = false;
    currentAnim.value = "drag";
    triggerSquash("drag");
    if (Math.random() < 0.45) showBubble(pickRandom(DRAG_LINES), 2000);
  }
  if (!movedDuringDrag) return;
  const now = performance.now();
  const dt = Math.max(0.008, (now - lastMoveTs) / 1000);
  const nextX = event.clientX - dragOffsetX;
  const nextY = event.clientY - dragOffsetY;
  vx = 0.6 * vx + 0.4 * ((nextX - pos.value.x) / dt);
  vy = 0.6 * vy + 0.4 * ((nextY - pos.value.y) / dt);
  facingLeft.value = vx > 40 ? true : vx < -40 ? false : facingLeft.value;
  tiltDeg.value = Math.max(-16, Math.min(16, vx * 0.012));
  pos.value.x = nextX;
  pos.value.y = nextY;
  clampPos();
  lastMoveTs = now;
}

function onPointerUp(event: PointerEvent) {
  if (!dragging) return;
  dragging = false;
  squash.value = "none";
  try { (event.currentTarget as HTMLElement).releasePointerCapture(event.pointerId); } catch { /* ignore */ }

  if (movedDuringDrag) {
    const s = petSize();
    const maxY = Math.max(MARGIN, window.innerHeight - s - MARGIN);
    const speed = Math.hypot(vx, vy);
    if (pos.value.y < maxY - 4 || speed > 160) {
      flying = true;
      vx = Math.max(-1400, Math.min(1400, vx));
      vy = Math.max(-1200, Math.min(1200, vy));
      ensureLoop();
    } else {
      tiltDeg.value = 0;
      currentAnim.value = "land";
      triggerSquash("land");
    }
    return;
  }

  // 单击 / 双击判定
  const now = Date.now();
  if (now - lastClickTs < 280) {
    lastClickTs = 0;
    void toggleChat();
    return;
  }
  lastClickTs = now;

  if (sleeping.value) {
    toggleSleep();
    return;
  }
  triggerSquash("click");
  if (!busy.value) {
    currentAnim.value = pickRandom(CLICK_REACTIONS);
  }
  showBubble(pickRandom(CLICK_LINES));
}

function onContextMenu(event: MouseEvent) {
  if (compact.value) return;
  event.preventDefault();
  const menuW = 168;
  const menuH = 260;
  menuPos.value = {
    x: Math.min(window.innerWidth - menuW - 8, Math.max(8, event.clientX)),
    y: Math.min(window.innerHeight - menuH - 8, Math.max(8, event.clientY)),
  };
  menuOpen.value = true;
}

function closeMenuGlobal() {
  if (menuOpen.value) menuOpen.value = false;
}

// ── 自主漫游与随机日常动作 ──────────────────────────────────
function scheduleAmbient() {
  if (ambientTimer) clearTimeout(ambientTimer);
  const delay = 18000 + Math.floor(Math.random() * 14000);
  ambientTimer = setTimeout(() => {
    if (!compact.value && !open.value && !sleeping.value && !busy.value && !dragging && !flying && !walking && !document.hidden) {
      const s = petSize();
      const maxX = Math.max(MARGIN, window.innerWidth - s - MARGIN);
      const roll = Math.random();
      if (roamEnabled.value && roll < 0.45 && maxX > MARGIN + 120) {
        // 沿屏幕底部漫游
        pos.value.y = Math.max(MARGIN, window.innerHeight - s - MARGIN);
        const target = MARGIN + Math.floor(Math.random() * (maxX - MARGIN));
        if (Math.abs(target - pos.value.x) > 80) {
          walkTargetX = target;
          walking = true;
          currentAnim.value = "walk";
          ensureLoop();
        }
      } else if (roll < 0.85) {
        currentAnim.value = pickRandom(AMBIENT_ACTIONS);
        if (Math.random() < 0.4) showBubble(pickRandom(AMBIENT_LINES), 3400);
      } else {
        showBubble(pickRandom(AMBIENT_LINES), 3400);
      }
    }
    scheduleAmbient();
  }, delay);
}

// ── AI 对话逻辑 ──────────────────────────────────────────────
async function scrollToLatest() {
  await nextTick();
  if (transcript.value) transcript.value.scrollTop = transcript.value.scrollHeight;
}
async function closeChat() {
  showActions.value = false;
  open.value = false;
}
function onEscape() {
  if (menuOpen.value) menuOpen.value = false;
  else if (showActions.value) showActions.value = false;
  else if (open.value) void closeChat();
}
async function toggleChat() {
  menuOpen.value = false;
  if (open.value) return closeChat();
  if (compact.value) setCompact(false);
  if (sleeping.value) sleeping.value = false;
  walking = false;
  open.value = true;
  await scrollToLatest();
  const target = window.matchMedia("(pointer: coarse)").matches ? panel.value : input.value;
  target?.focus({ preventScroll: true });
}
function minimize() {
  menuOpen.value = false;
  flying = false;
  walking = false;
  setCompact(true);
  void closeChat();
}

function contextFor(question: string): Message[] {
  const messages: Message[] = [{ role: "user", content: question }];
  let length = Array.from(question).length;
  for (let i = turns.value.length - 1; i >= 0 && messages.length < 9; i--) {
    const turn = turns.value[i]!;
    if (!turn.reply) continue;
    length += Array.from(turn.question).length + Array.from(turn.reply).length;
    if (length > 6000) break;
    messages.unshift({ role: "user", content: turn.question }, { role: "assistant", content: turn.reply });
  }
  return messages;
}

async function ask(retry = false) {
  if (busy.value) return;
  const previous = turns.value.at(-1);
  if (retry) {
    if (!previous?.error) return;
    previous.error = "";
  } else {
    const question = draft.value.trim();
    if (!question || question.length > 2000) return;
    turns.value.push({ question, reply: "", error: "" });
    draft.value = "";
  }
  const turn = turns.value.at(-1)!;
  const controller = new AbortController();
  request = controller;
  busy.value = true;
  currentAnim.value = "think";
  void scrollToLatest();
  try {
    const { data } = await api.post<{ reply: string }>("/pet/chat", { messages: contextFor(turn.question) },
      { signal: controller.signal, timeout: 125000 });
    if (typeof data.reply !== "string" || !data.reply.trim()) throw new Error("Empty reply");
    turn.reply = data.reply.trim();
    currentAnim.value = "reply";
  } catch (err) {
    if (controller.signal.aborted) return;
    const detail = axios.isAxiosError<{ message?: string }>(err) ? err.response?.data?.message : "";
    turn.error = detail || "暂时没有收到回复，请稍后重试。";
    currentAnim.value = "idle";
  } finally {
    request = undefined;
    busy.value = false;
    void scrollToLatest();
  }
}

function onEnter(event: KeyboardEvent) {
  if (event.shiftKey || event.isComposing || event.keyCode === 229) return;
  event.preventDefault();
  void ask();
}

const viewportW = ref(typeof window !== "undefined" ? window.innerWidth : 1280);
const viewportH = ref(typeof window !== "undefined" ? window.innerHeight : 800);

const petStyle = computed(() => {
  const s = viewportW.value <= 600 ? PET_SIZE_MOBILE : PET_SIZE_DESKTOP;
  return {
    left: `${pos.value.x}px`,
    top: `${pos.value.y}px`,
    width: `${s}px`,
    height: `${s}px`,
  };
});

const chatStyle = computed(() => {
  const vw = viewportW.value;
  const vh = viewportH.value;
  const w = Math.min(340, vw - 24);
  const s = vw <= 600 ? PET_SIZE_MOBILE : PET_SIZE_DESKTOP;
  const preferredLeft = pos.value.x + s - w;
  const left = Math.max(12, Math.min(vw - w - 12, preferredLeft));
  const bottom = Math.max(16, vh - pos.value.y + 10);
  const placeBelow = bottom > vh - 280;
  return placeBelow
    ? { left: `${left}px`, top: `${Math.min(vh - 320, pos.value.y + s + 8)}px`, width: `${w}px` }
    : { left: `${left}px`, bottom: `${bottom}px`, width: `${w}px` };
});

function onResize() {
  viewportW.value = window.innerWidth;
  viewportH.value = window.innerHeight;
  clampPos();
}

onMounted(() => {
  pos.value = defaultPos();
  window.addEventListener("resize", onResize);
  window.addEventListener("click", closeMenuGlobal);
  scheduleAmbient();
});

onBeforeUnmount(() => {
  request?.abort();
  if (rafId !== null) cancelAnimationFrame(rafId);
  if (squashRafId !== null) cancelAnimationFrame(squashRafId);
  if (bubbleTimer) clearTimeout(bubbleTimer);
  if (squashTimer) clearTimeout(squashTimer);
  if (ambientTimer) clearTimeout(ambientTimer);
  window.removeEventListener("resize", onResize);
  window.removeEventListener("click", closeMenuGlobal);
});
</script>

<template>
  <aside class="whale-pet-layer" aria-label="大肥鱼桌宠" @keydown.esc="onEscape">
    <!-- 紧凑收起态 -->
    <button
      v-if="compact"
      type="button"
      class="pet-compact-btn"
      title="唤醒大肥鱼桌宠"
      aria-label="唤醒大肥鱼桌宠"
      @click="setCompact(false)"
    >
      <MessageCircle :size="20" />
    </button>

    <!-- 自由移动桌宠本体 -->
    <div
      v-else
      class="pet-actor"
      :style="petStyle"
      title="单击互动 · 双击聊天 · 拖拽甩抛 · 右键菜单"
      @pointerdown="onPointerDown"
      @pointermove="onPointerMove"
      @pointerup="onPointerUp"
      @pointercancel="onPointerUp"
      @contextmenu="onContextMenu"
    >
      <Transition name="pet-bubble">
        <div v-if="bubble && !open" class="speech-bubble" role="status">{{ bubble }}</div>
      </Transition>
      <WhalePetArt
        :anim="currentAnim"
        :facing-left="facingLeft"
        :tilt-deg="tiltDeg"
        :squash="squash"
        @ended="onAnimEnded"
      />
      <button
        v-if="!open"
        type="button"
        class="pet-minimize"
        aria-label="收起桌宠"
        title="收起桌宠"
        @pointerdown.stop
        @click.stop="minimize"
      >
        <Minus :size="13" />
      </button>
    </div>

    <!-- 右键快捷菜单 -->
    <div v-if="menuOpen" class="pet-context-menu" :style="{ left: menuPos.x + 'px', top: menuPos.y + 'px' }" @click.stop>
      <button type="button" @click="toggleChat"><MessageCircle :size="14" />和大肥鱼聊天</button>
      <div class="menu-divider"></div>
      <div class="menu-subgrid">
        <button v-for="a in petActions" :key="a.id" type="button" @click="selectAction(a.id)">{{ a.label }}</button>
      </div>
      <div class="menu-divider"></div>
      <button type="button" @click="toggleSleep">
        <Sun v-if="sleeping" :size="14" /><Moon v-else :size="14" />{{ sleeping ? "叫醒大肥鱼" : "让它睡觉" }}
      </button>
      <button type="button" @click="toggleRoam"><Footprints :size="14" />{{ roamEnabled ? "暂停自由漫游" : "开启自由漫游" }}</button>
      <button type="button" @click="resetHome"><CornerDownRight :size="14" />回到右下角</button>
      <button type="button" @click="minimize"><Minus :size="14" />收起桌宠</button>
    </div>

    <!-- AI 对话面板 -->
    <Transition name="pet-panel">
      <section v-if="open" id="whale-pet-dialog" ref="panel" class="pet-chat" :style="chatStyle" role="dialog"
        aria-labelledby="whale-pet-title" tabindex="-1">
        <header class="pet-head">
          <h2 id="whale-pet-title">大肥鱼</h2>
          <button ref="actionToggle" type="button" class="pet-action-toggle" :aria-expanded="showActions"
            :aria-controls="showActions ? 'whale-pet-actions' : undefined" @click="showActions = !showActions">
            换个动作 <ChevronDown :size="13" aria-hidden="true" />
          </button>
          <button class="pet-icon" type="button" aria-label="关闭对话" title="关闭对话" @click="closeChat"><X :size="15" /></button>
        </header>
        <div v-if="showActions" id="whale-pet-actions" class="pet-actions" role="group" aria-label="选择桌宠动作">
          <button v-for="action in petActions" :key="action.id" type="button" @click="selectAction(action.id)">
            {{ action.label }}
          </button>
        </div>
        <div ref="transcript" class="pet-transcript" role="log" aria-label="聊天记录" aria-live="polite" tabindex="0">
          <p v-if="!turns.length" class="pet-bubble">今天想聊些什么？（双击我就能随时打开对话，右键可以点播动作哦~）</p>
          <div v-for="(turn, index) in turns" :key="index" class="pet-turn">
            <p class="pet-bubble from-user"><span class="sr-only">你：</span>{{ turn.question }}</p>
            <p v-if="turn.reply" class="pet-bubble"><span class="sr-only">大肥鱼：</span>{{ turn.reply }}</p>
            <div v-else-if="turn.error" class="pet-failure">
              {{ turn.error }}
              <button v-if="index === turns.length - 1" type="button" class="retry" @click="ask(true)">重试</button>
            </div>
            <span v-else class="pet-thinking" role="status">正在思考…</span>
          </div>
        </div>
        <form class="pet-composer" @submit.prevent="ask()">
          <textarea ref="input" v-model="draft" aria-label="给大肥鱼发消息" placeholder="给大肥鱼发消息…"
            rows="2" maxlength="2000" @keydown.enter="onEnter"></textarea>
          <button class="pet-send" type="submit" title="发送" aria-label="发送消息" :disabled="busy || !draft.trim()">
            <Send :size="15" />
          </button>
        </form>
        <footer>
          <a href="https://github.com/PC2005-cloud/dsh-pet" target="_blank" rel="noopener">动画素材源自 dsh-pet (MIT)</a>
        </footer>
      </section>
    </Transition>
  </aside>
</template>

<style scoped>
.whale-pet-layer {
  position: fixed;
  inset: 0;
  z-index: 20;
  pointer-events: none;
}
.pet-compact-btn {
  position: fixed;
  right: max(16px, env(safe-area-inset-right));
  bottom: max(14px, env(safe-area-inset-bottom));
  pointer-events: auto;
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  border-radius: 50%;
  border: 1px solid rgb(255 255 255 / 78%);
  background: #ecf5ed;
  color: #28583f;
  font-size: 20px;
  box-shadow: 0 3px 12px #183b3033;
  cursor: pointer;
}
.pet-actor {
  position: fixed;
  pointer-events: auto;
  cursor: grab;
  touch-action: none;
  user-select: none;
}
.pet-actor:active { cursor: grabbing; }
.speech-bubble {
  position: absolute;
  bottom: calc(100% + 4px);
  left: 50%;
  transform: translateX(-50%);
  width: max-content;
  max-width: 210px;
  padding: 7px 11px;
  border-radius: 12px;
  background: rgb(255 255 255 / 94%);
  color: #1e3b2e;
  border: 1px solid rgb(31 110 88 / 22%);
  box-shadow: 0 6px 18px rgb(16 42 32 / 16%);
  font-size: 12.5px;
  line-height: 1.45;
  text-align: center;
  pointer-events: none;
}
.speech-bubble::after {
  content: "";
  position: absolute;
  top: 100%;
  left: 50%;
  transform: translateX(-50%);
  border: 6px solid transparent;
  border-top-color: rgb(255 255 255 / 94%);
}
.pet-minimize {
  position: absolute;
  top: 2px;
  right: 2px;
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  padding: 0;
  border-radius: 50%;
  border: 1px solid rgb(255 255 255 / 78%);
  background: #ecf5ed;
  color: #28583f;
  font-size: 12px;
  box-shadow: 0 2px 8px #183b302e;
  cursor: pointer;
  transition: opacity 0.15s ease;
}
@media (hover: hover) {
  .pet-actor:not(:hover) .pet-minimize { opacity: 0; }
}
.pet-context-menu {
  position: fixed;
  z-index: 30;
  pointer-events: auto;
  width: 172px;
  padding: 6px;
  border-radius: 12px;
  background: rgb(248 252 249 / 96%);
  border: 1px solid rgb(31 110 88 / 20%);
  box-shadow: 0 12px 32px rgb(14 40 30 / 22%);
  backdrop-filter: blur(14px);
  display: grid;
  gap: 2px;
}
.pet-context-menu > button {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  padding: 7px 9px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: #1f3d2f;
  font-size: 13px;
  text-align: left;
  cursor: pointer;
}
.pet-context-menu > button:hover { background: #dff0e5; }
.menu-divider { height: 1px; background: #1f6e581e; margin: 4px 2px; }
.menu-subgrid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 4px;
  padding: 2px;
}
.menu-subgrid button {
  padding: 5px 4px;
  border: 1px solid #c7dad0;
  border-radius: 6px;
  background: rgb(255 255 255 / 78%);
  color: #214a37;
  font-size: 12px;
  cursor: pointer;
}
.menu-subgrid button:hover { background: #dff0e5; border-color: #7ca890; }

.pet-chat {
  position: fixed;
  z-index: 25;
  pointer-events: auto;
  display: flex;
  flex-direction: column;
  max-height: min(440px, calc(100dvh - 140px));
  min-height: 0;
  color: #22392f;
  background: rgb(245 251 246 / 94%);
  border: 1px solid var(--glass-edge);
  border-radius: 19px;
  box-shadow: 0 14px 48px -12px #102f254d, inset 0 1px 0 white;
  -webkit-backdrop-filter: var(--glass-filter);
  backdrop-filter: var(--glass-filter);
  overflow: hidden;
}
.pet-head { display: flex; flex: none; align-items: center; gap: 6px; padding: 12px 12px 10px 16px; border-bottom: 1px solid #48634d24; }
.pet-head h2 { flex: 1; font-size: 16px; line-height: 1.4; margin: 0; }
.pet-action-toggle { display: inline-flex; align-items: center; gap: 5px; padding: 6px 9px; border: 1px solid #a5bbac; border-radius: 8px; color: #2a5540; background: transparent; font-size: 12px; cursor: pointer; }
.pet-action-toggle svg { transition: transform 0.16s ease; }
.pet-action-toggle[aria-expanded="true"] svg { transform: rotate(180deg); }
.pet-actions { display: grid; flex: none; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; padding: 10px 12px; border-bottom: 1px solid #48634d24; }
.pet-actions button { padding: 7px 2px; border: 1px solid #c4d6c9; border-radius: 8px; background: rgb(255 255 255 / 70%); color: #234a33; font-size: 13px; cursor: pointer; }
.pet-actions button:hover, .pet-action-toggle:hover { background: #deecdf; }
.pet-thinking, .pet-chat footer a { color: #4d6456; font-size: 12px; }
.pet-icon, .pet-send { display: grid; place-items: center; border: 0; padding: 0; cursor: pointer; }
.pet-icon { width: 32px; height: 32px; background: transparent; color: #3a574a; border-radius: 8px; font-size: 16px; }
.pet-icon:hover { background: #deecdf; }
.pet-transcript { display: flex; flex-direction: column; gap: 12px; min-height: 0; padding: 14px 16px; overflow: auto; overscroll-behavior: contain; max-height: 260px; }
.pet-turn { display: flex; flex-direction: column; align-items: flex-start; gap: 9px; }
.pet-bubble { width: fit-content; max-width: 95%; margin: 0; padding: 9px 12px; border-radius: 12px 12px 12px 3px; background: #fff; font-size: 14px; line-height: 1.6; white-space: pre-wrap; overflow-wrap: anywhere; }
.from-user { align-self: flex-end; border-radius: 12px 12px 3px 12px; background: #dcecdf; color: #19442e; }
.pet-failure { color: #8c3e30; font-size: 13px; line-height: 1.6; overflow-wrap: anywhere; }
.retry { margin-left: 4px; padding: 3px; color: #205539; background: none; border: 0; text-decoration: underline; cursor: pointer; }
.pet-composer { flex: none; display: flex; align-items: flex-end; gap: 6px; margin: 0 12px; padding: 6px; border: 1px solid #afc7b6; border-radius: 13px; background: #fff; }
.pet-composer:focus-within { border-color: #45845f; box-shadow: 0 0 0 2px #45845f29; }
.pet-composer textarea { flex: 1; min-width: 0; border: 0; outline: 0; padding: 4px; border-radius: 6px; color: #233c32; background: transparent; line-height: 1.4; font-size: 14px; resize: none; }
.pet-send { width: 34px; height: 34px; flex: none; border-radius: 10px; background: #245f44; color: white; font-size: 17px; }
.pet-send:disabled { background: #dee8df; color: #647d6c; cursor: not-allowed; }
.pet-chat footer { padding: 4px 16px 8px; text-align: right; }
.pet-chat footer a { text-decoration: none; }
.pet-chat footer a:hover { text-decoration: underline; }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }

.pet-bubble-enter-active, .pet-bubble-leave-active { transition: opacity 0.18s ease, transform 0.18s ease; }
.pet-bubble-enter-from, .pet-bubble-leave-to { opacity: 0; transform: translateX(-50%) translateY(6px); }
.pet-panel-enter-active, .pet-panel-leave-active { transition: opacity 0.16s, transform 0.16s; }
.pet-panel-enter-from, .pet-panel-leave-to { opacity: 0; transform: translateY(6px); }
</style>

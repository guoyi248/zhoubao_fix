export type PetAnimKey =
  | "idle"
  | "drag"
  | "land"
  | "bonk"
  | "walk"
  | "click_wave"
  | "click_giggle"
  | "click_tsundere"
  | "think"
  | "reply"
  | "sleep_loop"
  | "wake"
  | "code"
  | "snack"
  | "hotpot"
  | "dance"
  | "cat"
  | "stretch";

export interface PetAnimSpec {
  src: string;
  loop: boolean;
  label: string;
}

export const PET_ANIMATIONS: Record<PetAnimKey, PetAnimSpec> = {
  idle: { src: "/pet-webm/idle.webm", loop: true, label: "待机" },
  drag: { src: "/pet-webm/drag.webm", loop: true, label: "拎起来" },
  land: { src: "/pet-webm/land.webm", loop: false, label: "落地缓冲" },
  bonk: { src: "/pet-webm/bonk.webm", loop: false, label: "撞墙眩晕" },
  walk: { src: "/pet-webm/walk.webm", loop: true, label: "开心小跑" },
  click_wave: { src: "/pet-webm/click-wave.webm", loop: false, label: "元气挥手" },
  click_giggle: { src: "/pet-webm/click-giggle.webm", loop: false, label: "咯咯笑" },
  click_tsundere: { src: "/pet-webm/click-tsundere.webm", loop: false, label: "傲娇生气" },
  think: { src: "/pet-webm/think.webm", loop: true, label: "思考冒泡" },
  reply: { src: "/pet-webm/reply.webm", loop: false, label: "雀跃庆祝" },
  sleep_loop: { src: "/pet-webm/sleep-loop.webm", loop: true, label: "呼呼大睡" },
  wake: { src: "/pet-webm/wake.webm", loop: false, label: "伸懒腰起床" },
  code: { src: "/pet-webm/code.webm", loop: false, label: "写代码" },
  snack: { src: "/pet-webm/snack.webm", loop: false, label: "偷吃零食" },
  hotpot: { src: "/pet-webm/hotpot.webm", loop: false, label: "涮火锅" },
  dance: { src: "/pet-webm/dance.webm", loop: false, label: "可爱宅舞" },
  cat: { src: "/pet-webm/cat.webm", loop: false, label: "撸猫" },
  stretch: { src: "/pet-webm/stretch.webm", loop: false, label: "伸懒腰" },
};

export type PetActionId = "code" | "snack" | "hotpot" | "dance" | "cat" | "stretch" | "click_wave" | "reply";

export const petActions: Array<{ id: PetActionId; label: string }> = [
  { id: "code", label: "写代码" },
  { id: "snack", label: "偷吃零食" },
  { id: "hotpot", label: "涮火锅" },
  { id: "dance", label: "可爱宅舞" },
  { id: "cat", label: "撸猫" },
  { id: "stretch", label: "伸懒腰" },
];

export const AMBIENT_ACTIONS: PetActionId[] = ["code", "snack", "hotpot", "dance", "cat", "stretch"];
export const CLICK_REACTIONS: PetAnimKey[] = ["click_wave", "click_giggle", "click_tsundere"];

export const CLICK_LINES = [
  "干嘛戳我呀~ 双击可以和我聊天哦！",
  "本周周报写完了吗？让我监督一下~",
  "好痒好痒！右键可以点播动作哦~",
  "拖动我可以到处甩着玩，别太用力呀！",
  "科研辛苦啦，记得喝口水休息一下~",
  "今天实验跑通了吗？大肥鱼给你加油！",
];

export const AMBIENT_LINES = [
  "偷偷看看大家周报都写了啥…",
  "伸个懒腰，继续搬砖！",
  "实验数据涨点了没？",
  "组会前记得点一下「预加载全部」哦~",
  "好想吃顿火锅呀…",
  "右键我可以让我睡觉或换动作哦",
];

export const BONK_LINES = [
  "哎哟！撞到屏幕边边了！",
  "头好晕，别甩这么猛呀~",
  "咚！差点把屏幕撞裂了！",
];

export const DRAG_LINES = [
  "哇！起飞啦——",
  "放我下来放我下来！",
  "要把我带去哪里呀？",
];

export function pickRandom<T>(items: readonly T[]): T {
  return items[Math.floor(Math.random() * items.length)]!;
}

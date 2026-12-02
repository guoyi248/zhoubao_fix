/**
 * Motion Design 动效组合式函数
 * - 统一采用 cubic-bezier(0.22, 1, 0.36, 1) 与 GSAP power3.out
 * - 自动尊重 prefers-reduced-motion 并在组件卸载时清理实例
 */
import { onBeforeUnmount, onMounted, ref, watch, type Ref } from "vue";
import gsap from "gsap";

export function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/**
 * 页面首屏元素错峰入场动画（40-70ms stagger，380-520ms duration）
 */
export function useStaggerEntrance(
  containerRef: Ref<HTMLElement | undefined>,
  selector = "[data-stagger]",
) {
  let ctx: gsap.Context | undefined;

  function play() {
    const el = containerRef.value;
    if (!el || prefersReducedMotion()) return;
    ctx?.revert();
    ctx = gsap.context(() => {
      const targets = el.querySelectorAll(selector);
      if (!targets.length) return;
      gsap.fromTo(
        targets,
        { opacity: 0, y: 14 },
        {
          opacity: 1,
          y: 0,
          duration: 0.48,
          stagger: 0.055,
          ease: "power3.out",
          clearProps: "transform,opacity",
        },
      );
    }, el);
  }

  onBeforeUnmount(() => {
    ctx?.revert();
  });

  return { play };
}

/**
 * 统计数字平滑增长动画（Count-up，支持数据更新时平滑过渡）
 */
export function useCountUp(target: Ref<number>, duration = 0.75) {
  const display = ref(target.value);
  let tween: gsap.core.Tween | undefined;
  const proxy = { val: target.value };

  watch(
    target,
    (next) => {
      tween?.kill();
      if (prefersReducedMotion()) {
        proxy.val = next;
        display.value = next;
        return;
      }
      tween = gsap.to(proxy, {
        val: next,
        duration,
        ease: "power3.out",
        onUpdate: () => {
          display.value = Math.round(proxy.val);
        },
      });
    },
    { immediate: true },
  );

  onBeforeUnmount(() => {
    tween?.kill();
  });

  return display;
}

/**
 * 基于 IntersectionObserver 的单次视口进入显影动画（不反复触发）
 */
export function useScrollReveal(
  containerRef: Ref<HTMLElement | undefined>,
  selector = ".reveal-item",
) {
  let observer: IntersectionObserver | undefined;

  function observe() {
    observer?.disconnect();
    const root = containerRef.value;
    if (!root) return;
    const nodes = Array.from(root.querySelectorAll<HTMLElement>(selector));
    if (!nodes.length) return;

    if (prefersReducedMotion() || typeof IntersectionObserver === "undefined") {
      nodes.forEach((n) => n.classList.add("is-revealed"));
      return;
    }

    observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-revealed");
            observer?.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.08, rootMargin: "0px 0px -24px 0px" },
    );

    nodes.forEach((node, index) => {
      if (!node.style.getPropertyValue("--reveal-delay")) {
        node.style.setProperty("--reveal-delay", `${Math.min(index * 50, 250)}ms`);
      }
      observer?.observe(node);
    });
  }

  onMounted(observe);
  onBeforeUnmount(() => observer?.disconnect());

  return { refresh: observe };
}

/**
 * 轻量鼠标跟随环境光（仅在非触控设备启用，不干扰点击与选择）
 */
export function onAmbientMove(event: MouseEvent) {
  if (prefersReducedMotion()) return;
  const target = event.currentTarget as HTMLElement | null;
  if (!target) return;
  const rect = target.getBoundingClientRect();
  target.style.setProperty("--mx", `${event.clientX - rect.left}px`);
  target.style.setProperty("--my", `${event.clientY - rect.top}px`);
}

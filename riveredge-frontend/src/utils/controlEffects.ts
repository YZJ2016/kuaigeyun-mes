/**
 * 页面级控件效果层。
 *
 * 点击光晕与弹窗输入聚焦圈都绘制在 document.body 下，并按控件视口矩形定位；
 * 不依赖目标父容器 overflow，因此不会被弹窗或工具栏裁切。
 */

function readCssColor(value: unknown): string | null {
  if (typeof value !== 'string' || !value) return null;
  if (
    value === '#fff' ||
    value === '#ffffff' ||
    value === 'rgb(255, 255, 255)' ||
    value === 'rgba(255, 255, 255, 1)' ||
    /rgba\((?:\d*,\s*){3}0\)/i.test(value) ||
    /^#(?:[0-9a-f]{3}0|[0-9a-f]{6}00)$/i.test(value) ||
    value === 'transparent' ||
    value === 'canvastext'
  ) {
    return null;
  }
  return value;
}

function getWaveColor(target: HTMLElement, colorSource?: string | null): string {
  const style = getComputedStyle(target);
  if (colorSource) {
    const configured = readCssColor(style[colorSource as keyof CSSStyleDeclaration]);
    if (configured) return configured;
  }
  return (
    readCssColor(style.borderTopColor) ||
    readCssColor(style.borderColor) ||
    readCssColor(style.backgroundColor) ||
    'var(--ant-color-primary, #1677ff)'
  );
}

function nearestOverlayZIndex(target: HTMLElement): number {
  let zIndex = 1;
  let node: HTMLElement | null = target;
  while (node && node !== document.body) {
    const parsed = Number.parseFloat(getComputedStyle(node).zIndex);
    if (Number.isFinite(parsed)) {
      zIndex = Math.max(zIndex, parsed);
    }
    node = node.parentElement;
  }
  return Math.max(2, Math.floor(zIndex) + 1);
}

function copyBorderRadius(target: HTMLElement): string {
  const style = getComputedStyle(target);
  return [
    style.borderTopLeftRadius,
    style.borderTopRightRadius,
    style.borderBottomRightRadius,
    style.borderBottomLeftRadius,
  ].join(' ');
}

type PageWaveInfo = {
  component?: string;
  colorSource?: string | null;
};

/** antd Wave 自定义 effect：固定定位绘制，完整生命周期结束后立即移除。 */
export function showPageLevelWaveEffect(target: HTMLElement, info: PageWaveInfo): void {
  if (info.component === 'Checkbox' && !target.querySelector<HTMLInputElement>('input')?.checked) {
    return;
  }

  const rect = target.getBoundingClientRect();
  if (rect.width <= 0 || rect.height <= 0) return;

  const effect = document.createElement('div');
  effect.className = 'page-level-wave-effect';
  effect.style.left = `${rect.left}px`;
  effect.style.top = `${rect.top}px`;
  effect.style.width = `${rect.width}px`;
  effect.style.height = `${rect.height}px`;
  effect.style.borderRadius = copyBorderRadius(target);
  effect.style.color = getWaveColor(target, info.colorSource);
  effect.style.zIndex = String(nearestOverlayZIndex(target));
  document.body.appendChild(effect);

  const isSmallComponent =
    (info.component === 'Checkbox' || info.component === 'Radio') &&
    target.classList.contains('ant-wave-target');
  const duration = isSmallComponent ? 300 : 480;
  const animation = effect.animate(
    [
      { boxShadow: '0 0 0 0 currentcolor', opacity: 0 },
      { boxShadow: '0 0 0 1.5px currentcolor', opacity: 0.2, offset: 0.18 },
      { boxShadow: '0 0 0 6px currentcolor', opacity: 0 },
    ],
    {
      duration,
      easing: 'cubic-bezier(0.2, 0, 0, 1)',
      fill: 'forwards',
    },
  );
  animation.finished
    .catch(() => undefined)
    .finally(() => {
      effect.remove();
    });
}

function resolveModalControlTarget(target: EventTarget | null): HTMLElement | null {
  if (!(target instanceof HTMLElement) || !target.closest('.ant-modal')) return null;
  const groupControl = target.closest<HTMLElement>(
    '.ant-input-number-group-wrapper, .ant-input-affix-wrapper, .ant-input-textarea-affix-wrapper',
  );
  const control =
    groupControl ||
    target.closest<HTMLElement>('.ant-input-number, .ant-select, .ant-picker, .ant-mentions') ||
    (target.matches('input, textarea') ? target.closest<HTMLElement>('.ant-input') : null);
  if (!control || !control.closest('.ant-modal')) return null;
  return control;
}

let focusRingInstalled = false;

/** 安装弹窗输入控件的页面级聚焦圈；返回卸载函数，重复调用只保留一份监听。 */
export function installPageLevelModalFocusRing(): () => void {
  if (focusRingInstalled) {
    return () => undefined;
  }
  focusRingInstalled = true;

  let ring: HTMLDivElement | null = null;
  let control: HTMLElement | null = null;
  let resizeObserver: ResizeObserver | null = null;
  let mutationObserver: MutationObserver | null = null;

  const removeRing = () => {
    resizeObserver?.disconnect();
    resizeObserver = null;
    mutationObserver?.disconnect();
    mutationObserver = null;
    ring?.remove();
    ring = null;
    control = null;
  };

  const syncRing = () => {
    if (!ring || !control) return;
    if (!control.isConnected || !document.activeElement || !control.contains(document.activeElement)) {
      removeRing();
      return;
    }
    const rect = control.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) {
      removeRing();
      return;
    }
    ring.style.left = `${rect.left}px`;
    ring.style.top = `${rect.top}px`;
    ring.style.width = `${rect.width}px`;
    ring.style.height = `${rect.height}px`;
    ring.style.borderRadius = copyBorderRadius(control);
    ring.style.zIndex = String(nearestOverlayZIndex(control));
  };

  const onFocusIn = (event: FocusEvent) => {
    const nextControl = resolveModalControlTarget(event.target);
    if (!nextControl) return;
    if (control === nextControl && ring) {
      syncRing();
      return;
    }
    removeRing();
    control = nextControl;
    ring = document.createElement('div');
    ring.className = 'page-level-modal-focus-ring';
    ring.setAttribute('aria-hidden', 'true');
    document.body.appendChild(ring);
    if (typeof ResizeObserver !== 'undefined') {
      resizeObserver = new ResizeObserver(syncRing);
      resizeObserver.observe(control);
    }
    // 弹窗可用 ESC、遮罩或程序状态关闭；焦点事件不是所有浏览器都保证先于卸载派发。
    // 只在聚焦圈存在期间观察 DOM 连接关系，卸载后立即清掉覆盖层。
    mutationObserver = new MutationObserver(() => {
      if (control && !control.isConnected) {
        removeRing();
        return;
      }
      syncRing();
    });
    mutationObserver.observe(document.body, { childList: true, subtree: true });
    syncRing();
  };

  const onFocusOut = () => {
    window.requestAnimationFrame(() => {
      if (!control) return;
      const active = document.activeElement;
      if (!active || !control.contains(active)) {
        removeRing();
      }
    });
  };

  const onViewportChange = () => syncRing();

  document.addEventListener('focusin', onFocusIn, true);
  document.addEventListener('focusout', onFocusOut, true);
  document.addEventListener('scroll', onViewportChange, true);
  window.addEventListener('resize', onViewportChange);

  return () => {
    document.removeEventListener('focusin', onFocusIn, true);
    document.removeEventListener('focusout', onFocusOut, true);
    document.removeEventListener('scroll', onViewportChange, true);
    window.removeEventListener('resize', onViewportChange);
    removeRing();
    focusRingInstalled = false;
  };
}

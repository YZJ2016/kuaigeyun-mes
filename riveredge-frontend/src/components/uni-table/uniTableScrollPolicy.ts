/**
 * UniTable 表体纵向滚动唯一决策入口。
 *
 * 与以下配对，页面层不得再手写 scroll.y 或分散判断：
 * - `components/uni-table/index.tsx`（注入 scroll.y / natural-height class）
 * - `components/uni-table/uni-table.less`（natural / scrollY 唯一 CSS 控制面）
 * 列表页表体限高唯一走实测（表头下沿到分页上沿），不再按视口固定扣减。
 */

export interface UniTableScrollPolicyInput {
  /** 白名单：页面显式传入 scroll.y 时由页面接管 */
  allowCustomScrollY: boolean
  /** 页面传入的 scroll.y（allowCustomScrollY 为 true 时生效） */
  restTableScrollY?: unknown
  /** 始终占满视口剩余高度（非报表；报表走 uniReportScrollPolicy） */
  fillViewportBody?: boolean
  /** 报表账表：不参与列表页 pageSize / vh 公式，限高只走 uniReportScrollPolicy */
  reportLayout?: boolean
  virtualized: boolean
  restTableVirtual: boolean
  /** 当前页表格行数（树表为根节点数） */
  tableDataLength: number
  /** 当前分页大小 */
  currentPageSize: number
  /** 列表 request 进行中：满页时保持限高，避免 natural ↔ scroll.y 来回切；未装满/空表保持 natural，避免纵条闪现后消失 */
  requestInFlight?: boolean
}

/**
 * 是否使用 natural-height（不注入 scroll.y，关闭表体纵向滚动）。
 *
 * 规则：当前页未装满或空表 → 优先 natural-height；若实测内容高度超出视口，
 * 由 UniTable 的 `viewportScrollForced` 补开 scroll.y（见 measureTableBodyOverflowsViewport）。
 */
export function shouldUseUniTableNaturalHeight(input: UniTableScrollPolicyInput): boolean {
  if (input.reportLayout) return true
  if (input.fillViewportBody) return false
  if (input.allowCustomScrollY) return false
  if (input.virtualized || input.restTableVirtual) return false

  const pageSparse =
    input.tableDataLength === 0 || input.tableDataLength < input.currentPageSize

  if (input.requestInFlight) {
    // 满页刷新：保持 scroll.y，避免加载中塌成 natural 再撑回限高。
    // 空表/未装满：保持 natural，避免先闪出 overflow-y:scroll 空槽再关掉。
    // tableDataLength 在 UniTable 层已与 tbody 实测行数取 min，避免 ProTable 已空表仍按满页限高裁掉分页。
    return pageSparse
  }

  if (pageSparse) {
    return true
  }

  return false
}

/** 是否向 ProTable 注入 scroll.y（限高模式） */
export function shouldEnableUniTableBodyScrollY(input: UniTableScrollPolicyInput): boolean {
  if (input.reportLayout) return false
  if (input.fillViewportBody) return true
  if (input.allowCustomScrollY && input.restTableScrollY != null) return true
  if (input.virtualized || input.restTableVirtual) return true
  return !shouldUseUniTableNaturalHeight(input)
}

const VIEWPORT_SCROLL_MIN_AVAILABLE_PX = 80
/** 分页尚未挂载时的占位（mini 行高 + margin-block 16×2） */
const FILL_VIEWPORT_PAGINATION_BLOCK_FALLBACK_PX = 56

function measureElementHeight(el: Element | null | undefined): number {
  if (!el) return 0
  return el.getBoundingClientRect().height
}

/**
 * 表格自身进入浏览器全屏时的表体限高。
 * 全屏元素已盖住顶栏和页签，不能再走页面 `100vh - offset`；只扣全屏元素内部的工具栏、表头、合计和分页。
 */
export function measureUniTableFullscreenBodyScrollY(
  container: HTMLElement | null,
): number | undefined {
  if (!container || typeof document === 'undefined') return undefined
  const fullscreen = document.fullscreenElement
  if (!(fullscreen instanceof HTMLElement)) return undefined
  if (fullscreen !== container && !container.contains(fullscreen)) return undefined
  return measureFillViewportTableBodyScrollY(fullscreen)
}

/** 含 margin-block 的占位高度（分页区须计入 margin，否则 scroll.y 过大裁切分页） */
function measureElementBlockHeight(el: Element | null | undefined): number {
  if (!el || !(el instanceof HTMLElement)) return 0
  const style = getComputedStyle(el)
  const marginTop = parseFloat(style.marginTop) || 0
  const marginBottom = parseFloat(style.marginBottom) || 0
  return el.getBoundingClientRect().height + marginTop + marginBottom
}

/**
 * fillViewportBody：按 UniTable 容器实测高度扣减工具栏/表头/吸底合计/分页，得到 scroll.y。
 * 避免 100vh 扣减未计入报表标题区与合计行导致分页挤出视口。
 */
export function measureFillViewportTableBodyScrollY(root: HTMLElement | null): number | undefined {
  if (!root) return undefined
  const total = root.clientHeight
  if (total <= 0) return undefined

  const wrapper = root.querySelector('.ant-table-wrapper') as HTMLElement | null
  if (!wrapper) return undefined

  let chrome = 0
  // 搜索行含 margin-block：其 16px 下间距是真实占位，漏算会把分页挤出卡底
  chrome += measureElementBlockHeight(root.querySelector('.pro-table-button-container'))
  chrome += measureElementHeight(root.querySelector('.ant-pro-table-list-toolbar'))

  const card = root.querySelector('.ant-pro-card') as HTMLElement | null
  if (card) {
    // border-box 卡片外框的上下边框不含在 card-body 高度内，须单独计分
    const cardStyle = getComputedStyle(card)
    chrome +=
      (parseFloat(cardStyle.borderTopWidth) || 0) +
      (parseFloat(cardStyle.borderBottomWidth) || 0)
  }

  const cardBody = root.querySelector('.ant-pro-card-body') as HTMLElement | null
  if (cardBody) {
    const style = getComputedStyle(cardBody)
    chrome += parseFloat(style.paddingTop) + parseFloat(style.paddingBottom)
  }

  chrome += measureElementHeight(wrapper.querySelector('.ant-table-header'))
  chrome += measureElementHeight(wrapper.querySelector('.ant-table-summary'))
  // 表格外框上下边框不含在表头/表体高度内
  const tableContainer = wrapper.querySelector('.ant-table-container') as HTMLElement | null
  if (tableContainer) {
    const tableStyle = getComputedStyle(tableContainer)
    chrome +=
      (parseFloat(tableStyle.borderTopWidth) || 0) +
      (parseFloat(tableStyle.borderBottomWidth) || 0)
  }
  const pager = root.querySelector('.ant-table-pagination')
  chrome += pager
    ? measureElementBlockHeight(pager)
    : FILL_VIEWPORT_PAGINATION_BLOCK_FALLBACK_PX

  // 分页自身的 margin-block 已计入 chrome（其下 16px 即规范下边距）。
  // chrome 各项已量全，向下取整自带亚像素冗余，不再叠加 gap / slack，否则卡底空白超过规范 16px。
  return Math.max(VIEWPORT_SCROLL_MIN_AVAILABLE_PX, Math.floor(total - chrome))
}

/**
 * 实测表体是否超出可视区域（多行单元格、树表展开等）。
 * 返回 true 时应由 UniTable 强制开启 scroll.y。
 *
 * 限高后 antd 拆成 header/body 两张表：第一张 `.ant-table-tbody` 可能是表头占位，
 * 必须量 `.ant-table-body` 内的 tbody / scrollHeight。即便量准，调用方也不得
 * 在已限高时仅凭一次 false 关回 natural（列宽/loading 重跑会形成 React #185）。
 */
/** 表格外吸底合计行占用高度（`Table.Summary fixed`） */
export function measureTableFixedSummaryChromePx(root: HTMLElement | null): number {
  if (!root) return 0
  return measureElementHeight(root.querySelector('.ant-table-summary'))
}

/**
 * 列表页表体可用高度唯一实测口径：视口高度 - 表头下沿位置 - 分页块（含 margin） - 吸底合计。
 * 溢出判定与 scroll.y 限高共用同一数值，几像素级的口径差是 natural ↔ scroll.y 振荡的根源。
 * 分页 margin-bottom 即规范下边距，不再叠加额外 gap（与 fillViewport 计分一致）。
 */
function measureViewportAvailableBodyHeightPx(root: HTMLElement): number | undefined {
  if (typeof window === 'undefined') return undefined
  const tableWrapper = root.querySelector('.ant-table-wrapper') as HTMLElement | null
  if (!tableWrapper) return undefined

  // 限高后 antd 拆出 .ant-table-header；natural 单表只有 .ant-table-thead，两者取其一
  const header = (root.querySelector('.ant-table-header') ??
    root.querySelector('.ant-table-thead')) as HTMLElement | null
  const headerBottom =
    header?.getBoundingClientRect().bottom ?? tableWrapper.getBoundingClientRect().top
  const pager = root.querySelector('.ant-table-pagination') as HTMLElement | null
  const pagerBlock = pager
    ? measureElementBlockHeight(pager)
    : FILL_VIEWPORT_PAGINATION_BLOCK_FALLBACK_PX
  const summaryHeight = measureTableFixedSummaryChromePx(root)
  return window.innerHeight - headerBottom - pagerBlock - summaryHeight
}

/**
 * 列表页（非 fillViewport / 非报表）表体 scroll.y 实测值：
 * 表头下沿到分页上沿的剩余空间一次算准，替代按视口固定扣减的 calc(100vh - offset)。
 */
export function measureListPageTableBodyScrollY(root: HTMLElement | null): number | undefined {
  if (!root) return undefined
  const available = measureViewportAvailableBodyHeightPx(root)
  if (available == null) return undefined
  return Math.max(VIEWPORT_SCROLL_MIN_AVAILABLE_PX, Math.floor(available))
}

export function measureTableBodyOverflowsViewport(root: HTMLElement | null): boolean {
  if (!root || typeof window === 'undefined') return false

  const scrollBody = root.querySelector('.ant-table-body') as HTMLElement | null
  const tbody = (scrollBody?.querySelector('.ant-table-tbody') ??
    root.querySelector('.ant-table-tbody')) as HTMLElement | null
  if (!tbody) return false

  const available = measureViewportAvailableBodyHeightPx(root)
  if (available == null || available <= VIEWPORT_SCROLL_MIN_AVAILABLE_PX) return false
  const content = scrollBody ? scrollBody.scrollHeight : tbody.scrollHeight
  return content > available
}

import { ref, watch, nextTick, onBeforeUnmount, getCurrentInstance } from 'vue'
import { putProgress } from '../api/reading.js'

/**
 * 阅读进度锚点（契约 5.4 B13）：
 * - 以正文滚动容器“视口顶部”的块作为当前块；
 * - percent =（当前块序号 + 1）/ 总块数 × 100（四舍五入）；
 * - 滚动停止 2s 防抖保存 PUT /papers/{id}/progress；
 * - 页面隐藏/离开时立即 keepalive 保存；
 * - 打开时按 current_block_id 恢复，不存在则按 percent 恢复；
 * - 深链 block 参数优先于阅读进度（由调用方决定传入）；
 * - 恢复不播放平滑滚动。
 *
 * @param {Object} options
 * @param {import('vue').Ref<HTMLElement|null>} options.containerRef 正文滚动容器
 * @param {() => Array} options.getBlocks 返回按 order_index 排序的块数组
 * @param {() => (string|null)} options.getPaperId 当前论文 ID
 * @param {(error)=>void} [options.onSaveError] 保存失败回调（不打断阅读）
 * @param {(percent:number, block:Object)=>void} [options.onPercentChange]
 */
export function useReadingAnchor(options) {
  const { containerRef, getBlocks, getPaperId, onSaveError, onPercentChange } = options

  const currentBlock = ref(null)
  const currentBlockId = ref(null)
  const percent = ref(0)

  let nodeCache = []
  let cachedBlockCount = -1
  let rafId = null
  let saveTimer = null
  let suppressUntil = 0
  let attachedEl = null

  function resolvePaperId() {
    return typeof getPaperId === 'function' ? getPaperId() : getPaperId
  }

  function getContainer() {
    return containerRef?.value || null
  }

  /** 缓存块 DOM 节点（按 blocks 顺序） */
  function refreshNodes() {
    const container = getContainer()
    const blocks = getBlocks() || []
    if (!container) {
      nodeCache = []
      cachedBlockCount = blocks.length
      return
    }
    const nodes = []
    for (const block of blocks) {
      const node =
        document.getElementById(`block-${block.id}`) ||
        container.querySelector(`[data-block-id="${block.id}"]`)
      if (node) nodes.push({ block, node })
    }
    nodeCache = nodes
    cachedBlockCount = blocks.length
  }

  /**
   * 二分查找视口顶部第一个仍未完全滚出容器顶部的块。
   * 块在文档流中纵向排列，节点 rect.bottom 单调递增，可二分。
   */
  function computeIndex(nodes) {
    const container = getContainer()
    if (!container) return 0
    const threshold = container.getBoundingClientRect().top + 8
    let low = 0
    let high = nodes.length - 1
    let answer = -1
    while (low <= high) {
      const mid = (low + high) >> 1
      const rect = nodes[mid].node.getBoundingClientRect()
      if (rect.bottom > threshold) {
        answer = mid
        high = mid - 1
      } else {
        low = mid + 1
      }
    }
    if (answer < 0) answer = nodes.length - 1
    return answer
  }

  /** 是否已滚动到容器底部（文末按 100% 计，避免短文档永远到不了 100%） */
  function isAtBottom(container) {
    return (
      container.scrollHeight - container.scrollTop - container.clientHeight <= 8
    )
  }

  /** 重新计算当前块与百分比 */
  function updateCurrent() {
    const blocks = getBlocks() || []
    if (!blocks.length) return
    if (!nodeCache.length || cachedBlockCount !== blocks.length) refreshNodes()
    if (!nodeCache.length) return

    const container = getContainer()
    // 当前块始终取“视口顶部块”（模式切换锚点、目录高亮都以它为准）；
    // 进度百分比在文末单独置为 100%（界面文档 13.1：滚动到文末为 100%）。
    const index = computeIndex(nodeCache)
    const entry = nodeCache[index]
    if (!entry) return
    currentBlock.value = entry.block
    currentBlockId.value = entry.block.id
    const atBottom = container && isAtBottom(container)
    const nextPercent = atBottom
      ? 100
      : Math.max(
          0,
          Math.min(100, Math.round(((index + 1) / nodeCache.length) * 100))
        )
    percent.value = nextPercent
    if (onPercentChange) onPercentChange(nextPercent, entry.block)
  }

  /** 立即保存进度；页面隐藏时 keepalive=true */
  async function saveNow({ keepalive = false } = {}) {
    if (Date.now() < suppressUntil) return
    const paperId = resolvePaperId()
    const block = currentBlock.value
    if (!paperId || !block) return
    const container = getContainer()
    const blocks = getBlocks() || []
    // 文末保存最后一块：重新打开时可直接回到底部（percent=100）；
    // 界面上的“当前块/目录高亮”仍用视口顶部块。
    const saveBlock =
      container && isAtBottom(container) && blocks.length
        ? blocks[blocks.length - 1]
        : block
    const payload = {
      current_block_id: saveBlock.id,
      percent: percent.value,
    }
    if (saveBlock.section_id) payload.current_section_id = saveBlock.section_id
    try {
      await putProgress(paperId, payload, { keepalive })
    } catch (error) {
      if (onSaveError) onSaveError(error)
    }
  }

  function scheduleSave() {
    if (saveTimer) clearTimeout(saveTimer)
    saveTimer = setTimeout(() => {
      saveTimer = null
      saveNow()
    }, 2000)
  }

  /** rAF 节流的滚动处理 */
  function handleScroll() {
    if (rafId) return
    rafId = requestAnimationFrame(() => {
      rafId = null
      if (Date.now() < suppressUntil) return
      updateCurrent()
      scheduleSave()
    })
  }

  function handleVisibility() {
    if (document.visibilityState === 'hidden') {
      if (saveTimer) {
        clearTimeout(saveTimer)
        saveTimer = null
      }
      saveNow({ keepalive: true })
    }
  }

  function handlePageHide() {
    saveNow({ keepalive: true })
  }

  function attach(el) {
    if (attachedEl === el) return
    detach()
    attachedEl = el
    el.addEventListener('scroll', handleScroll, { passive: true })
    document.addEventListener('visibilitychange', handleVisibility)
    window.addEventListener('pagehide', handlePageHide)
    refreshNodes()
  }

  function detach() {
    if (attachedEl) {
      attachedEl.removeEventListener('scroll', handleScroll)
      attachedEl = null
    }
    document.removeEventListener('visibilitychange', handleVisibility)
    window.removeEventListener('pagehide', handlePageHide)
    if (rafId) {
      cancelAnimationFrame(rafId)
      rafId = null
    }
    if (saveTimer) {
      clearTimeout(saveTimer)
      saveTimer = null
    }
  }

  /** 滚动到指定块；恢复时 smooth=false，目录点击可 smooth=true */
  function scrollToBlock(blockId, { highlight = true, smooth = false } = {}) {
    if (!blockId) return false
    const container = getContainer()
    const node =
      document.getElementById(`block-${blockId}`) ||
      container?.querySelector(`[data-block-id="${blockId}"]`)
    if (!node) return false

    suppressUntil = Date.now() + 800
    const reduced =
      typeof window !== 'undefined' &&
      window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches
    const useSmooth = smooth && !reduced

    if (container) {
      // 直接计算块在滚动容器内的偏移，避免 scrollIntoView 受页面其他布局影响。
      // 上移 4px：块顶略高于判定阈值，保证“当前块”落在目标块而不是上一块。
      const nodeTop =
        node.getBoundingClientRect().top -
        container.getBoundingClientRect().top +
        container.scrollTop
      const targetTop = Math.max(0, nodeTop - 4)
      if (useSmooth) {
        container.scrollTo({ top: targetTop, behavior: 'smooth' })
      } else {
        container.scrollTop = targetTop
      }
    } else {
      node.scrollIntoView({ behavior: 'auto', block: 'start' })
    }

    if (highlight) {
      node.classList.add('is-located')
      window.setTimeout(() => node.classList.remove('is-located'), 1600)
    }

    if (useSmooth) {
      // 平滑滚动结束后再同步进度并保存（目录跳转场景）
      window.setTimeout(() => {
        updateCurrent()
        scheduleSave()
      }, 650)
    } else {
      // 以实际滚动位置更新当前块：短文档滚动会被夹紧，不能假装已到目标块
      updateCurrent()
    }
    return true
  }

  /** 深链 id 可能带 "block-" 前缀 */
  function normalizeBlockId(rawId) {
    if (!rawId) return null
    return String(rawId).replace(/^block-/, '')
  }

  /**
   * 恢复阅读位置。
   * 优先级：deepLinkBlockId > progress.current_block_id > progress.percent。
   */
  function restore(progress, { blockId } = {}) {
    const blocks = getBlocks() || []
    if (!blocks.length) return false

    const deepId = normalizeBlockId(blockId)
    let target = null
    if (deepId) target = blocks.find((b) => b.id === deepId) || null
    if (!target && progress?.current_block_id) {
      target = blocks.find((b) => b.id === progress.current_block_id) || null
    }
    if (!target) {
      const rawPercent = Number(progress?.percent)
      if (Number.isFinite(rawPercent) && rawPercent > 0) {
        const index = Math.min(
          blocks.length - 1,
          Math.floor((rawPercent / 100) * blocks.length)
        )
        target = blocks[index]
      }
    }
    if (!target) {
      refreshNodes()
      updateCurrent()
      return false
    }

    suppressUntil = Date.now() + 800
    nextTick(() => {
      scrollToBlock(target.id, { highlight: false, smooth: false })
    })
    return true
  }

  /** 记录当前锚点（模式/字号/排布切换前使用） */
  function captureAnchor() {
    if (!currentBlockId.value) updateCurrent()
    return currentBlockId.value
  }

  watch(
    () => containerRef?.value,
    (el) => {
      if (el) attach(el)
    },
    { immediate: true }
  )

  if (getCurrentInstance()) {
    onBeforeUnmount(() => {
      detach()
    })
  }

  return {
    currentBlock,
    currentBlockId,
    percent,
    attach,
    detach,
    refreshNodes,
    updateCurrent,
    saveNow,
    scrollToBlock,
    restore,
    captureAnchor,
  }
}

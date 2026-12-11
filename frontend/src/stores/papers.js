import { reactive } from 'vue'
import { listPapers, getPaper } from '../api/papers.js'
import { getProgress } from '../api/reading.js'
import { displayStatusOf } from '../utils/format.js'

/**
 * 论文列表 / 详情缓存 store（reactive 单例）。
 * 列表使用游标分页；筛选项在前端对已加载数据过滤。
 */

// CR-006：词汇提取已停用；旧 display_status=vocabulary 由 displayStatusOf 归一为 ready
const PROCESSING_STATUSES = ['importing', 'parsing', 'translating']

export function isProcessingPaper(paper) {
  return PROCESSING_STATUSES.includes(displayStatusOf(paper))
}

export const papersStore = reactive({
  items: [],
  nextCursor: null,
  hasMore: false,
  loading: false,
  loadingMore: false,
  error: null,
  loaded: false,
  /** 详情缓存：paperId → PaperDetail（避免重复请求） */
  detailCache: {},
  /**
   * 阅读进度缓存：paperId → ReadingProgress。
   * 注意：PaperSummary.progress 是“处理进度”（解析/翻译/词汇加权），
   * 不是阅读进度；卡片的阅读百分比要单独 GET /papers/{id}/progress。
   */
  readingProgress: {},
})

/**
 * 加载某篇论文的阅读进度（带缓存）。
 * 返回 percent；请求失败返回 null（卡片显示“—”，不影响列表）。
 */
export async function loadReadingProgressFor(paperId, { force = false } = {}) {
  if (!paperId) return null
  const cached = papersStore.readingProgress[paperId]
  if (cached && !force) {
    return Number.isFinite(Number(cached.percent)) ? Number(cached.percent) : null
  }
  try {
    const data = await getProgress(paperId)
    papersStore.readingProgress[paperId] = data || { percent: 0 }
    const value = Number(data?.percent)
    return Number.isFinite(value) ? value : 0
  } catch {
    papersStore.readingProgress[paperId] = { percent: null, failed: true }
    return null
  }
}

/** 批量加载阅读进度（已缓存的不重复请求） */
export async function loadReadingProgressForAll(paperIds = []) {
  const targets = [...new Set(paperIds.filter(Boolean))].filter((id) => {
    const cached = papersStore.readingProgress[id]
    return !cached || cached.failed
  })
  await Promise.allSettled(targets.map((id) => loadReadingProgressFor(id)))
}

/** 加载第一页（reset=true 时清空重载） */
export async function loadPapers({ reset = false } = {}) {
  if (papersStore.loading) return
  if (!reset && papersStore.loaded && !papersStore.error) return
  if (reset) {
    papersStore.items = []
    papersStore.nextCursor = null
    papersStore.hasMore = false
  }
  papersStore.loading = true
  papersStore.error = null
  try {
    const data = await listPapers({ limit: 20 })
    papersStore.items = Array.isArray(data?.items) ? data.items : []
    papersStore.nextCursor = data?.next_cursor || null
    papersStore.hasMore = Boolean(data?.has_more)
    papersStore.loaded = true
  } catch (error) {
    papersStore.error = error
  } finally {
    papersStore.loading = false
  }
}

/** 加载更多（游标分页） */
export async function loadMorePapers() {
  if (papersStore.loadingMore || !papersStore.hasMore) return
  papersStore.loadingMore = true
  try {
    const data = await listPapers({ limit: 20, cursor: papersStore.nextCursor })
    const newItems = Array.isArray(data?.items) ? data.items : []
    // 去重合并（防御后端游标边界重复）
    const known = new Set(papersStore.items.map((p) => p.id))
    papersStore.items.push(...newItems.filter((p) => !known.has(p.id)))
    papersStore.nextCursor = data?.next_cursor || null
    papersStore.hasMore = Boolean(data?.has_more)
  } catch (error) {
    papersStore.error = error
  } finally {
    papersStore.loadingMore = false
  }
}

/** 插入或更新一条论文摘要 */
export function upsertPaper(paper) {
  if (!paper?.id) return
  const index = papersStore.items.findIndex((p) => p.id === paper.id)
  if (index >= 0) {
    papersStore.items[index] = { ...papersStore.items[index], ...paper }
  } else {
    papersStore.items.unshift(paper)
  }
  // 详情缓存同步部分字段
  if (papersStore.detailCache[paper.id]) {
    papersStore.detailCache[paper.id] = { ...papersStore.detailCache[paper.id], ...paper }
  }
}

/** 从列表移除（删除成功后调用） */
export function removePaperFromStore(id) {
  const index = papersStore.items.findIndex((p) => p.id === id)
  if (index >= 0) papersStore.items.splice(index, 1)
  delete papersStore.detailCache[id]
}

/** 拉取详情并写入缓存 */
export async function fetchPaperDetail(id, { force = false } = {}) {
  if (!force && papersStore.detailCache[id]) return papersStore.detailCache[id]
  const detail = await getPaper(id)
  papersStore.detailCache[id] = detail
  upsertPaper(detail)
  return detail
}

/** 刷新单条论文摘要（卡片刷新、重试后使用） */
export async function refreshPaperItem(id) {
  try {
    const detail = await getPaper(id)
    papersStore.detailCache[id] = detail
    upsertPaper(detail)
    return detail
  } catch {
    return null
  }
}

/**
 * 刷新列表里处于处理中的论文（列表页轮询用）。
 * 只刷新前 12 条，避免一次请求过多。
 */
export async function refreshProcessingPapers() {
  const targets = papersStore.items.filter(isProcessingPaper).slice(0, 12)
  const results = await Promise.allSettled(targets.map((p) => getPaper(p.id)))
  for (const result of results) {
    if (result.status === 'fulfilled' && result.value?.id) {
      papersStore.detailCache[result.value.id] = result.value
      upsertPaper(result.value)
    }
  }
}

/** 重置列表（离开页面时可选调用） */
export function resetPapersStore() {
  papersStore.items = []
  papersStore.nextCursor = null
  papersStore.hasMore = false
  papersStore.loading = false
  papersStore.loadingMore = false
  papersStore.error = null
  papersStore.loaded = false
}

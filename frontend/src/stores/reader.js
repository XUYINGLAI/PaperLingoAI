import { reactive } from 'vue'
import { normalizeTerm, aggregateBlockTerms } from '../utils/richtext.js'

/**
 * 阅读页共享状态（reactive 单例）。
 * 正文块、目录、图片、进度、术语映射、翻译任务状态等
 * 由 ReaderView 写入，ReaderToolbar / 侧栏 / 浮卡读取。
 */

export const readerStore = reactive({
  paperId: null,
  paper: null,
  outline: [],
  blocks: [],
  figures: [],
  progress: null,
  /** normalized_term → GlossaryTerm（effective 生效术语） */
  glossaryMap: {},
  glossaryLoaded: false,
  /** 页面级状态 */
  loading: true,
  notFound: false,
  pageError: null,
  /** 正文加载状态 */
  contentLoading: false,
  contentError: null,
  outlineError: null,
  /** 翻译任务联动 */
  translating: false,
  translateJob: null,
  translationPercent: 0,
})

/** 进入新的论文前重置 */
export function resetReaderStore() {
  readerStore.paperId = null
  readerStore.paper = null
  readerStore.outline = []
  readerStore.blocks = []
  readerStore.figures = []
  readerStore.progress = null
  readerStore.glossaryMap = {}
  readerStore.glossaryLoaded = false
  readerStore.loading = true
  readerStore.notFound = false
  readerStore.pageError = null
  readerStore.contentLoading = false
  readerStore.contentError = null
  readerStore.outlineError = null
  readerStore.translating = false
  readerStore.translateJob = null
  readerStore.translationPercent = 0
}

/** 建立术语映射表（normalized → 术语条目） */
export function setGlossaryTerms(terms = []) {
  const map = {}
  for (const term of terms) {
    if (!term?.term) continue
    map[normalizeTerm(term.term)] = term
  }
  readerStore.glossaryMap = map
  readerStore.glossaryLoaded = true
}

/** 按术语原词查找解释数据 */
export function glossaryLookup(original) {
  if (!original) return null
  return readerStore.glossaryMap[normalizeTerm(original)] || null
}

/**
 * 把 figures 接口结果并入对应 figure 块（仅当块自身未带 figure 时补齐）。
 * 图注块本身按 order_index 正常渲染，图片块不重复渲染图注。
 */
export function mergeFiguresIntoBlocks(figures = []) {
  readerStore.figures = figures
  if (!Array.isArray(figures) || !figures.length) return
  const figureByBlock = new Map()
  for (const figure of figures) {
    if (figure?.block_id) figureByBlock.set(figure.block_id, figure)
  }
  for (const block of readerStore.blocks) {
    if (!block.figure && figureByBlock.has(block.id)) {
      block.figure = figureByBlock.get(block.id)
    }
  }
}

/**
 * 将译文条目合并到正文块（增量刷新，无需整页刷新）。
 * entries: TranslationEntry[]（block_id/status/translated_text/...）
 */
export function applyTranslations(entries = []) {
  if (!Array.isArray(entries) || !entries.length) return
  const blockMap = new Map(readerStore.blocks.map((b) => [b.id, b]))
  for (const entry of entries) {
    const block = blockMap.get(entry.block_id)
    if (!block) continue
    if (entry.status === 'succeeded' && entry.translated_text) {
      block.translated_text = entry.translated_text
      block.translation_status = 'succeeded'
    } else if (entry.status === 'failed') {
      block.translation_status = 'failed'
      // 失败时保留旧译文（若有），原文始终可见
    } else if (entry.status === 'skipped') {
      block.translation_status = 'skipped'
      block.translated_text = null
    } else if (entry.status === 'pending' || entry.status === 'translating' || entry.status === 'stale') {
      // 不动已有译文；状态为 pending/translating 时展示骨架
      block.translation_status = entry.status
    }
  }
}

/** 统计当前失败块数量（用于顶部“部分段落失败（n）”横幅） */
export function countFailedBlocks() {
  let count = 0
  for (const block of readerStore.blocks) {
    if (block.translation_status === 'failed') count += 1
  }
  return count
}

/** 聚合当前已加载块中的受保护术语（学习栏“专业术语”标签） */
export function blockTerms() {
  const terms = aggregateBlockTerms(readerStore.blocks)
  // 用 glossary 映射补充类别（若块内未带 category）
  for (const term of terms) {
    const data = glossaryLookup(term.original)
    if (data?.category) term.category = data.category
  }
  return terms
}

/** 根据块 id 查找块 */
export function findBlock(blockId) {
  if (!blockId) return null
  return readerStore.blocks.find((b) => b.id === blockId) || null
}

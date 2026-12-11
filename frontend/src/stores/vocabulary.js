import { reactive } from 'vue'
import {
  listMyVocabulary,
  deleteMyVocabulary,
  collectWordInPaper,
  lookupWord as lookupWordApi,
  defineEntry,
} from '../api/vocabulary.js'

/**
 * 词汇域共享状态（CR-006 起）：
 * - my：个人词库列表（游标分页 + 服务端筛选），只包含手动加入的单词；
 * - lookups：划词 lookup 缓存（任意单词的条目与收藏状态）；
 * - 收藏/取消收藏/释义重试的统一状态同步。
 *
 * CR-006：删除论文自动提取词缓存；阅读页不再展示“重点词汇”列表，
 * 任意单词通过 GET /vocabulary/lookup + POST /vocabulary/collect 处理。
 */

export const vocabularyStore = reactive({
  /**
   * 划词查询缓存：key = `${paperId}::${normalizeLookupWord(word)}`
   * 值：{ word, item, entry, loading, loaded, error }
   * item 为论文词汇条目（旧数据可能为提取词，新数据为本次 lookup 到的条目），
   * entry 为个人词库条目；二者可同时为 null。
   */
  lookups: {},
  my: {
    items: [],
    nextCursor: null,
    hasMore: false,
    loading: false,
    loadingMore: false,
    error: null,
    loaded: false,
    /** 其它页面发生收藏变更后置 true，词库页下次进入强制刷新 */
    stale: false,
    filters: {
      q: '',
      paper_id: '',
      difficulty: '',
    },
  },
})

/* ---------- 任意词划词查询与收藏（CR-004） ---------- */

/** 与后端 normalized_word 对齐：去空白、小写、弯引号归一为直引号 */
export function normalizeLookupWord(word) {
  return String(word || '')
    .trim()
    .toLowerCase()
    .replace(/[’‘]/g, "'")
}

function lookupKeyOf(paperId, word) {
  return `${paperId}::${normalizeLookupWord(word)}`
}

/** 读取划词查询缓存（不触发请求） */
export function lookupWordState(paperId, word) {
  if (!paperId || !word) return null
  return vocabularyStore.lookups[lookupKeyOf(paperId, word)] || null
}

/**
 * 调用 GET /vocabulary/lookup 查询某个单词在本论文中的条目与收藏状态。
 * 同一 key 并发请求只发一次；force=true 时强制刷新。
 * 错误写入 state.error，由浮卡展示并允许重试。
 */
export async function lookupPaperWord(paperId, word, { force = false } = {}) {
  if (!paperId || !word) return null
  const key = lookupKeyOf(paperId, word)
  let state = vocabularyStore.lookups[key]
  if (state?.loading) return state
  if (state?.loaded && !force) return state

  if (!state) {
    vocabularyStore.lookups[key] = {
      word,
      item: null,
      entry: null,
      loading: true,
      loaded: false,
      error: null,
    }
    state = vocabularyStore.lookups[key]
  } else {
    state.loading = true
    state.error = null
  }

  try {
    const data = await lookupWordApi(paperId, word)
    state.item = data?.item || null
    state.entry = data?.entry || null
    state.loaded = true
  } catch (error) {
    state.error = error
  } finally {
    state.loading = false
  }
  return state
}

/**
 * 任意单词加入个人词库：POST /vocabulary/collect。
 * 成功后更新划词缓存与个人词库刷新标记；
 * 释义生成失败时后端仍返回条目（definition_status='pending'），不视为失败。
 */
export async function collectPaperWord({ paperId, word, blockId, contextSentence }) {
  const entry = await collectWordInPaper({
    paper_id: paperId,
    word,
    block_id: blockId,
    context_sentence: contextSentence || undefined,
  })

  const key = lookupKeyOf(paperId, word)
  const state = vocabularyStore.lookups[key]
  if (state) {
    state.entry = entry
    state.loaded = true
    state.error = null
    if (state.item) {
      state.item.collected = true
      state.item.saved_entry_id = entry?.id || null
    }
  } else {
    vocabularyStore.lookups[key] = {
      word,
      item: null,
      entry,
      loading: false,
      loaded: true,
      error: null,
    }
  }
  vocabularyStore.my.stale = true
  return entry
}

/** 取消收藏（entryId 为 user_vocabulary.id），同步划词与词库列表状态 */
export async function uncollectPaperWord({ paperId, word, entryId }) {
  if (!entryId) return
  await deleteMyVocabulary(entryId)

  const state = vocabularyStore.lookups[lookupKeyOf(paperId, word)]
  if (state) {
    state.entry = null
    if (state.item) {
      state.item.collected = false
      state.item.saved_entry_id = null
    }
  }
  removeMyEntryLocally(entryId)
}

/**
 * 重新生成释义（POST /vocabulary/{entry_id}/define）。
 * 返回更新后的词库条目；生成失败仍 200，definition_status 保持 pending。
 */
export async function defineVocabularyEntry(entryId) {
  const entry = await defineEntry(entryId)
  if (!entry) return null

  // 个人词库列表中的同一条目就地更新
  const target = vocabularyStore.my.items.find((item) => item.id === entryId)
  if (target) Object.assign(target, entry)

  // 划词浮卡缓存中的收藏条目同步
  for (const state of Object.values(vocabularyStore.lookups)) {
    if (state?.entry?.id === entryId) {
      state.entry = { ...state.entry, ...entry }
    }
  }
  return entry
}

/* ---------- 个人词库列表 ---------- */

/** 应用筛选条件并加载第一页 */
export async function loadMyVocabulary({ reset = false } = {}) {
  const my = vocabularyStore.my
  if (my.loading) return
  if (!reset && my.loaded && !my.stale && !my.error) return
  if (reset) {
    my.items = []
    my.nextCursor = null
    my.hasMore = false
  }
  my.loading = true
  my.error = null
  try {
    const data = await listMyVocabulary({
      limit: 20,
      q: my.filters.q || undefined,
      paper_id: my.filters.paper_id || undefined,
      difficulty: my.filters.difficulty || undefined,
    })
    my.items = Array.isArray(data?.items) ? data.items : []
    my.nextCursor = data?.next_cursor || null
    my.hasMore = Boolean(data?.has_more)
    my.loaded = true
    my.stale = false
  } catch (error) {
    my.error = error
  } finally {
    my.loading = false
  }
}

/** 加载更多个人词库 */
export async function loadMoreMyVocabulary() {
  const my = vocabularyStore.my
  if (my.loadingMore || !my.hasMore) return
  my.loadingMore = true
  try {
    const data = await listMyVocabulary({
      limit: 20,
      cursor: my.nextCursor,
      q: my.filters.q || undefined,
      paper_id: my.filters.paper_id || undefined,
      difficulty: my.filters.difficulty || undefined,
    })
    const newItems = Array.isArray(data?.items) ? data.items : []
    const known = new Set(my.items.map((e) => e.id))
    my.items.push(...newItems.filter((e) => !known.has(e.id)))
    my.nextCursor = data?.next_cursor || null
    my.hasMore = Boolean(data?.has_more)
  } catch (error) {
    my.error = error
  } finally {
    my.loadingMore = false
  }
}

/** 从个人词库移除条目（按 user_vocabulary.id） */
export function removeMyEntryLocally(entryId) {
  const my = vocabularyStore.my
  const index = my.items.findIndex((e) => e.id === entryId)
  if (index >= 0) my.items.splice(index, 1)
}

/** 删除个人词库条目（调用接口 + 本地同步） */
export async function removeMyVocabularyEntry(entry) {
  if (!entry?.id) return
  await deleteMyVocabulary(entry.id)
  removeMyEntryLocally(entry.id)
  vocabularyStore.my.stale = false
}

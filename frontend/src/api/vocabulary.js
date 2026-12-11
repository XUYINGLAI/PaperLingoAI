import { request } from './http.js'

/**
 * 论文词汇列表（CR-006 起前端不再调用；保留函数兼容旧数据/V1 恢复）。
 * 新论文返回空；任意词查询改用 lookupWord。
 */
export function listPaperVocabulary(paperId, { limit, cursor, q, category, difficulty } = {}) {
  return request(`/papers/${encodeURIComponent(paperId)}/vocabulary`, {
    query: { limit, cursor, q, category, difficulty },
  })
}

/** 个人词库列表（游标分页） */
export function listMyVocabulary({
  limit,
  cursor,
  q,
  paper_id,
  difficulty,
  part_of_speech,
  learning_status,
} = {}) {
  return request('/vocabulary', {
    query: { limit, cursor, q, paper_id, difficulty, part_of_speech, learning_status },
  })
}

/** 收藏论文词汇，返回个人词库条目 */
export function collectWord(vocabularyItemId) {
  return request('/vocabulary', {
    method: 'POST',
    json: { vocabulary_item_id: vocabularyItemId },
  })
}

/**
 * 任意单个英文单词加入个人词库（CR-004）。
 * 与按 vocabulary_item_id 收藏不同：后端按 (paper_id, normalized_word) 查/建条目，
 * 先提交收藏，再尽力生成释义；释义失败不影响收藏。
 * @param {{paper_id:string, word:string, block_id:string, context_sentence?:string}} payload
 * @returns {Promise<Object>} VocabularyEntry（含 source、definition_status）
 */
export function collectWordInPaper({ paper_id, word, block_id, context_sentence }) {
  return request('/vocabulary/collect', {
    method: 'POST',
    json: { paper_id, word, block_id, context_sentence },
  })
}

/**
 * 划词查词（CR-004）：大小写不敏感，精确匹配 normalized_word。
 * @returns {Promise<{item:Object|null, entry:Object|null}>}
 *   未建条目 item=null；未收藏 entry=null；二者可同时为 null。
 */
export function lookupWord(paperId, word) {
  return request('/vocabulary/lookup', {
    query: { paper_id: paperId, word },
  })
}

/**
 * 重新生成释义（CR-004）。
 * @param {string} entryId 个人词库记录 ID（user_vocabulary.id）
 * @returns {Promise<Object>} VocabularyEntry；失败仍 200，definition_status='pending'
 */
export function defineEntry(entryId) {
  return request(`/vocabulary/${encodeURIComponent(entryId)}/define`, {
    method: 'POST',
  })
}

/** 取消收藏（id 为个人词库记录 ID：user_vocabulary.id） */
export function deleteMyVocabulary(id) {
  return request(`/vocabulary/${encodeURIComponent(id)}`, { method: 'DELETE' })
}

/** 到期复习队列 */
export function getReviewQueue({ limit } = {}) {
  return request('/vocabulary/review', { query: { limit } })
}

/** 提交复习结果（unknown / fuzzy / known） */
export function submitReview({ vocabulary_item_id, result }) {
  return request('/vocabulary/review', {
    method: 'POST',
    json: { vocabulary_item_id, result },
  })
}

/** 循环拉取论文全部词汇（每篇条目 10–30，一次 limit=100 即可，仍做分页保护） */
export async function getAllPaperVocabulary(paperId, options = {}) {
  const items = []
  let cursor = null
  let guard = 0
  const MAX_PAGES = 10
  do {
    const data = await listPaperVocabulary(paperId, { limit: 100, cursor, ...options })
    if (!data) break
    if (Array.isArray(data.items)) items.push(...data.items)
    cursor = data.has_more ? data.next_cursor : null
    guard += 1
  } while (cursor && guard < MAX_PAGES)
  return items
}

import { request } from './http.js'

/** 启动整篇翻译（force=false 只补 pending/failed/stale 的块） */
export function startTranslate(id, { force = false } = {}) {
  return request(`/papers/${encodeURIComponent(id)}/translate`, {
    method: 'POST',
    json: { force },
  })
}

/** 译文列表（块级视图，游标分页） */
export function getTranslations(id, { limit, cursor, section_id, status } = {}) {
  return request(`/papers/${encodeURIComponent(id)}/translations`, {
    query: { limit, cursor, section_id, status },
  })
}

/**
 * 循环分页拉取全部译文条目（limit=100），用于阅读页增量合并。
 * 失败抛错由调用方决定是否静默。
 */
export async function getAllTranslations(id, options = {}) {
  const items = []
  let cursor = null
  let guard = 0
  const MAX_PAGES = 100
  do {
    const data = await getTranslations(id, { limit: 100, cursor, ...options })
    if (!data) break
    if (Array.isArray(data.items)) items.push(...data.items)
    cursor = data.has_more ? data.next_cursor : null
    guard += 1
  } while (cursor && guard < MAX_PAGES)
  return items
}

/** 单块翻译（该块尚无有效译文时） */
export function translateBlock(blockId) {
  return request(`/blocks/${encodeURIComponent(blockId)}/translate`, { method: 'POST' })
}

/** 单块重新翻译（强制新尝试，成功后替换当前译文） */
export function retranslateBlock(blockId) {
  return request(`/blocks/${encodeURIComponent(blockId)}/retranslate`, { method: 'POST' })
}

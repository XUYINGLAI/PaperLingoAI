import { request } from './http.js'

/**
 * 术语列表（scope 默认 effective：系统 + 用户术语合并，用户覆盖系统）。
 * 阅读页用前 200 条建立 normalized → 解释/类别映射。
 */
export function listGlossary({ limit, cursor, q, category, scope } = {}) {
  return request('/glossary', { query: { limit, cursor, q, category, scope } })
}

/** 拉取前 200 条生效术语（limit 上限 100，最多 2 页） */
export async function getGlossaryMapTerms() {
  const items = []
  let cursor = null
  for (let page = 0; page < 2; page += 1) {
    const data = await listGlossary({ limit: 100, cursor, scope: 'effective' })
    if (!data) break
    if (Array.isArray(data.items)) items.push(...data.items)
    if (!data.has_more) break
    cursor = data.next_cursor
  }
  return items
}

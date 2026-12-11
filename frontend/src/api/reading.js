import { request } from './http.js'

/** 论文目录 */
export function getOutline(id) {
  return request(`/papers/${encodeURIComponent(id)}/outline`)
}

/** 正文内容（单页，游标分页） */
export function getContent(id, { section_id, cursor, limit, include_translation, block_types } = {}) {
  return request(`/papers/${encodeURIComponent(id)}/content`, {
    query: { section_id, cursor, limit, include_translation, block_types },
  })
}

/**
 * 循环分页拉取完整正文（limit=200，直到 has_more=false）。
 * 阅读页按契约一次加载全文（长论文懒加载列为 V1 优化项）。
 */
export async function getAllContent(id, options = {}) {
  const items = []
  let cursor = null
  let guard = 0
  // 防御性上限：避免后端游标异常导致死循环
  const MAX_PAGES = 50
  do {
    const data = await getContent(id, { limit: 200, cursor, ...options })
    if (!data) break
    if (Array.isArray(data.items)) items.push(...data.items)
    cursor = data.has_more ? data.next_cursor : null
    guard += 1
  } while (cursor && guard < MAX_PAGES)
  return items
}

/** 图片列表（单页） */
export function getFigures(id, { limit, cursor } = {}) {
  return request(`/papers/${encodeURIComponent(id)}/figures`, {
    query: { limit, cursor },
  })
}

/** 循环分页拉取全部图片（供回退图/图注关联） */
export async function getAllFigures(id) {
  const items = []
  let cursor = null
  let guard = 0
  const MAX_PAGES = 50
  do {
    const data = await getFigures(id, { limit: 100, cursor })
    if (!data) break
    if (Array.isArray(data.items)) items.push(...data.items)
    cursor = data.has_more ? data.next_cursor : null
    guard += 1
  } while (cursor && guard < MAX_PAGES)
  return items
}

/** 阅读进度 */
export function getProgress(id) {
  return request(`/papers/${encodeURIComponent(id)}/progress`)
}

/**
 * 更新阅读进度（Upsert）。
 * @param {string} id
 * @param {{current_block_id?:string,current_section_id?:string,percent?:number}} body
 * @param {{keepalive?:boolean}} [options] 页面隐藏时使用 keepalive 保存
 */
export function putProgress(id, body, { keepalive = false } = {}) {
  return request(`/papers/${encodeURIComponent(id)}/progress`, {
    method: 'PUT',
    json: body,
    keepalive,
  })
}

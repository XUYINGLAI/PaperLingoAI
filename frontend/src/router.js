import { reactive } from 'vue'

/**
 * 自研极简 hash 路由（未引入 vue-router）。
 * 路由形态：
 *   #/                        首页
 *   #/upload[?url=...]        新建阅读
 *   #/papers                  我的论文
 *   #/papers/:id/read[?block=]阅读页（沉浸式）
 *   #/vocabulary              我的词库
 *   #/review                  单词复习
 *   #/settings                设置
 *   其他                       NotFound
 *
 * 页面刷新、浏览器前进/后退都通过 hashchange 驱动，route 是全局共享的
 * reactive 对象；navigate() 只改写 location.hash，不直接操作组件。
 */

export const route = reactive({
  name: 'dashboard',
  path: '/',
  params: {},
  query: {},
  fullPath: '/',
})

/** 记录本次会话中是否发生过应用内路由跳转，用于决定“返回”走 history 还是回落 */
let hasInAppHistory = false

/**
 * 匹配路径段，返回 { name, params }。
 * 论文 id 允许任意非斜杠字符（UUID 常见形态即可）。
 */
function matchPath(segments) {
  if (segments.length === 0) return { name: 'dashboard', params: {} }
  if (segments.length === 1) {
    const map = {
      upload: 'upload',
      papers: 'papers',
      vocabulary: 'vocabulary',
      review: 'review',
      settings: 'settings',
    }
    if (map[segments[0]]) return { name: map[segments[0]], params: {} }
    return { name: 'notFound', params: {} }
  }
  if (segments.length === 3 && segments[0] === 'papers' && segments[2] === 'read') {
    return { name: 'reader', params: { id: decodeURIComponent(segments[1]) } }
  }
  return { name: 'notFound', params: {} }
}

/** 解析 location.hash → 写入 route（内部使用） */
function parseLocation() {
  // 去掉开头的 #，兼容 "#/papers" 与 "#papers"
  let raw = window.location.hash.replace(/^#/, '')
  if (!raw) raw = '/'
  if (!raw.startsWith('/')) raw = '/' + raw

  const queryIndex = raw.indexOf('?')
  const pathPart = queryIndex >= 0 ? raw.slice(0, queryIndex) : raw
  const queryPart = queryIndex >= 0 ? raw.slice(queryIndex + 1) : ''

  const query = {}
  if (queryPart) {
    const params = new URLSearchParams(queryPart)
    for (const [key, value] of params.entries()) query[key] = value
  }

  const segments = pathPart.split('/').filter(Boolean)
  const matched = matchPath(segments)

  route.name = matched.name
  route.path = pathPart || '/'
  route.params = matched.params
  route.query = query
  route.fullPath = raw
}

/** 初始化：解析当前 hash 并开始监听 hashchange */
export function initRouter() {
  parseLocation()
  window.addEventListener('hashchange', () => {
    hasInAppHistory = true
    parseLocation()
    // 非阅读页回到顶部；阅读页由自身滚动容器管理
    if (route.name !== 'reader') window.scrollTo(0, 0)
  })
}

/**
 * 跳转到应用内路径。
 * 支持传入 "/papers"、"#/papers" 或带 query 的完整 hash。
 */
export function navigate(path) {
  if (!path) return
  let hash = String(path)
  if (!hash.startsWith('#')) hash = '#' + (hash.startsWith('/') ? hash : '/' + hash)
  if (window.location.hash === hash) {
    // 相同地址也重新解析一次，保证 query 变化（如重复点击）可感知
    parseLocation()
    return
  }
  window.location.hash = hash
}

/**
 * 返回上一页：优先 history.back()；
 * 若本次会话没有应用内历史（例如直接深链打开），回落到 fallback。
 */
export function back(fallback = '#/papers') {
  if (hasInAppHistory && window.history.length > 1) {
    window.history.back()
    return
  }
  navigate(fallback)
}

/** 构建 hash 路径的小工具（供视图内拼 query 使用） */
export function buildHash(path, query = {}) {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === '') continue
    params.append(key, String(value))
  }
  const qs = params.toString()
  return '#' + (path.startsWith('/') ? path : '/' + path) + (qs ? '?' + qs : '')
}

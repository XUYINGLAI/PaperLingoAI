/**
 * fetch 封装：统一基址、JSON 序列化/解析、错误归一化、可选 Bearer。
 * 所有 api 模块与 stores 都经这里发请求；组件不直接 fetch。
 */

export const API_BASE = '/api/v1'

/**
 * 归一化后的 API 错误。
 * code：机器可读错误码；message：中文可展示文案；
 * details：服务端结构化信息（如 existing_paper_id）；status：HTTP 状态（网络错误为 0）。
 */
export class ApiError extends Error {
  constructor(code, message, details = {}, status = 0, requestId = null) {
    super(message)
    this.name = 'ApiError'
    this.code = code
    this.details = details || {}
    this.status = status
    this.request_id = requestId
  }
}

/** 单用户模式默认不发送 Authorization；仅当本地存在预留 token 时附加 */
function authHeaders() {
  const headers = {}
  try {
    const token = localStorage.getItem('paperlingo:token')
    if (token) headers.Authorization = `Bearer ${token}`
  } catch {
    // localStorage 不可用时静默跳过（隐私模式等）
  }
  return headers
}

/** 拼接查询串，忽略 undefined/null/空字符串 */
function buildUrl(path, query) {
  const url = /^https?:\/\//.test(path) ? path : `${API_BASE}${path}`
  if (!query) return url
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === '') continue
    params.append(key, String(value))
  }
  const qs = params.toString()
  if (!qs) return url
  return `${url}${url.includes('?') ? '&' : '?'}${qs}`
}

/** 从未知响应体提取统一错误结构 {error:{code,message,details,request_id}} */
function parseErrorBody(data) {
  if (data && typeof data === 'object' && data.error && typeof data.error === 'object') {
    return data.error
  }
  return null
}

/**
 * 发送请求。
 * @param {string} path 以 / 开头（相对 /api/v1）
 * @param {Object} [options]
 * @param {string} [options.method]
 * @param {Object} [options.query]
 * @param {*} [options.json] 自动 JSON 序列化
 * @param {BodyInit} [options.body] 原始 body（如 FormData）
 * @param {Object} [options.headers]
 * @param {AbortSignal} [options.signal]
 * @param {boolean} [options.keepalive] 页面隐藏时保活请求
 */
export async function request(path, options = {}) {
  const {
    method = 'GET',
    query,
    json,
    body,
    headers = {},
    signal,
    keepalive = false,
  } = options

  const finalHeaders = {
    Accept: 'application/json',
    ...authHeaders(),
    ...headers,
  }

  let finalBody = body
  if (json !== undefined) {
    finalHeaders['Content-Type'] = 'application/json; charset=utf-8'
    finalBody = JSON.stringify(json)
  }

  let response
  try {
    response = await fetch(buildUrl(path, query), {
      method,
      headers: finalHeaders,
      body: finalBody,
      signal,
      keepalive,
    })
  } catch (error) {
    if (error && error.name === 'AbortError') throw error
    throw new ApiError(
      'NETWORK_ERROR',
      '无法连接后端服务，请确认后端已启动，然后重试。',
      {},
      0
    )
  }

  if (response.status === 204) return null

  // 解析响应：优先 JSON，非 JSON 文本原样返回
  const text = await response.text()
  let data = null
  if (text) {
    try {
      data = JSON.parse(text)
    } catch {
      data = text
    }
  }

  if (!response.ok) {
    const errorBody = parseErrorBody(data)
    throw new ApiError(
      errorBody?.code || `HTTP_${response.status}`,
      errorBody?.message || '请求没有成功，请稍后重试。',
      errorBody?.details || {},
      response.status,
      errorBody?.request_id || response.headers.get('X-Request-Id')
    )
  }

  return data
}

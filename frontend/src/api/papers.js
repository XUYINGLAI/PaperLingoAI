import { request, ApiError } from './http.js'

/**
 * 论文相关接口。
 * 上传用 XMLHttpRequest（需要真实上传进度）；其余用统一 fetch 封装。
 */

/**
 * 上传论文文件（multipart 字段 file）。
 * @param {File} file
 * @param {Object} [options]
 * @param {(percent:number)=>void} [options.onProgress] 0–100 的上传百分比
 * @param {AbortSignal} [options.signal]
 * @returns {Promise<{paper:Object, job:Object|null, deduplicated:boolean}>}
 */
export function uploadPaper(file, { onProgress, signal } = {}) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', '/api/v1/papers/upload')
    xhr.setRequestHeader('Accept', 'application/json')

    // 单用户模式一般无 token；预留 localStorage Bearer
    try {
      const token = localStorage.getItem('paperlingo:token')
      if (token) xhr.setRequestHeader('Authorization', `Bearer ${token}`)
    } catch {
      // 忽略 localStorage 不可用
    }

    xhr.upload.onprogress = (event) => {
      if (!onProgress) return
      if (event.lengthComputable && event.total > 0) {
        onProgress(Math.min(100, Math.round((event.loaded / event.total) * 100)))
      }
    }

    xhr.onload = () => {
      let data = null
      try {
        data = xhr.responseText ? JSON.parse(xhr.responseText) : null
      } catch {
        data = null
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(data)
        return
      }
      const errorBody =
        data && typeof data === 'object' && data.error && typeof data.error === 'object'
          ? data.error
          : null
      reject(
        new ApiError(
          errorBody?.code || `HTTP_${xhr.status}`,
          errorBody?.message || '上传没有成功，请稍后重试。',
          errorBody?.details || {},
          xhr.status,
          errorBody?.request_id || xhr.getResponseHeader('X-Request-Id')
        )
      )
    }

    xhr.onerror = () => {
      reject(
        new ApiError(
          'NETWORK_ERROR',
          '无法连接后端服务，请确认后端已启动，然后重试。',
          {},
          0
        )
      )
    }

    xhr.onabort = () => {
      const error = new Error('上传已取消')
      error.name = 'AbortError'
      reject(error)
    }

    if (signal) {
      if (signal.aborted) {
        xhr.abort()
        return
      }
      signal.addEventListener('abort', () => xhr.abort(), { once: true })
    }

    const form = new FormData()
    form.append('file', file)
    xhr.send(form)
  })
}

/** URL 导入论文（异步任务） */
export function importUrl(url) {
  return request('/papers/import-url', { method: 'POST', json: { url } })
}

/** 论文列表（游标分页） */
export function listPapers({ limit, cursor, q, status } = {}) {
  return request('/papers', { query: { limit, cursor, q, status } })
}

/** 论文详情（含 latest_jobs 与 progress） */
export function getPaper(id) {
  return request(`/papers/${encodeURIComponent(id)}`)
}

/**
 * 修改论文显示名（CR-001）。
 * @param {string} id 论文 ID
 * @param {string|null} displayTitle 显示名；null 表示清除别名、回退解析标题
 * @returns {Promise<Object>} PaperSummary（title=有效标题，display_title=别名原文）
 */
export function renamePaper(id, displayTitle) {
  return request(`/papers/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    json: { display_title: displayTitle },
  })
}

/** 删除论文（软删除 + 后台清理） */
export function deletePaper(id) {
  return request(`/papers/${encodeURIComponent(id)}`, { method: 'DELETE' })
}

/**
 * 论文原始文件访问地址（签名 URL）。
 * 后端会返回带 ?st= 的 file_url；未返回时按契约路径兜底。
 */
export function fileUrlOf(detail) {
  if (!detail) return ''
  if (detail.file_url) return detail.file_url
  if (detail.id) return `/api/v1/papers/${detail.id}/file`
  return ''
}

export function reparsePaper(id) {
  return request(`/papers/${id}/parse`, { method: 'POST', json: { force: true } })
}

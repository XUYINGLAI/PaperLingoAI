import { reactive } from 'vue'
import { route } from '../router.js'
import { getMeta } from '../api/meta.js'

/**
 * 全局应用状态（reactive 单例，未引入 Pinia）。
 * 包含：当前路由引用、toast、运行配置 meta、阅读偏好设置、主题。
 */

const SETTINGS_KEY = 'paperlingo:settings'

const DEFAULT_SETTINGS = {
  mode: 'bilingual', // bilingual | original | translation
  layout: 'stacked', // stacked | side
  fontSize: 17, // 15–22
  theme: 'light', // light | system（本版只验收浅色）
}

function loadSettings() {
  try {
    const raw = localStorage.getItem(SETTINGS_KEY)
    if (!raw) return { ...DEFAULT_SETTINGS }
    const parsed = JSON.parse(raw)
    const merged = { ...DEFAULT_SETTINGS, ...parsed }
    // 合法性校验，防止损坏的本地数据导致界面异常
    if (!['bilingual', 'original', 'translation'].includes(merged.mode)) merged.mode = 'bilingual'
    if (!['stacked', 'side'].includes(merged.layout)) merged.layout = 'stacked'
    if (!Number.isFinite(merged.fontSize)) merged.fontSize = 17
    merged.fontSize = Math.min(22, Math.max(15, Math.round(merged.fontSize)))
    if (!['light', 'system'].includes(merged.theme)) merged.theme = 'light'
    return merged
  } catch {
    return { ...DEFAULT_SETTINGS }
  }
}

export const app = reactive({
  route,
  toasts: [],
  meta: null, // GET /meta 结果；不可达时为 null
  settings: loadSettings(),
  booted: false,
})

let toastSeed = 0

/**
 * 全局轻提示（3 秒自动消失）。
 * type: info | success | error | warning
 */
export function showToast(message, type = 'info', duration = 3000) {
  if (!message) return
  const id = ++toastSeed
  app.toasts.push({ id, message, type })
  window.setTimeout(() => {
    const index = app.toasts.findIndex((t) => t.id === id)
    if (index >= 0) app.toasts.splice(index, 1)
  }, duration)
}

/** 关闭指定 toast */
export function dismissToast(id) {
  const index = app.toasts.findIndex((t) => t.id === id)
  if (index >= 0) app.toasts.splice(index, 1)
}

/* ---------- 浮层滚动锁（对话框/抽屉可叠加，计数归零才恢复） ---------- */

let bodyLockCount = 0

export function lockBodyScroll() {
  bodyLockCount += 1
  if (bodyLockCount === 1) document.body.style.overflow = 'hidden'
}

export function unlockBodyScroll() {
  bodyLockCount = Math.max(0, bodyLockCount - 1)
  if (bodyLockCount === 0) document.body.style.overflow = ''
}

/**
 * 保存阅读偏好到 localStorage 并即时生效。
 * patch 为部分设置对象；成功时默认轻提示“已保存”。
 */
export function saveSettings(patch, { silent = false } = {}) {
  Object.assign(app.settings, patch)
  app.settings.fontSize = Math.min(22, Math.max(15, Math.round(app.settings.fontSize)))
  try {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(app.settings))
  } catch {
    // localStorage 不可用时只保留内存状态
  }
  applyTheme()
  if (!silent) showToast('已保存', 'success')
}

/** 恢复默认阅读偏好（不影响词库与术语） */
export function resetSettings() {
  Object.assign(app.settings, DEFAULT_SETTINGS)
  try {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(app.settings))
  } catch {
    // 忽略
  }
  applyTheme()
  showToast('已恢复默认阅读设置', 'success')
}

/**
 * 应用主题。P5：本版只验收浅色，因此“跟随系统”也固定渲染浅色，
 * 仅记录用户偏好，待深色验收后启用。
 */
export function applyTheme() {
  const root = document.documentElement
  root.dataset.theme = 'light'
}

/** 上传限制（meta 不可达时用契约默认值） */
export function uploadLimits() {
  const limits = app.meta?.upload_limits || {}
  return {
    maxPdfMb: limits.max_pdf_mb ?? 50,
    maxDocxMb: limits.max_docx_mb ?? 20,
    maxPdfPages: limits.max_pdf_pages ?? 500,
  }
}

/**
 * 应用启动：加载 /meta 用于轮询间隔与上传限制。
 * 后端不可达时静默降级（meta=null），不弹错误——各页面请求自身会显示错误态。
 */
export function bootApp() {
  if (app.booted) return
  app.booted = true
  applyTheme()
  getMeta()
    .then((meta) => {
      app.meta = meta
    })
    .catch(() => {
      app.meta = null
    })
}

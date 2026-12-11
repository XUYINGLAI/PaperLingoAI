/**
 * 通用格式化与文案映射。
 * 原则：错误提示先说发生了什么，再说下一步；不展示原始 JSON/堆栈。
 */

/* ---------- 时间 ---------- */

const dateTimeFormatter = new Intl.DateTimeFormat('zh-CN', {
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
})

const dateFormatter = new Intl.DateTimeFormat('zh-CN', {
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
})

/** ISO 时间 → "2026/12/08 19:30"；无效值返回 "—" */
export function formatDateTime(value) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  return dateTimeFormatter.format(date)
}

/** ISO 时间 → "2026/12/08" */
export function formatDate(value) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  return dateFormatter.format(date)
}

/** 相对时间：刚刚 / n 分钟前 / n 小时前 / n 天前 / 具体日期 */
export function formatRelative(value) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  const diff = Date.now() - date.getTime()
  if (diff < 60 * 1000) return '刚刚'
  if (diff < 60 * 60 * 1000) return `${Math.floor(diff / 60000)} 分钟前`
  if (diff < 24 * 60 * 60 * 1000) return `${Math.floor(diff / 3600000)} 小时前`
  if (diff < 7 * 24 * 60 * 60 * 1000) return `${Math.floor(diff / 86400000)} 天前`
  return formatDate(value)
}

/* ---------- 数字与文件 ---------- */

/** 数值百分比；空值 → "0%" */
export function formatPercent(value) {
  const num = Number(value)
  if (!Number.isFinite(num)) return '0%'
  return `${Math.round(Math.max(0, Math.min(100, num)))}%`
}

/** 文件大小：B / KB / MB */
export function formatFileSize(bytes) {
  const num = Number(bytes)
  if (!Number.isFinite(num) || num <= 0) return '—'
  if (num < 1024) return `${num} B`
  if (num < 1024 * 1024) return `${(num / 1024).toFixed(1)} KB`
  return `${(num / (1024 * 1024)).toFixed(1)} MB`
}

/* ---------- 论文/任务状态文案 ---------- */

/**
 * display_status 推导（后端未给 display_status 时的兜底）。
 * CR-006：自动词汇提取已停用；旧数据 display_status=vocabulary 按可阅读处理，
 * vocabulary_status 不参与完成判定。
 */
export function displayStatusOf(paper) {
  if (!paper) return 'failed'
  if (paper.display_status) {
    return paper.display_status === 'vocabulary' ? 'ready' : paper.display_status
  }
  const { parse_status, translation_status } = paper
  if (parse_status === 'failed') return 'failed'
  if (parse_status === 'not_started' || parse_status === 'queued') {
    return paper.source_type === 'url' ? 'importing' : 'parsing'
  }
  if (parse_status === 'running') return 'parsing'
  if (translation_status === 'queued' || translation_status === 'running') return 'translating'
  // 解析成功即原文可读；翻译失败或部分完成归为 partial
  if (translation_status === 'failed' || translation_status === 'partial') {
    return 'partial'
  }
  return 'ready'
}

const DISPLAY_STATUS_LABELS = {
  importing: '导入中',
  parsing: '解析中',
  translating: '翻译中',
  ready: '已就绪',
  partial: '部分失败',
  failed: '失败',
  not_started: '未开始',
}

export function displayStatusLabel(status) {
  // 旧数据遗留的 vocabulary 按“已就绪”展示（CR-006）
  const normalized = status === 'vocabulary' ? 'ready' : status
  return DISPLAY_STATUS_LABELS[normalized] || normalized || '未知状态'
}

/** 论文状态胶囊文案；翻译中且已知进度时追加百分比 */
export function paperStatusText(paper, translationPercent) {
  if (!paper) return '未知状态'
  const status = displayStatusOf(paper)
  if (status === 'translating') {
    const percent =
      translationPercent ?? paper.progress?.translation ?? paper.progress?.overall
    return percent === undefined || percent === null
      ? '翻译中'
      : `翻译中 ${formatPercent(percent)}`
  }
  return displayStatusLabel(status)
}

const JOB_TYPE_LABELS = {
  url_import: '导入论文',
  parse: '解析论文',
  translate: '翻译论文',
  translate_block: '翻译本段',
  cleanup: '清理资源',
}

export function jobTypeLabel(type) {
  return JOB_TYPE_LABELS[type] || type || '任务'
}

const JOB_STAGE_LABELS = {
  queued: '排队中',
  running: '处理中',
  validate: '校验地址中',
  download: '下载中',
  fetch: '下载中',
  store: '保存中',
  prepare: '术语准备中',
  parse: '解析中',
  persist: '保存结果中',
  translate: '翻译中',
  finished: '已完成',
}

export function jobStageText(job) {
  if (!job) return ''
  if (!job.stage) return jobTypeLabel(job.job_type)
  return JOB_STAGE_LABELS[job.stage] || job.stage
}

const JOB_STATUS_LABELS = {
  queued: '排队中',
  running: '处理中',
  succeeded: '已完成',
  failed: '失败',
  canceled: '已取消',
}

export function jobStatusLabel(status) {
  return JOB_STATUS_LABELS[status] || status || '未知'
}

/* ---------- 各类枚举中文映射 ---------- */

export function sourceTypeLabel(type) {
  const map = { pdf: 'PDF', docx: 'DOCX', url: 'URL' }
  return map[type] || type || '未知来源'
}

export function difficultyText(difficulty, difficultySource) {
  if (!difficulty) return '—'
  return difficultySource === 'model_estimate' ? `${difficulty}（估计）` : difficulty
}

export function categoryLabel(category) {
  const map = {
    model: '模型',
    algorithm: '算法',
    dataset: '数据集',
    framework: '框架',
    person: '人物',
    organization: '机构',
    abbreviation: '缩写',
    custom: '自定义',
    other: '其他',
    academic: '学术词汇',
    technical: '专业术语',
    phrase: '短语',
    user_focus: '重点关注',
  }
  return map[category] || category || '其他'
}

export function learningStatusLabel(status) {
  const map = {
    new: '新收藏',
    learning: '学习中',
    reviewing: '复习中',
    mastered: '已掌握',
  }
  return map[status] || status || '—'
}

export function reviewResultLabel(result) {
  const map = { unknown: '不认识', fuzzy: '模糊', known: '认识' }
  return map[result] || result || '—'
}

/* ---------- 错误码 → 中文提示 ---------- */

const ERROR_MESSAGES = {
  NETWORK_ERROR: '无法连接后端服务，请确认后端已启动，然后重试。',
  VALIDATION_ERROR: '提交的信息不完整或格式不正确，请检查后重试。',
  URL_NOT_ALLOWED: '该地址不被允许访问（仅支持公网 http/https 地址），请更换地址或上传本地文件。',
  INVALID_CURSOR: '列表数据已更新，请重新加载。',
  UNAUTHORIZED: '登录状态已失效，请重新登录。',
  INVALID_TOKEN: '登录状态已失效，请重新登录。',
  TOKEN_EXPIRED: '登录状态已过期，请重新登录。',
  INVALID_MEDIA_TOKEN: '文件链接已过期，请刷新页面或重新获取后再试。',
  FORBIDDEN: '当前操作没有权限。',
  REGISTRATION_DISABLED: '当前为单用户模式，不开放注册。',
  AUTH_DISABLED: '当前为单用户模式，无需登录。',
  SYSTEM_TERM_READONLY: '系统术语不可修改。',
  USER_DISABLED: '账号已被禁用，请联系负责人。',
  PAPER_NOT_FOUND: '论文不存在或已被删除，请返回我的论文查看。',
  INVALID_TITLE: '论文名称不合法：请去除首尾空白，长度 1–200 个字符，且不能包含控制字符。',
  INVALID_WORD: '只能收藏单个英文单词（可含连字符或所有格），请重新选择。',
  JOB_NOT_FOUND: '任务不存在或已被清理，请刷新页面查看最新状态。',
  BLOCK_NOT_FOUND: '段落不存在，请刷新内容后重试。',
  FIGURE_NOT_FOUND: '图片不存在，请刷新后重试。',
  SECTION_NOT_FOUND: '章节不存在，请刷新目录后重试。',
  GLOSSARY_TERM_NOT_FOUND: '术语不存在，请刷新后重试。',
  VOCABULARY_ITEM_NOT_FOUND: '词汇条目不存在，请刷新后重试。',
  SAVED_WORD_NOT_FOUND: '词库记录不存在，可能已被删除，请刷新词库。',
  PAPER_DUPLICATE: '这篇论文已经导入过，请直接打开已有论文。',
  EMAIL_EXISTS: '该邮箱已注册。',
  TERM_EXISTS: '同名术语已存在。',
  JOB_ACTIVE: '已有进行中的任务，请等待当前任务完成。',
  JOB_NOT_RETRYABLE: '当前任务状态不支持重试，请刷新后查看最新状态。',
  JOB_NOT_CANCELABLE: '任务已经结束，无法取消。',
  PAPER_NOT_PARSED: '论文尚未解析完成，请等待解析结束后再试。',
  PAPER_IMPORTING: '论文还在导入中，请等待导入完成。',
  PAPER_ALREADY_PARSED: '论文已经解析完成，可直接阅读。',
  BLOCK_ALREADY_TRANSLATED: '该段落已有译文，请使用“重新翻译本段”。',
  BLOCK_NOT_TRANSLATABLE: '该段落类型不参与翻译（公式/代码/参考文献/图片）。',
  IDEMPOTENCY_KEY_REUSED: '重复的请求已提交过，请刷新后重试。',
  IDEMPOTENCY_IN_PROGRESS: '请求正在处理中，请稍后重试。',
  FILE_GONE: '原始文件已被清理，无法下载。',
  FILE_TOO_LARGE: '文件超过大小限制，请压缩或拆分后重新上传。',
  UNSUPPORTED_MEDIA_TYPE: '仅支持 PDF 或 DOCX 文件，请更换文件后重试。',
  INVALID_FILE: '文件无法读取（可能已损坏、被加密或页数超限），请更换文件后重试。',
  WEAK_PASSWORD: '密码长度不足。',
  RATE_LIMITED: '操作太频繁，请稍等片刻再试。',
  INTERNAL_ERROR: '服务端处理出错，请稍后重试。',
  SERVICE_UNAVAILABLE: '后端服务暂不可用，请稍后重试。',
  NOT_IMPLEMENTED: '该功能暂未开放。',
  // 异步任务错误码
  URL_FETCH_FAILED: '论文地址无法访问（下载失败或超时），请改为上传本地文件。',
  URL_ACCESS_DENIED: '该论文需要登录或付费才能访问，系统不会绕过限制，请上传本地文件。',
  PARSE_FAILED: '论文解析失败，原始文件已保留，可重试或查看原文件。',
  OCR_FAILED: '扫描件文字识别失败，请查看原始文件。',
  PERSIST_FAILED: '结果保存失败，请稍后重试。',
  JSON_INVALID: '翻译结果格式异常，可重试本段。',
  PLACEHOLDER_MISSING: '术语占位符校验未通过，可重试本段。',
  HEARTBEAT_TIMEOUT: '任务处理超时被中断，请重试。',
}

/**
 * 上游翻译服务的异步错误码按后缀识别。
 * 契约 7.2 A4 要求前端源码与构建产物中不出现上游服务名连写，
 * 因此这里不做品牌名常量，只按通用后缀映射为中文。
 */
function upstreamAsyncMessage(code) {
  if (typeof code !== 'string') return null
  if (code.endsWith('SEEK_TIMEOUT')) return '翻译服务响应超时，请稍后重试。'
  if (code.endsWith('SEEK_RATE_LIMITED')) return '翻译服务请求过于频繁，请稍后重试。'
  if (code.endsWith('SEEK_ERROR')) return '翻译服务暂时不可用，请稍后重试。'
  return null
}

/**
 * 错误码映射为中文提示；未知码使用服务端 message 兜底并追加“请稍后重试”。
 */
export function errorMessage(code, fallback) {
  if (code && ERROR_MESSAGES[code]) return ERROR_MESSAGES[code]
  const upstream = upstreamAsyncMessage(code)
  if (upstream) return upstream
  if (fallback && typeof fallback === 'string') return fallback
  return '操作没有成功，请稍后重试。'
}

/** 统一把 ApiError / Error 转成可展示文案 */
export function errorTextOf(error) {
  if (!error) return '操作没有成功，请稍后重试。'
  if (error.code) return errorMessage(error.code, error.message)
  if (error.message) return error.message
  return '操作没有成功，请稍后重试。'
}

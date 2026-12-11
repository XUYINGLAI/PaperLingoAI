/**
 * 纯文本 → 富文本 run 数组（术语高亮）。
 * 不使用 HTML 注入指令：模板按 run 逐段插值渲染 <span>。
 *
 * run 结构：
 *   { type: 'text', text }
 *   { type: 'term', text, term: { original, ... } }
 *
 * 匹配优先级（契约 5.4）：
 * 1. protected_terms[].spans（基于 original_text 的左闭右开偏移，最精确）；
 * 2. 无 spans 时按术语英文原词做最长匹配兜底（大小写敏感优先）。
 * 译文中的术语按相同原词字面匹配（调用方传入去掉 spans 的术语表）。
 */

/** 英文单词边界字符（字母/数字）；术语两侧不能紧贴字母数字，避免匹配到词内部 */
function isWordChar(ch) {
  return !!ch && /[A-Za-z0-9]/.test(ch)
}

function isWordAt(text, index, length) {
  const before = text[index - 1]
  const after = text[index + length]
  return !isWordChar(before) && !isWordChar(after)
}

/**
 * 用术语原词扫描文本，返回所有 [start, end) 命中。
 * 大小写敏感优先：先精确匹配；若术语声明 case_sensitive=false，
 * 再补充一次忽略大小写的匹配（避免重复）。
 */
function scanTerm(text, term) {
  const needle = term?.original
  const found = []
  if (!needle) return found

  // 1) 大小写敏感精确匹配
  let from = 0
  while (from <= text.length - needle.length) {
    const idx = text.indexOf(needle, from)
    if (idx === -1) break
    if (isWordAt(text, idx, needle.length)) {
      found.push({ start: idx, end: idx + needle.length, term })
      from = idx + needle.length
    } else {
      from = idx + 1
    }
  }

  // 2) case_sensitive === false 时补充不区分大小写的匹配
  if (term.case_sensitive === false && !found.length) {
    const lowerText = text.toLowerCase()
    const lowerNeedle = needle.toLowerCase()
    let pos = 0
    while (pos <= lowerText.length - lowerNeedle.length) {
      const idx = lowerText.indexOf(lowerNeedle, pos)
      if (idx === -1) break
      if (isWordAt(lowerText, idx, lowerNeedle.length)) {
        found.push({ start: idx, end: idx + lowerNeedle.length, term })
        pos = idx + lowerNeedle.length
      } else {
        pos = idx + 1
      }
    }
  }
  return found
}

/**
 * 把文本切分为 text/term run 数组。
 * @param {string} text 原文或译文
 * @param {Array} terms  protected_terms 数组
 * @param {Object} [options]
 * @param {boolean} [options.useSpans=true] 是否使用 spans（译文传 false，按字面匹配）
 */
export function splitTextRuns(text, terms = [], options = {}) {
  const { useSpans = true } = options
  if (!text) return []
  const termList = Array.isArray(terms) ? terms.filter((t) => t && t.original) : []
  if (!termList.length) return [{ type: 'text', text }]

  const matches = []
  const termWithSpans = new Set()

  // 1) 显式 spans（仅原文使用，偏移基于 original_text）
  if (useSpans) {
    for (const term of termList) {
      const spans = Array.isArray(term.spans) ? term.spans : []
      let hasValidSpan = false
      for (const span of spans) {
        const start = Number(span?.start)
        const end = Number(span?.end)
        if (!Number.isInteger(start) || !Number.isInteger(end)) continue
        if (start < 0 || end > text.length || end <= start) continue
        matches.push({ start, end, term })
        hasValidSpan = true
      }
      if (hasValidSpan) termWithSpans.add(term)
    }
  }

  // 2) 兜底字面匹配：
  //    - 没有任何 spans 的术语，或调用方要求纯字面匹配（译文）
  //    - 同一术语已由 spans 覆盖时不重复扫描，避免重叠重复
  for (const term of termList) {
    if (useSpans && termWithSpans.has(term)) continue
    matches.push(...scanTerm(text, term))
  }

  if (!matches.length) return [{ type: 'text', text }]

  // 3) 处理重叠：按起点升序、长度降序（最长匹配优先），跳过与已接受区间重叠的命中
  matches.sort((a, b) => a.start - b.start || b.end - b.start - (a.end - a.start))
  const accepted = []
  let lastEnd = 0
  for (const match of matches) {
    if (match.start >= lastEnd) {
      accepted.push(match)
      lastEnd = match.end
    }
  }

  // 4) 生成 runs，合并纯文本片段
  const runs = []
  let cursor = 0
  for (const match of accepted) {
    if (match.start > cursor) {
      runs.push({ type: 'text', text: text.slice(cursor, match.start) })
    }
    runs.push({
      type: 'term',
      text: text.slice(match.start, match.end),
      term: match.term,
    })
    cursor = match.end
  }
  if (cursor < text.length) {
    runs.push({ type: 'text', text: text.slice(cursor) })
  }
  return runs
}

/** 术语归一化键（用于 glossary 映射与去重） */
export function normalizeTerm(term) {
  return String(term || '').trim().toLowerCase()
}

/**
 * 从已加载 blocks 聚合受保护术语。
 * 返回 [{ normalized, original, category, count, firstBlockId }]，
 * 按出现次数降序（次数相同保持首次出现顺序）。
 */
export function aggregateBlockTerms(blocks = []) {
  const map = new Map()
  let order = 0
  for (const block of blocks) {
    const terms = Array.isArray(block?.protected_terms) ? block.protected_terms : []
    for (const term of terms) {
      if (!term?.original) continue
      const key = normalizeTerm(term.original)
      if (!key) continue
      if (!map.has(key)) {
        map.set(key, {
          normalized: key,
          original: term.original,
          category: term.category || 'other',
          count: 0,
          firstBlockId: block.id,
          firstOrder: order++,
        })
      }
      map.get(key).count += 1
    }
  }
  return [...map.values()].sort(
    (a, b) => b.count - a.count || a.firstOrder - b.firstOrder
  )
}

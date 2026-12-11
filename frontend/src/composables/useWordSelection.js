import { watch, onBeforeUnmount, getCurrentInstance } from 'vue'

/**
 * 划词选词（契约 5.4 / CR-004）：
 * 双击英文单词，或选中单个英文单词后触发回调。
 * 仅识别单个英文单词：允许连字符与直/弯所有格，长度与后端一致（≤50）；
 * 短语（含空格的多词）不触发。
 * 返回 { word, blockId, rect }，由调用方决定查词/浮卡行为。
 *
 * @param {Object} options
 * @param {import('vue').Ref<HTMLElement|null>} options.containerRef
 * @param {() => boolean} [options.enabled] 是否启用（如阅读模式加载完成）
 * @param {(payload:{word:string, blockId:string, rect:DOMRect|Object})=>void} options.onSelect
 */
const WORD_RE = /^[A-Za-z][A-Za-z'’‘-]*$/
const MAX_WORD_LENGTH = 50
// 单词内部允许的字符：字母、连字符、直/弯单引号（所有格）
const WORD_CHAR_RE = /[A-Za-z'’‘-]/
// 首尾的连字符/引号不属于单词本体，选中后统一剔除
const TRIM_EDGE_RE = /^[-'’‘]+|[-'’‘]+$/g

export function useWordSelection(options) {
  const { containerRef, enabled, onSelect } = options
  let attachedEl = null
  let mouseUpTimer = null

  function isEnabled() {
    return typeof enabled === 'function' ? enabled() : true
  }

  function isValidWord(text) {
    if (!text) return false
    const word = text.trim()
    return word.length > 0 && word.length <= MAX_WORD_LENGTH && WORD_RE.test(word)
  }

  function resolveBlockId(node) {
    const el = node?.nodeType === Node.TEXT_NODE ? node.parentElement : node
    const blockEl = el?.closest?.('[data-block-id]')
    return blockEl?.getAttribute('data-block-id') || null
  }

  /** 从点击坐标处的文本节点截取完整英文单词 */
  function wordAtPoint(x, y) {
    let range = null
    if (document.caretRangeFromPoint) {
      range = document.caretRangeFromPoint(x, y)
    } else if (document.caretPositionFromPoint) {
      const position = document.caretPositionFromPoint(x, y)
      if (position) {
        range = document.createRange()
        range.setStart(position.offsetNode, position.offset)
        range.setEnd(position.offsetNode, position.offset)
      }
    }
    if (!range) return null
    const node = range.startContainer
    if (node.nodeType !== Node.TEXT_NODE) return null
    const text = node.data || ''
    let start = range.startOffset
    let end = range.startOffset
    while (start > 0 && WORD_CHAR_RE.test(text[start - 1])) start -= 1
    while (end < text.length && WORD_CHAR_RE.test(text[end])) end += 1
    const raw = text.slice(start, end).replace(TRIM_EDGE_RE, '')
    if (!isValidWord(raw)) return null
    // 用 range 计算单词在视口中的位置（供浮卡定位）
    try {
      const wordRange = document.createRange()
      wordRange.setStart(node, start)
      wordRange.setEnd(node, end)
      return { word: raw, rect: wordRange.getBoundingClientRect() }
    } catch {
      return { word: raw, rect: null }
    }
  }

  function emitSelection(word, blockId, rect) {
    if (!word || !blockId) return
    if (onSelect) onSelect({ word, blockId, rect })
  }

  function handleDblClick(event) {
    if (!isEnabled()) return
    // 术语 span 的点击由术语浮卡处理，避免双重弹层
    if (event.target?.closest?.('.term')) return

    let word = ''
    let rect = null
    const selection = window.getSelection()
    if (selection && !selection.isCollapsed) {
      const text = selection.toString().trim()
      if (isValidWord(text)) {
        word = text
        try {
          rect = selection.getRangeAt(0).getBoundingClientRect()
        } catch {
          rect = null
        }
      }
    }
    if (!word) {
      const point = wordAtPoint(event.clientX, event.clientY)
      if (point) {
        word = point.word
        rect = point.rect
      }
    }
    if (!word) return

    const blockId = resolveBlockId(event.target)
    if (!blockId) return

    emitSelection(
      word,
      blockId,
      rect || {
        top: event.clientY,
        bottom: event.clientY,
        left: event.clientX,
        right: event.clientX,
        width: 0,
        height: 0,
      }
    )
  }

  function handleMouseUp(event) {
    if (!isEnabled()) return
    // 等浏览器完成选区计算
    if (mouseUpTimer) clearTimeout(mouseUpTimer)
    mouseUpTimer = setTimeout(() => {
      mouseUpTimer = null
      const selection = window.getSelection()
      if (!selection || selection.isCollapsed) return
      const text = selection.toString().trim()
      if (!isValidWord(text)) return

      const anchorNode = selection.anchorNode
      const blockId = resolveBlockId(anchorNode)
      if (!blockId) return
      let rect = null
      try {
        rect = selection.getRangeAt(0).getBoundingClientRect()
      } catch {
        rect = null
      }
      emitSelection(text, blockId, rect)
    }, 10)
  }

  function attach(el) {
    if (attachedEl === el) return
    detach()
    attachedEl = el
    el.addEventListener('dblclick', handleDblClick)
    el.addEventListener('mouseup', handleMouseUp)
  }

  function detach() {
    if (attachedEl) {
      attachedEl.removeEventListener('dblclick', handleDblClick)
      attachedEl.removeEventListener('mouseup', handleMouseUp)
      attachedEl = null
    }
    if (mouseUpTimer) {
      clearTimeout(mouseUpTimer)
      mouseUpTimer = null
    }
  }

  watch(
    () => containerRef?.value,
    (el) => {
      if (el) attach(el)
    },
    { immediate: true }
  )

  if (getCurrentInstance()) {
    onBeforeUnmount(detach)
  }

  return { attach, detach }
}

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import ReaderLayout from '../components/reader/ReaderLayout.vue'
import ReaderToolbar from '../components/reader/ReaderToolbar.vue'
import OutlineSidebar from '../components/reader/OutlineSidebar.vue'
import BlockRenderer from '../components/reader/BlockRenderer.vue'
import TermPopover from '../components/reader/TermPopover.vue'
import WordPopover from '../components/reader/WordPopover.vue'
import EmptyState from '../components/common/EmptyState.vue'
import ErrorState from '../components/common/ErrorState.vue'
import ProgressBar from '../components/common/ProgressBar.vue'
import ConfirmDialog from '../components/common/ConfirmDialog.vue'
import StatusChip from '../components/common/StatusChip.vue'
import OriginalPdfPane from '../components/reader/OriginalPdfPane.vue'
import { route, back } from '../router.js'
import { getPaper, fileUrlOf, reparsePaper } from '../api/papers.js'
import { retryJob, cancelJob } from '../api/jobs.js'
import { getOutline, getAllContent, getAllFigures, getProgress } from '../api/reading.js'
import { getAllTranslations, startTranslate, retranslateBlock } from '../api/translation.js'
import { getGlossaryMapTerms } from '../api/glossary.js'
import { useJobWatcher, isActiveJob } from '../composables/useJobWatcher.js'
import { useReadingAnchor } from '../composables/useReadingAnchor.js'
import { useWordSelection } from '../composables/useWordSelection.js'
import {
  readerStore,
  resetReaderStore,
  setGlossaryTerms,
  mergeFiguresIntoBlocks,
  applyTranslations,
  glossaryLookup,
} from '../stores/reader.js'
import {
  lookupWordState,
  lookupPaperWord,
  collectPaperWord,
  uncollectPaperWord,
  defineVocabularyEntry,
} from '../stores/vocabulary.js'
import { app, saveSettings, showToast } from '../stores/app.js'
import {
  displayStatusLabel,
  displayStatusOf,
  errorMessage,
  errorTextOf,
  jobStageText,
} from '../utils/format.js'

/**
 * 阅读页（核心）：
 * - 论文详情 → 未解析面板（轮询解析 job）或正文；
 * - outline/content（循环分页 limit=200）/figures/progress 并行加载，局部失败不阻塞；
 * - 三栏 + 工具栏 + 模式/排布/字号切换（保持块锚点）；
 * - 阅读进度：2s 防抖保存、页面隐藏 keepalive 保存、深链块优先恢复；
 * - 翻译运行中轮询任务并增量合并译文；失败块单段重试；顶部部分失败横幅；
 * - 术语浮卡、划词任意单词浮卡（CR-006：不再展示右侧重点词汇列表）。
 */

const paperId = computed(() => route.params.id)
const layoutRef = ref(null)
const containerRef = computed(() => layoutRef.value?.mainEl || null)

const paper = ref(null)
const initialLoading = ref(true)
const notFound = ref(false)
const pageError = ref(null)

const outline = ref([])
const outlineError = ref(null)
const blocks = ref([])
const progress = ref(null)
const contentLoading = ref(false)
const contentError = ref(null)

const glossaryLoading = ref(false)

const mode = ref(app.settings.mode)
const layoutPref = ref(app.settings.layout)
const fontSize = ref(app.settings.fontSize)
const outlineOpen = ref(false)
const narrowHintDismissed = ref(false)

const translating = ref(false)
const translateJob = ref(null)
const translationPercent = ref(0)
const bannerDismissed = ref(false)
const retranslateDialogOpen = ref(false)
const retranslateStarting = ref(false)

const parseJob = ref(null)
const reparseDialogOpen = ref(false)
const submittingReparse = ref(false)
const reparseBusy = computed(() =>
  submittingReparse.value || isActiveJob(parseJob.value?.status)
)
const parsePollError = ref(null)
const parseCancelling = ref(false)
const parseRetrying = ref(false)

const termPopover = ref(null)
const wordPopover = ref(null)
const wordCollecting = ref(false)
const wordDefining = ref(false)
let termTrigger = null

let parseWatcher = null
let parseTimer = null
let translateWatcher = null
let translateStatusTimer = null
let lastTranslateProgress = -1
let translationRefreshing = false
let translationRefreshQueued = false
let progressSaveWarned = false
const blockWatchers = new Set()
const retryingBlockIds = new Set()

/* ---------- 阅读锚点 ---------- */
const anchor = useReadingAnchor({
  containerRef,
  getBlocks: () => blocks.value,
  getPaperId: () => paperId.value,
  onSaveError() {
    if (!progressSaveWarned) {
      progressSaveWarned = true
      showToast('阅读进度暂未保存，稍后会自动重试。', 'warning')
    }
  },
})
const { currentBlock, percent } = anchor
const currentSectionId = computed(() => currentBlock.value?.section_id || '')
const fileUrl = computed(() => (paper.value ? fileUrlOf(paper.value) : ''))
const currentPage = computed(() => currentBlock.value?.page_number ?? null)

/* ---------- 划词选词 ---------- */
useWordSelection({
  containerRef,
  enabled: () =>
    Boolean(paper.value) && !contentLoading.value && blocks.value.length > 0,
  onSelect: handleWordSelected,
})

/* ---------- 布局可用宽度（左右排布阈值） ---------- */
const mainWidth = ref(typeof window !== 'undefined' ? window.innerWidth : 1280)
let resizeObserver = null
const canSide = computed(() => mainWidth.value >= 680)
const effectiveLayout = computed(() =>
  layoutPref.value === 'side' && canSide.value ? 'side' : 'stacked'
)
const showNarrowHint = computed(
  () =>
    layoutPref.value === 'side' &&
    !canSide.value &&
    !narrowHintDismissed.value &&
    mode.value === 'bilingual'
)

watch(
  containerRef,
  (el, oldEl) => {
    if (resizeObserver) {
      resizeObserver.disconnect()
      resizeObserver = null
    }
    if (!el) return
    mainWidth.value = el.clientWidth
    if (typeof ResizeObserver !== 'undefined') {
      resizeObserver = new ResizeObserver((entries) => {
        for (const entry of entries) mainWidth.value = entry.contentRect.width
      })
      resizeObserver.observe(el)
    }
    if (oldEl) oldEl.removeEventListener('scroll', handleMainScroll)
    el.addEventListener('scroll', handleMainScroll, { passive: true })
  },
  { immediate: true }
)

/* ---------- 回到顶部 ---------- */
const showBackTop = ref(false)

function handleMainScroll() {
  const el = containerRef.value
  if (!el) return
  showBackTop.value = el.scrollTop > el.clientHeight
}

function backToTop() {
  const el = containerRef.value
  if (!el) return
  const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches
  el.scrollTo({ top: 0, behavior: reduced ? 'auto' : 'smooth' })
}

/* ---------- 翻译失败统计 ---------- */
const failedBlocks = computed(() =>
  blocks.value.filter((block) => block.translation_status === 'failed')
)
const failedCount = computed(() => failedBlocks.value.length)
const translationAllFailed = computed(
  () =>
    paper.value?.translation_status === 'failed' &&
    !blocks.value.some((block) => block.translation_status === 'succeeded')
)

/* ---------- CR-002 / CR-003 渲染辅助 ---------- */

/**
 * 兼容旧数据：同一 section 内连续多个 reference 块时，
 * 只有第一个显示“参考文献（不翻译）”标识，避免重复；
 * 新后端正常只返回一个 reference 块，此集合为空。
 */
const referenceContinuationIds = computed(() => {
  const ids = new Set()
  let previousWasReference = false
  let previousSectionId
  for (const block of blocks.value) {
    if (block.block_type === 'reference') {
      if (previousWasReference && previousSectionId === block.section_id) {
        ids.add(block.id)
      }
      previousWasReference = true
      previousSectionId = block.section_id
    } else {
      previousWasReference = false
      previousSectionId = undefined
    }
  }
  return ids
})

/** 当前已加载块 ID 集合，用于判断图注块是否已在正文流中渲染 */
const loadedBlockIds = computed(() => new Set(blocks.value.map((block) => block.id)))

/** figure.caption_block_id 对应的图注块存在时，图注由 CaptionBlock 渲染，FigureBlock 不重复 */
function isFigureCaptionRendered(block) {
  const captionId = block?.figure?.caption_block_id
  return Boolean(captionId && loadedBlockIds.value.has(captionId))
}

/* ---------- 初始化 ---------- */
onMounted(() => {
  bootstrap()
})

async function bootstrap() {
  stopAllRuntime()
  resetReaderStore()
  notFound.value = false
  pageError.value = null
  initialLoading.value = true
  contentLoading.value = false
  contentError.value = null
  outlineError.value = null
  outline.value = []
  blocks.value = []
  progress.value = null
  paper.value = null
  parseJob.value = null
  reparseDialogOpen.value = false
  parsePollError.value = null
  translating.value = false
  translateJob.value = null
  translationPercent.value = 0
  bannerDismissed.value = false
  readerStore.paperId = paperId.value

  loadGlossary()

  try {
    const detail = await getPaper(paperId.value)
    paper.value = detail
    readerStore.paper = detail
  } catch (error) {
    if (error?.code === 'PAPER_NOT_FOUND') {
      notFound.value = true
    } else {
      pageError.value = error
    }
    initialLoading.value = false
    return
  }

  if (!paper.value.readable) {
    // 解析中 / 导入中：展示处理面板并轮询
    initialLoading.value = false
    startParseTracking()
    return
  }

  initialLoading.value = false
  await loadContentAll()
  initializeTranslateTracking()
}

async function loadGlossary() {
  glossaryLoading.value = true
  try {
    const terms = await getGlossaryMapTerms()
    setGlossaryTerms(terms)
  } catch {
    // 术语解释不可用不阻塞阅读；浮卡显示“暂无解释”
  } finally {
    glossaryLoading.value = false
  }
}

/* ---------- 正文加载 ---------- */
async function loadContentAll() {
  contentLoading.value = true
  contentError.value = null
  outlineError.value = null

  const [outlineResult, contentResult, figuresResult, progressResult] =
    await Promise.allSettled([
      getOutline(paperId.value),
      getAllContent(paperId.value),
      getAllFigures(paperId.value),
      getProgress(paperId.value),
    ])

  if (outlineResult.status === 'fulfilled') {
    outline.value = Array.isArray(outlineResult.value?.sections)
      ? outlineResult.value.sections
      : []
    readerStore.outline = outline.value
  } else {
    outline.value = []
    outlineError.value = outlineResult.reason
  }

  if (contentResult.status === 'fulfilled') {
    const items = Array.isArray(contentResult.value) ? [...contentResult.value] : []
    items.sort((a, b) => (a.order_index ?? 0) - (b.order_index ?? 0))
    blocks.value = items
    readerStore.blocks = items
  } else {
    contentError.value = contentResult.reason
    contentLoading.value = false
    return
  }

  if (figuresResult.status === 'fulfilled') {
    mergeFiguresIntoBlocks(Array.isArray(figuresResult.value) ? figuresResult.value : [])
  } else {
    readerStore.figures = []
  }

  if (progressResult.status === 'fulfilled') {
    progress.value = progressResult.value
    readerStore.progress = progress.value
  }

  contentLoading.value = false
  await nextTick()
  // 视口附近的图片加载会改变内容高度；等它们加载完再恢复锚点，
  // 避免恢复时被“尚未撑开”的图片高度夹紧，导致进度百分比跳变。
  await waitForNearbyImages()
  anchor.refreshNodes()
  // 深链 ?block= 优先于阅读进度
  anchor.restore(progress.value, { blockId: route.query.block })
}

/** 等待视口附近（1.5 屏内）的图片加载或失败，上限 1.2s */
function waitForNearbyImages(timeout = 1200) {
  const article = document.querySelector('.reader-article')
  if (!article) return Promise.resolve()
  const limit = window.innerHeight * 1.5
  const images = [...article.querySelectorAll('img')].filter(
    (img) => img.getBoundingClientRect().top < limit
  )
  if (!images.length) return Promise.resolve()
  const all = Promise.all(
    images.map(
      (img) =>
        new Promise((resolve) => {
          if (img.complete) {
            resolve()
            return
          }
          img.addEventListener('load', resolve, { once: true })
          img.addEventListener('error', resolve, { once: true })
        })
    )
  )
  return Promise.race([all, new Promise((resolve) => setTimeout(resolve, timeout))])
}

async function retryLoadContent() {
  if (!paper.value?.readable) {
    refreshWhileUnparsed()
    return
  }
  await loadContentAll()
}

async function reloadOutline() {
  outlineError.value = null
  try {
    const data = await getOutline(paperId.value)
    outline.value = Array.isArray(data?.sections) ? data.sections : []
    readerStore.outline = outline.value
  } catch (error) {
    outlineError.value = error
  }
}

/* ---------- 未解析/导入中轮询 ---------- */
function startParseTracking() {
  const jobs = paper.value?.latest_jobs || {}
  const importRef = jobs.url_import
  const parseRef = jobs.parse
  if (importRef?.id && ['queued', 'running'].includes(importRef.status)) {
    watchParseJob(importRef.id, 'url_import')
  } else if (parseRef?.id) {
    watchParseJob(parseRef.id, 'parse')
  }
  startParsePolling()
}

async function rebuildPaper() {
  const id = paperId.value
  if (reparseBusy.value || translating.value || !paper.value?.readable) return
  submittingReparse.value = true
  try {
    const job = await reparsePaper(id)
    if (paperId.value === id) {
      reparseDialogOpen.value = false
      watchParseJob(job.job_id, 'reparse')
    }
  } catch (error) {
    if (paperId.value === id) showToast(errorTextOf(error), 'error')
  } finally {
    submittingReparse.value = false
  }
}

function watchParseJob(jobId, jobType = 'parse') {
  stopParseWatcher()
  parseJob.value = { id: jobId, status: 'queued', progress: 0, job_type: jobType }
  parseWatcher = useJobWatcher({
    jobId,
    onUpdate(job) {
      parseJob.value = job
      parsePollError.value = null
    },
    onDone(job) {
      parseJob.value = job
      if (jobType === 'reparse') {
        showToast(
          job.status === 'succeeded' ? '重新解析已完成。' : job.error_message || '重新解析未完成。',
          job.status === 'succeeded' ? 'success' : 'error'
        )
      }
      refreshWhileUnparsed()
    },
    onError(error) {
      parsePollError.value = error
      if (jobType === 'reparse') {
        showToast('解析进度查询失败，正在尝试刷新论文状态。', 'warning')
        startParsePolling()
      }
    },
  })
}

function stopParseWatcher() {
  if (parseWatcher) {
    parseWatcher.stop()
    parseWatcher = null
  }
}

function startParsePolling() {
  stopParsePolling()
  parseTimer = setInterval(refreshWhileUnparsed, 3000)
}

function stopParsePolling() {
  if (parseTimer) {
    clearInterval(parseTimer)
    parseTimer = null
  }
}

async function refreshWhileUnparsed() {
  if (!paper.value?.id) return
  try {
    const detail = await getPaper(paperId.value)
    paper.value = detail
    readerStore.paper = detail
    const jobs = detail.latest_jobs || {}
    const parseRef = jobs.parse
    if (parseRef?.id && parseRef.id === parseJob.value?.id && parsePollError.value) {
      parseJob.value = parseRef
      if (isActiveJob(parseRef.status)) return
      parsePollError.value = null
    }
    if (detail.readable) {
      stopParseWatcher()
      stopParsePolling()
      await loadContentAll()
      initializeTranslateTracking()
      return
    }
    const importRef = jobs.url_import
    if (
      importRef?.id &&
      ['queued', 'running'].includes(importRef.status) &&
      importRef.id !== parseJob.value?.id
    ) {
      watchParseJob(importRef.id, 'url_import')
    } else if (parseRef?.id && parseRef.id !== parseJob.value?.id) {
      watchParseJob(parseRef.id, 'parse')
    }
  } catch (error) {
    if (error?.code === 'PAPER_NOT_FOUND') {
      notFound.value = true
      stopParseWatcher()
      stopParsePolling()
    }
  }
}

const parseProgress = computed(() => {
  const job = parseJob.value || urlImportJob.value
  const value = Number(job?.progress)
  return Number.isFinite(value) ? value : null
})

const urlImportJob = computed(() => paper.value?.latest_jobs?.url_import || null)

const urlImportFailed = computed(
  () =>
    urlImportJob.value?.status === 'failed' ||
    urlImportJob.value?.status === 'canceled'
)

const parseFailed = computed(
  () =>
    urlImportFailed.value ||
    parseJob.value?.status === 'failed' ||
    paper.value?.parse_status === 'failed' ||
    paper.value?.display_status === 'failed'
)

const parseErrorText = computed(() => {
  const candidates = [
    urlImportJob.value,
    parseJob.value,
    paper.value?.latest_jobs?.parse,
    paper.value?.latest_jobs?.translate,
  ]
  const failed = candidates.find(
    (job) => job && (job.status === 'failed' || job.status === 'canceled')
  )
  if (failed) {
    if (failed.error?.message) return failed.error.message
    if (failed.error?.code) {
      return errorMessage(failed.error.code, failed.error.message || '')
    }
    if (failed.status === 'canceled') return '任务已取消，可重新提交。'
  }
  if (paper.value?.parse_status === 'failed') return errorMessage('PARSE_FAILED')
  return ''
})

const parseStatusText = computed(() => {
  if (urlImportFailed.value) {
    return urlImportJob.value?.status === 'canceled' ? '已取消' : '导入失败'
  }
  if (parseJob.value) return jobStageText(parseJob.value)
  return displayStatusLabel(displayStatusOf(paper.value))
})

async function retryParsing() {
  if (parseRetrying.value) return
  parseRetrying.value = true
  try {
    const detail = await getPaper(paperId.value)
    paper.value = detail
    readerStore.paper = detail
    const jobs = detail.latest_jobs || {}
    let failedJob = null
    // 重试优先级：URL 导入（失败时后面不会有解析任务）→ 解析 → 翻译
    for (const key of ['url_import', 'parse', 'translate']) {
      const job = jobs[key]
      if (job && (job.status === 'failed' || job.status === 'canceled')) {
        failedJob = job
        break
      }
    }
    if (!failedJob?.id) {
      showToast('暂无可重试的任务。', 'error')
      return
    }
    const jobRef = await retryJob(failedJob.id)
    if (jobRef?.job_id) {
      watchParseJob(jobRef.job_id, jobRef.job_type || failedJob.job_type || 'parse')
    }
    startParsePolling()
    showToast('已重新提交处理', 'success')
  } catch (error) {
    showToast(errorTextOf(error), 'error')
  } finally {
    parseRetrying.value = false
  }
}

async function cancelParsing() {
  const job = parseJob.value
  if (!job?.id || !isActiveJob(job.status) || parseCancelling.value) return
  parseCancelling.value = true
  try {
    const updated = await cancelJob(job.id)
    parseJob.value = updated
    showToast(
      updated?.status === 'running' ? '已请求取消，正在停止…' : '任务已取消'
    )
  } catch (error) {
    showToast(errorTextOf(error), 'error')
  } finally {
    parseCancelling.value = false
  }
}

/* ---------- 翻译联动 ---------- */
function initializeTranslateTracking() {
  syncTranslateWatcher()
}

function syncTranslateWatcher() {
  const detail = paper.value
  if (!detail) return
  const status = detail.translation_status
  const jobRef = detail.latest_jobs?.translate
  readerStore.translating = ['queued', 'running'].includes(status)

  if (['queued', 'running'].includes(status)) {
    translating.value = true
    if (jobRef?.id) {
      const value = Number(jobRef.progress)
      if (Number.isFinite(value)) {
        translationPercent.value = value
        readerStore.translationPercent = value
      }
    }
    if (jobRef?.id && ['queued', 'running'].includes(jobRef.status)) {
      if (!translateWatcher || translateJob.value?.id !== jobRef.id) {
        startTranslateWatcher(jobRef.id)
      }
    } else {
      startTranslateStatusPolling()
    }
  } else {
    translating.value = false
    stopTranslateWatcher()
    stopTranslateStatusPolling()
  }
}

function startTranslateWatcher(jobId) {
  stopTranslateWatcher()
  stopTranslateStatusPolling()
  translating.value = true
  translateJob.value = {
    id: jobId,
    status: 'queued',
    progress: 0,
    job_type: 'translate',
  }
  lastTranslateProgress = -1
  translateWatcher = useJobWatcher({
    jobId,
    onUpdate(job) {
      translateJob.value = job
      readerStore.translateJob = job
      const value = Number(job.progress)
      translationPercent.value = Number.isFinite(value) ? value : 0
      readerStore.translationPercent = translationPercent.value
      if (Number.isFinite(value) && value !== lastTranslateProgress) {
        lastTranslateProgress = value
        refreshTranslations()
      }
    },
    onDone(job) {
      translateJob.value = job
      readerStore.translateJob = job
      translating.value = false
      const value = Number(job.progress)
      translationPercent.value = Number.isFinite(value) ? value : 100
      refreshTranslations().finally(() => refreshPaperSilently())
      if (job.status === 'failed') {
        showToast('翻译任务失败，原文仍可正常阅读。', 'error')
      }
    },
    onError() {
      translating.value = false
      showToast('翻译进度查询失败，可刷新页面查看最新译文。', 'error')
    },
  })
}

function stopTranslateWatcher() {
  if (translateWatcher) {
    translateWatcher.stop()
    translateWatcher = null
  }
}

function startTranslateStatusPolling() {
  if (translateStatusTimer) return
  translateStatusTimer = setInterval(async () => {
    try {
      const detail = await getPaper(paperId.value)
      paper.value = detail
      readerStore.paper = detail
      const jobRef = detail.latest_jobs?.translate
      if (jobRef?.id && ['queued', 'running'].includes(jobRef.status)) {
        stopTranslateStatusPolling()
        startTranslateWatcher(jobRef.id)
      } else if (!['queued', 'running'].includes(detail.translation_status)) {
        stopTranslateStatusPolling()
        translating.value = false
        refreshTranslations()
      }
    } catch {
      // 下一轮继续
    }
  }, 3000)
}

function stopTranslateStatusPolling() {
  if (translateStatusTimer) {
    clearInterval(translateStatusTimer)
    translateStatusTimer = null
  }
}

async function refreshTranslations() {
  // 若已有刷新在途，标记“需要再刷一次”：终态时最后一批译文可能
  // 在途请求发出之后才写完，不能直接丢弃这次刷新。
  if (translationRefreshing) {
    translationRefreshQueued = true
    return
  }
  translationRefreshing = true
  try {
    const entries = await getAllTranslations(paperId.value)
    applyTranslations(entries)
  } catch {
    // 静默：保留现有译文/状态，下一轮再试
  } finally {
    translationRefreshing = false
    if (translationRefreshQueued) {
      translationRefreshQueued = false
      refreshTranslations()
    }
  }
}

async function refreshPaperSilently() {
  try {
    const detail = await getPaper(paperId.value)
    paper.value = detail
    readerStore.paper = detail
    syncTranslateWatcher()
  } catch {
    // 静默失败
  }
}

function openRetranslate() {
  if (retranslateStarting.value) return
  if (translating.value) {
    showToast('翻译正在进行中，请稍候再试。', 'warning')
    return
  }
  retranslateDialogOpen.value = true
}

async function confirmRetranslate() {
  if (retranslateStarting.value || reparseBusy.value) return
  retranslateStarting.value = true
  try {
    const jobRef = await startTranslate(paperId.value, { force: false })
    retranslateDialogOpen.value = false
    bannerDismissed.value = false
    if (jobRef?.job_id) {
      startTranslateWatcher(jobRef.job_id)
      showToast('已提交翻译任务，将补齐失败与未译段落。', 'success')
    } else {
      refreshPaperSilently()
      showToast('已有翻译任务在进行，请稍候。', 'info')
    }
  } catch (error) {
    showToast(errorTextOf(error), 'error')
  } finally {
    retranslateStarting.value = false
  }
}

async function retryBlock(block) {
  if (reparseBusy.value) return
  if (!block?.id || retryingBlockIds.has(block.id)) return
  retryingBlockIds.add(block.id)
  try {
    const jobRef = await retranslateBlock(block.id)
    block.translation_status = 'translating'
    if (jobRef?.job_id) {
      const watcher = useJobWatcher({
        jobId: jobRef.job_id,
        async onDone(job) {
          blockWatchers.delete(watcher)
          await refreshTranslations()
          if (job.status === 'failed') {
            showToast('本段翻译仍然失败，可稍后重试。', 'error')
          }
        },
        onError() {
          blockWatchers.delete(watcher)
        },
      })
      blockWatchers.add(watcher)
    } else {
      await refreshTranslations()
    }
  } catch (error) {
    showToast(errorTextOf(error), 'error')
    refreshTranslations()
  } finally {
    retryingBlockIds.delete(block.id)
  }
}

function locateFirstFailed() {
  const block = failedBlocks.value[0]
  if (block) anchor.scrollToBlock(block.id, { highlight: true })
}

/* ---------- 阅读模式 / 排布 / 字号 ---------- */
function switchMode(next) {
  if (next === mode.value) return
  const blockId = anchor.captureAnchor()
  mode.value = next
  saveSettings({ mode: next }, { silent: true })
  nextTick(() => {
    if (blockId) anchor.scrollToBlock(blockId, { highlight: false })
  })
}

function changeLayout(next) {
  if (next === layoutPref.value) return
  const blockId = anchor.captureAnchor()
  layoutPref.value = next
  saveSettings({ layout: next }, { silent: true })
  nextTick(() => {
    if (blockId) anchor.scrollToBlock(blockId, { highlight: false })
  })
}

function adjustFontSize(delta) {
  const next = Math.min(22, Math.max(15, fontSize.value + delta))
  if (next === fontSize.value) return
  const blockId = anchor.captureAnchor()
  fontSize.value = next
  saveSettings({ fontSize: next }, { silent: true })
  nextTick(() => {
    if (blockId) anchor.scrollToBlock(blockId, { highlight: false })
  })
}

/* ---------- 目录 ---------- */
function selectSection(section) {
  if (!section) return
  let targetId = section.first_block_id
  if (!targetId) {
    const block = blocks.value.find((item) => item.section_id === section.id)
    targetId = block?.id
  }
  if (!targetId) {
    showToast('该章节暂无可定位的内容。', 'warning')
    return
  }
  outlineOpen.value = false
  anchor.scrollToBlock(targetId, { highlight: false, smooth: true })
}

/* ---------- 原 PDF ---------- */
function openPdf(payload = {}) {
  const target = payload.url || fileUrl.value
  if (!target) {
    showToast('原始文件暂不可用，无法打开。', 'error')
    return
  }
  const page = payload.page
  window.open(page ? `${target}#page=${page}` : target, '_blank', 'noopener')
}

function goBack() {
  back('#/papers')
}

/* ---------- 术语浮卡 ---------- */
const termData = computed(() =>
  termPopover.value ? glossaryLookup(termPopover.value.original) : null
)

function handleTermClick(payload) {
  if (!payload?.original) return
  wordPopover.value = null
  termTrigger = payload.target || null
  termPopover.value = { original: payload.original, rect: payload.rect }
}

function closeTermPopover() {
  const active = document.activeElement
  const shouldRestoreFocus =
    active === document.body || !active || active?.closest?.('.term-popover')
  termPopover.value = null
  if (shouldRestoreFocus && termTrigger?.focus) termTrigger.focus()
  termTrigger = null
}

/* ---------- 划词单词浮卡（CR-004） ---------- */

/**
 * 从块原文中截取包含所选单词的一句话（≤500 字符）。
 * 先按句末标点找边界，找不到时退化为 500 字符窗口；
 * 超长时以命中位置为中心截取，保证单词仍在上下文里。
 */
function extractContextSentence(block, word) {
  const raw = block?.original_text || block?.raw_text || ''
  if (!raw) return ''
  // 原文保留换行；上下文按普通句子处理，先压平空白
  const text = raw.replace(/\s+/g, ' ').trim()
  if (!text) return ''

  const lowerText = text.toLowerCase()
  const needle = String(word || '').toLowerCase()
  const hit = needle ? lowerText.indexOf(needle) : -1

  if (hit < 0) return text.slice(0, 500)

  let start = hit
  while (start > 0 && !/[.!?]/.test(text[start - 1])) start -= 1
  while (start < text.length && text[start] === ' ') start += 1

  let end = hit + needle.length
  while (end < text.length && !/[.!?]/.test(text[end])) end += 1
  if (end < text.length) end += 1

  const sentence = text.slice(start, end).trim()
  if (sentence.length <= 500) return sentence

  // 超长句子：以命中位置为中心截 500 字符
  const offset = hit - start
  const from = Math.max(0, Math.min(offset - 250, sentence.length - 500))
  return sentence.slice(from, from + 500)
}

const wordLookup = computed(() =>
  wordPopover.value ? lookupWordState(paperId.value, wordPopover.value.word) : null
)

const wordItem = computed(() => wordLookup.value?.item || null)

const wordEntry = computed(() => wordLookup.value?.entry || null)

const wordLoading = computed(() => {
  if (!wordPopover.value) return false
  const state = wordLookup.value
  if (!state) return true
  return state.loading
})

const wordError = computed(() => wordLookup.value?.error || null)

function handleWordSelected(payload) {
  if (!payload?.word) return
  termPopover.value = null
  const block = blocks.value.find((item) => item.id === payload.blockId) || null
  wordPopover.value = {
    word: payload.word,
    blockId: payload.blockId,
    rect: payload.rect,
    contextSentence: extractContextSentence(block, payload.word),
  }
  lookupPaperWord(paperId.value, payload.word).catch(() => {})
}

function closeWordPopover() {
  wordPopover.value = null
}

function retryWordLookup() {
  if (!wordPopover.value) return
  lookupPaperWord(paperId.value, wordPopover.value.word, { force: true }).catch(() => {})
}

/** 收藏 / 取消收藏任意单词（CR-004，CR-006 起不再依赖提取词列表） */
async function toggleWordCollect() {
  const selection = wordPopover.value
  if (!selection || wordCollecting.value) return
  wordCollecting.value = true
  try {
    const state = lookupWordState(paperId.value, selection.word)
    const entry = state?.entry || null
    if (entry?.id) {
      await uncollectPaperWord({
        paperId: paperId.value,
        word: selection.word,
        entryId: entry.id,
      })
      showToast('已从词库移除', 'success')
      return
    }

    const newEntry = await collectPaperWord({
      paperId: paperId.value,
      word: selection.word,
      blockId: selection.blockId,
      contextSentence: selection.contextSentence,
    })
    if (newEntry?.definition_status === 'pending') {
      showToast('已加入词库，释义待补充，可稍后重试。', 'success')
    } else {
      showToast('已加入词库', 'success')
    }
  } catch (error) {
    showToast(errorTextOf(error), 'error')
  } finally {
    wordCollecting.value = false
  }
}

/** 重新生成释义（CR-004），入口在浮卡“释义待补充”状态 */
async function defineWord(entry) {
  if (!entry?.id || wordDefining.value) return
  wordDefining.value = true
  try {
    const updated = await defineVocabularyEntry(entry.id)
    if (updated?.meaning_zh) {
      showToast('释义已生成', 'success')
    } else {
      showToast('释义仍未生成，可稍后重试。', 'warning')
    }
  } catch (error) {
    showToast(errorTextOf(error), 'error')
  } finally {
    wordDefining.value = false
  }
}

/* ---------- 跳到正文 ---------- */
function focusReaderMain() {
  const main = document.getElementById('reader-main')
  if (main) main.focus()
}

/* ---------- 清理 ---------- */
function stopAllRuntime() {
  stopParseWatcher()
  stopParsePolling()
  stopTranslateWatcher()
  stopTranslateStatusPolling()
  for (const watcher of blockWatchers) watcher.stop()
  blockWatchers.clear()
}

onBeforeUnmount(() => {
  stopAllRuntime()
  if (resizeObserver) {
    resizeObserver.disconnect()
    resizeObserver = null
  }
  const el = containerRef.value
  if (el) el.removeEventListener('scroll', handleMainScroll)
  anchor.saveNow({ keepalive: true })
})

watch(
  () => route.params.id,
  () => {
    // 正常由 App.vue 以 :key 重新挂载；这里只做兜底
    bootstrap()
  }
)
</script>

<template>
  <!-- 论文不存在 -->
  <div v-if="notFound" class="reader-state-shell">
    <div class="reader-state-card card">
      <p class="reader-state-eyebrow">阅读页</p>
      <h1 class="reader-state-title">论文不存在或已被删除</h1>
      <p class="reader-state-desc">
        该论文可能已被删除，或链接有误。请返回我的论文查看其他论文。
      </p>
      <div class="reader-state-actions">
        <a class="btn btn-primary" href="#/papers">返回我的论文</a>
        <a class="btn btn-secondary" href="#/">返回首页</a>
      </div>
    </div>
  </div>

  <!-- 页面级错误 -->
  <div v-else-if="pageError" class="reader-state-shell">
    <div class="reader-state-card card">
      <ErrorState
        title="论文加载失败"
        :message="pageError"
        @retry="bootstrap"
      />
      <button type="button" class="btn btn-ghost" @click="goBack">返回我的论文</button>
    </div>
  </div>

  <!-- 解析中 / 导入中 -->
  <div v-else-if="!initialLoading && paper && !paper.readable" class="reader-state-shell">
    <div class="reader-state-card card">
      <button type="button" class="reader-state-back" @click="goBack">← 返回我的论文</button>
      <p class="reader-state-eyebrow">{{ urlImportFailed ? '论文导入失败' : '论文处理中' }}</p>
      <h1 class="reader-state-title">{{ paper.title || '未命名论文' }}</h1>
      <div class="reader-state-status">
        <StatusChip
          :status="displayStatusOf(paper)"
          :label="urlImportFailed ? '导入失败' : displayStatusLabel(displayStatusOf(paper))"
        />
      </div>
      <ProgressBar
        class="reader-state-progress"
        :value="parseProgress"
        :label="`论文处理进度：${parseStatusText}`"
        show-value
      />
      <p class="reader-state-desc">
        <template v-if="urlImportFailed">
          未能从该地址获取论文文件。请检查地址是否公开可下载，或改用上传本地文件。
        </template>
        <template v-else>
          当前阶段：{{ parseStatusText }}。解析完成后会自动加载正文，无需刷新页面。
        </template>
      </p>
      <p v-if="parseErrorText" class="reader-state-error" role="alert">{{ parseErrorText }}</p>
      <ErrorState
        v-if="parsePollError"
        compact
        title="任务状态查询失败"
        :message="parsePollError"
        @retry="refreshWhileUnparsed"
      />
      <div class="reader-state-actions">
        <button
          v-if="parseJob && isActiveJob(parseJob.status)"
          type="button"
          class="btn btn-secondary"
          :disabled="parseCancelling"
          @click="cancelParsing"
        >
          {{ parseCancelling ? '正在停止…' : '取消任务' }}
        </button>
        <button
          v-if="parseFailed"
          type="button"
          class="btn btn-primary"
          :disabled="parseRetrying"
          @click="retryParsing"
        >
          {{ parseRetrying ? '重新提交中…' : (urlImportFailed ? '重新导入' : '重试处理') }}
        </button>
        <OriginalPdfPane
          v-if="paper.file_url || paper.storage_ready"
          :file-url="fileUrl"
          :page-number="null"
          label="查看原始文件"
          size="default"
        />
      </div>
      <p v-if="!parseFailed" class="reader-state-hint">你可以先离开本页，任务会在后台继续。</p>
    </div>
  </div>

  <!-- 正常阅读布局 -->
  <ReaderLayout
    v-else
    ref="layoutRef"
    :outline-open="outlineOpen"
    @update:outline-open="outlineOpen = $event"
  >
    <template #toolbar>
      <ReaderToolbar
        :reparsing="reparseBusy"
        @reparse="reparseDialogOpen = true"
        :paper="paper"
        :mode="mode"
        :layout="layoutPref"
        :font-size="fontSize"
        :percent="percent"
        :translation-percent="translationPercent"
        :failed-count="failedCount"
        :file-url="fileUrl"
        :pdf-page="currentPage"
        :translating="translating"
        :can-side="canSide"
        @back="goBack"
        @mode-change="switchMode"
        @layout-change="changeLayout"
        @font-decrease="adjustFontSize(-1)"
        @font-increase="adjustFontSize(1)"
        @retranslate="openRetranslate"
        @toggle-outline="outlineOpen = !outlineOpen"
      />
    </template>

    <template #outline>
      <OutlineSidebar
        :sections="outline"
        :current-section-id="currentSectionId"
        :loading="initialLoading || contentLoading"
        :error="outlineError"
        @select="selectSection"
        @retry="reloadOutline"
      />
    </template>

    <div class="reader-content" :style="{ '--reader-size': `${fontSize}px` }">
      <div v-if="showNarrowHint" class="reader-banner reader-banner--info" role="status">
        <span>当前窗口较窄，已临时切换为上下排布；窗口恢复后可继续使用左右排布。</span>
        <button type="button" class="icon-btn" aria-label="关闭提示" @click="narrowHintDismissed = true">
          ✕
        </button>
      </div>

      <div
        v-if="failedCount > 0 && !bannerDismissed"
        class="reader-banner reader-banner--warning"
        role="status"
        aria-live="polite"
      >
        <span>{{ failedCount }} 段翻译失败，其余内容可正常阅读。</span>
        <span class="reader-banner-actions">
          <button type="button" class="btn btn-sm btn-secondary" @click="locateFirstFailed">
            定位第一处
          </button>
          <button type="button" class="btn btn-sm btn-primary" @click="openRetranslate">
            重试失败段落
          </button>
          <button type="button" class="icon-btn" aria-label="收起失败提示" @click="bannerDismissed = true">
            ✕
          </button>
        </span>
      </div>
      <div
        v-else-if="translationAllFailed && !bannerDismissed"
        class="reader-banner reader-banner--danger"
        role="alert"
      >
        <span>翻译服务暂时不可用，原文可正常阅读。</span>
        <span class="reader-banner-actions">
          <button type="button" class="btn btn-sm btn-primary" @click="openRetranslate">
            重试翻译
          </button>
        </span>
      </div>

      <div v-if="initialLoading || contentLoading" class="reader-skeleton" aria-hidden="true">
        <div v-for="i in 4" :key="i" class="reader-skeleton-group">
          <div class="skeleton skeleton-line" />
          <div class="skeleton skeleton-line" />
          <div class="skeleton skeleton-line w-60" />
          <div class="skeleton skeleton-line w-40 reader-skeleton-translation" />
        </div>
      </div>

      <ErrorState
        v-else-if="contentError"
        title="正文加载失败"
        :message="contentError"
        @retry="retryLoadContent"
      />

      <div v-else-if="!blocks.length" class="reader-empty card">
        <EmptyState
          title="未解析出可读内容"
          description="解析成功但没有可显示的正文块。你可以查看原始 PDF，或稍后重试。"
          icon="▤"
        >
          <template #actions>
            <button type="button" class="btn btn-secondary" @click="retryLoadContent">重新加载</button>
            <OriginalPdfPane :file-url="fileUrl" :page-number="null" label="查看原 PDF" size="default" />
          </template>
        </EmptyState>
      </div>

      <article v-else class="reader-article" aria-label="论文正文">
        <section
          v-for="block in blocks"
          :id="`block-${block.id}`"
          :key="block.id"
          class="reader-block"
          :data-block-id="block.id"
          :data-page="block.page_number ?? ''"
        >
          <BlockRenderer
            :block="block"
            :mode="mode"
            :layout="effectiveLayout"
            :paper-file-url="fileUrl"
            :hide-reference-tag="referenceContinuationIds.has(block.id)"
            :caption-block-rendered="isFigureCaptionRendered(block)"
            @term-click="handleTermClick"
            @retry-block="retryBlock"
            @open-pdf="openPdf"
          />
        </section>

        <div class="reader-end">
          <p>已到达文末</p>
        </div>
      </article>

      <button
        v-if="showBackTop"
        type="button"
        class="reader-backtop"
        aria-label="回到顶部"
        @click="backToTop"
      >
        ↑
      </button>
    </div>

  </ReaderLayout>

  <!-- 跳过链接固定在视口层，避免在滚动容器内部被卷走 -->
  <div v-if="paper && paper.readable" class="reader-skip-links">
    <button type="button" class="skip-link" @click="focusReaderMain">跳到正文</button>
  </div>

  <TermPopover
    v-if="termPopover"
    :original="termPopover.original"
    :anchor-rect="termPopover.rect"
    :data="termData"
    :loading="glossaryLoading"
    @close="closeTermPopover"
  />

  <WordPopover
    v-if="wordPopover"
    :word="wordPopover.word"
    :anchor-rect="wordPopover.rect"
    :item="wordItem"
    :entry="wordEntry"
    :loading="wordLoading"
    :error="wordError"
    :collecting="wordCollecting"
    :defining="wordDefining"
    @close="closeWordPopover"
    @retry="retryWordLookup"
    @toggle-collect="toggleWordCollect"
    @define="defineWord"
  />

  <ConfirmDialog
    v-model:open="reparseDialogOpen"
    title="重新解析"
    confirm-text="开始解析"
    :busy="submittingReparse"
    danger
    @confirm="rebuildPaper"
  >
    <p>重新解析将替换本篇论文的段落、插图和已有译文，并重新翻译可译内容。</p>
  </ConfirmDialog>

  <ConfirmDialog
    v-model:open="retranslateDialogOpen"
    title="重新翻译"
    confirm-text="开始翻译"
    :busy="retranslateStarting"
    @confirm="confirmRetranslate"
  >
    <p>
      将补齐本篇中未翻译或翻译失败的段落，已有译文会被保留。翻译在后台进行，期间会消耗模型调用额度。
    </p>
    <p>正在进行翻译时请勿重复提交。</p>
  </ConfirmDialog>
</template>

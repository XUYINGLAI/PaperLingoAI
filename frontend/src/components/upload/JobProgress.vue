<script setup>
import { computed } from 'vue'
import ProgressBar from '../common/ProgressBar.vue'
import { errorMessage } from '../../utils/format.js'

/**
 * 处理进度卡（CR-005 / CR-006，契约 v1.3 §5.14）。
 *
 * 固定 4 个顶层步骤，不得增删：
 *   上传文件/获取论文 → 解析论文 → 翻译论文 → 完成
 *
 * 状态只由以下输入推导：
 *   paper.parse_status / translation_status / display_status /
 *   latest_jobs / 当前 job（status、stage、progress）。
 * vocabulary_status 不参与完成判定；旧 vocabulary 任务不展示。
 * 术语准备是翻译任务的 prepare 子状态，不是独立步骤。
 * 百分比唯一来源是当前阶段任务的 job.progress；不使用 paper.progress.overall，
 * 也不使用任何本地计数器。
 */
const props = defineProps({
  job: { type: Object, default: null },
  paper: { type: Object, default: null },
  canceling: { type: Boolean, default: false },
})

const emit = defineEmits(['reading', 'retry', 'cancel', 'delete'])

const IN_PROGRESS = ['queued', 'running']

/**
 * 取某个步骤对应的任务：
 * - 优先使用当前正在轮询的 job（同一 job_type 时最准确）；
 * - 否则取 paper.latest_jobs 中该阶段的最新任务（刷新后恢复状态用）。
 */
function jobForStep(key) {
  if (key === 'done') return null
  if (key === 'import') {
    if (props.job?.job_type === 'url_import') return props.job
    return props.paper?.latest_jobs?.url_import || null
  }
  if (props.job?.job_type === key) return props.job
  return props.paper?.latest_jobs?.[key] || null
}

/** 三阶段状态 → 步骤状态（不含取消修正） */
function basePhaseState(status) {
  if (status === 'failed') return 'error'
  if (status === 'partial') return 'warning'
  if (status === 'succeeded') return 'done'
  if (status === 'running') return 'active'
  if (status === 'queued') return 'queued'
  return 'pending'
}

/**
 * 阶段状态：以对应任务的最新状态优先，paper 阶段状态兜底。
 * 原因：任务已经 running 时，paper 的 parse_status/translation_status
 * 可能还停留在 queued（轮询间隔），若不优先取任务状态，
 * 会出现“顶部说翻译中、步骤却显示排队中”的自相矛盾。
 * - canceled 显示在对应阶段（取消后 paper 状态可能是 not_started/partial）；
 * - failed 且 paper 为 partial 时保留“部分完成”，其余显示失败。
 */
function phaseStepState(key, paperStatus) {
  const jobRef = jobForStep(key)
  if (jobRef) {
    if (jobRef.status === 'canceled') return 'canceled'
    if (jobRef.status === 'running') return 'active'
    if (jobRef.status === 'queued') return 'queued'
    if (jobRef.status === 'failed') {
      return paperStatus === 'partial' ? 'warning' : 'error'
    }
    if (jobRef.status === 'succeeded') {
      return paperStatus === 'partial' ? 'warning' : 'done'
    }
  }
  return basePhaseState(paperStatus)
}

const steps = computed(() => {
  const paper = props.paper
  if (!paper) return []

  // CR-006：display_status=vocabulary 是旧数据遗留值，按可阅读/翻译完成处理
  const rawDisplay = paper.display_status || ''
  const display = rawDisplay === 'vocabulary' ? 'ready' : rawDisplay
  const parse = paper.parse_status || 'not_started'
  const translation = paper.translation_status || 'not_started'

  // 1) 上传/获取：PDF/DOCX 同步上传，paper 已存在即完成；URL 由 url_import 任务驱动
  let importState = 'done'
  if (paper.source_type === 'url') {
    const importJob = jobForStep('import')
    if (importJob?.status === 'canceled') {
      importState = 'canceled'
    } else if (importJob?.status === 'failed') {
      importState = 'error'
    } else if (importJob && IN_PROGRESS.includes(importJob.status)) {
      importState = importJob.status === 'queued' ? 'queued' : 'active'
    } else if (display === 'importing') {
      importState = 'active'
    }
  }

  // 2) 解析 / 3) 翻译（任务状态优先，paper 状态兜底；vocabulary 不参与）
  const parseState = phaseStepState('parse', parse)
  const translateState = phaseStepState('translate', translation)

  // 4) 完成：翻译成功/部分成功即完成，不等待词汇提取（CR-006）。
  // 但存在失败/取消阶段时，“完成”必须等待：取消翻译后后端会把
  // display_status 回落为 ready，不能据此把完成误标为已完成。
  const hasBlockingFailure = [importState, parseState, translateState].some(
    (state) => state === 'error' || state === 'canceled'
  )
  let doneState = 'pending'
  if (!hasBlockingFailure) {
    if (display === 'ready') doneState = 'done'
    else if (display === 'partial') doneState = 'warning'
  }

  const list = [
    {
      key: 'import',
      label: paper.source_type === 'url' ? '获取论文' : '上传文件',
      state: importState,
    },
    { key: 'parse', label: '解析论文', state: parseState },
    { key: 'translate', label: '翻译论文', state: translateState },
    { key: 'done', label: '完成', state: doneState },
  ]

  // 规则：同一时刻最多一个进行中/排队中；若数据出现多个，
  // 取最早未结束阶段为当前阶段，后续一律置为等待。
  let seenInProgress = false
  for (const step of list) {
    if (step.state === 'active' || step.state === 'queued') {
      if (seenInProgress) step.state = 'pending'
      else seenInProgress = true
    }
  }
  return list
})

const activeStep = computed(
  () => steps.value.find((step) => step.state === 'active' || step.state === 'queued') || null
)
const errorStep = computed(() => steps.value.find((step) => step.state === 'error') || null)
const canceledStep = computed(() => steps.value.find((step) => step.state === 'canceled') || null)
const warningStep = computed(() => steps.value.find((step) => step.state === 'warning') || null)
const doneStep = computed(() => steps.value.find((step) => step.key === 'done') || null)

const isJobActive = computed(
  () => !!props.job && IN_PROGRESS.includes(props.job.status)
)
const isJobFailed = computed(() => props.job?.status === 'failed')
const isJobCanceled = computed(() => props.job?.status === 'canceled')

/**
 * 进度百分比（唯一来源）：
 * - 有进行中/失败/取消阶段时，取该阶段任务的 job.progress；
 * - failed/canceled 且 progress=100 视为旧数据/未知，不显示百分比；
 * - ready / partial 终态显示 100；其余未知时返回 null（不确定进度）。
 */
const progressValue = computed(() => {
  const step = activeStep.value || errorStep.value || canceledStep.value
  if (step) {
    const jobRef = jobForStep(step.key)
    const value = Number(jobRef?.progress)
    if (!Number.isFinite(value)) return null
    if (
      (step.state === 'error' || step.state === 'canceled') &&
      value >= 100
    ) {
      return null
    }
    return Math.max(0, Math.min(100, value))
  }
  if (doneStep.value?.state === 'done' || doneStep.value?.state === 'warning') return 100
  return null
})

/** 任务子状态文案（stage 是任务子状态，不是页面步骤） */
function stageTextFor(stepKey, jobRef) {
  if (!jobRef) {
    if (stepKey === 'import') return '获取论文中'
    if (stepKey === 'parse') return '解析中'
    if (stepKey === 'translate') return '翻译中'
    return ''
  }
  if (jobRef.status === 'queued') return '排队中'

  const stage = jobRef.stage
  if (stepKey === 'import') {
    if (stage === 'validate') return '校验地址中'
    if (stage === 'fetch') return '下载中'
    if (stage === 'store') return '保存中'
    return '获取论文中'
  }
  if (stepKey === 'parse') {
    if (stage === 'persist') return '保存解析结果中'
    return '解析中'
  }
  if (stepKey === 'translate') {
    if (stage === 'prepare') return '术语准备中'
    return '翻译中'
  }
  return ''
}

/** 顶部“当前阶段”使用的文案 */
function currentStageLabel(step) {
  return stageTextFor(step.key, jobForStep(step.key))
}

/** 步骤右侧状态文案；进行中的步骤附带同一来源的百分比 */
function stepStateText(step) {
  if (step.state === 'done') return '完成'
  if (step.state === 'warning') return '部分完成'
  if (step.state === 'canceled') return '已取消'
  if (step.state === 'error') {
    const jobRef = jobForStep(step.key)
    if (step.key === 'translate' && jobRef?.stage === 'prepare') return '术语准备失败'
    return '失败'
  }
  if (step.state === 'pending') return '等待'
  if (step.state === 'queued') return '排队中'

  // active：术语准备是翻译步骤的子状态
  if (step.key === 'translate' && jobForStep('translate')?.stage === 'prepare') {
    return '术语准备中'
  }
  const percent = progressValue.value
  return percent === null ? '进行中' : `进行中 · ${percent}%`
}

function errorCaption(step) {
  if (step.key === 'import') return '获取论文失败'
  if (step.key === 'parse') return '解析失败'
  if (step.key === 'translate') {
    return jobForStep('translate')?.stage === 'prepare' ? '术语准备失败' : '翻译失败'
  }
  return '处理失败'
}

/** 顶部“当前阶段”与进度条、步骤高亮共用同一个推导结果 */
const progressCaption = computed(() => {
  const active = activeStep.value
  if (active) {
    // 步骤处于排队中时，顶部也必须显示“排队中”（同一个推导结果）
    if (active.state === 'queued') return '排队中'
    const label = currentStageLabel(active)
    const percent = progressValue.value
    return percent === null ? label : `${label} · ${percent}%`
  }
  if (errorStep.value) return errorCaption(errorStep.value)
  if (canceledStep.value) return '已取消'
  if (doneStep.value?.state === 'warning') return '部分完成'
  if (doneStep.value?.state === 'done') return '全部完成'
  if (warningStep.value) return '部分完成'
  return '等待处理'
})

const failureStep = computed(() => errorStep.value || canceledStep.value)

const failureText = computed(() => {
  const step = failureStep.value
  if (!step) return ''
  if (step.state === 'canceled') return '任务已取消，可重试。'

  const jobRef = jobForStep(step.key)
  if (jobRef?.status === 'failed') {
    if (jobRef.error?.message) return jobRef.error.message
    if (jobRef.error?.code) {
      return errorMessage(jobRef.error.code, jobRef.error.message)
    }
  }
  if (step.key === 'parse') return errorMessage('PARSE_FAILED')
  if (step.key === 'translate') return '翻译服务暂时不可用，请稍后重试。'
  if (step.key === 'import') return errorMessage('URL_FETCH_FAILED')
  return '处理过程中出现问题，请重试。'
})

const showError = computed(() => Boolean(failureStep.value))

function openOriginalFile() {
  if (props.paper?.file_url) {
    window.open(props.paper.file_url, '_blank', 'noopener')
  }
}
</script>

<template>
  <section v-if="paper" class="job-panel card" aria-live="polite">
    <div class="job-head">
      <div>
        <h2 class="job-title">{{ paper.title || '未命名论文' }}</h2>
        <p class="job-sub">
          当前阶段：{{ progressCaption }}
          <span v-if="activeStep" class="job-hint">· 任务在后台继续，可离开本页</span>
        </p>
      </div>
      <span
        v-if="isJobActive && (canceling || job?.cancel_requested)"
        class="chip chip--warning"
      >正在停止…</span>
    </div>

    <ProgressBar
      class="job-progress"
      :value="progressValue"
      :label="`论文处理进度：${progressCaption}`"
      show-value
    />

    <ol class="job-steps">
      <li
        v-for="step in steps"
        :key="step.key"
        class="job-step"
        :class="`is-${step.state}`"
      >
        <span class="job-step-dot" aria-hidden="true" />
        <span class="job-step-label">{{ step.label }}</span>
        <span class="job-step-state">
          {{ stepStateText(step) }}
        </span>
      </li>
    </ol>

    <div v-if="showError" class="job-error" role="alert">
      <p class="job-error-text">{{ failureText }}</p>
      <p v-if="paper.parse_status === 'failed'" class="job-error-hint">
        原始文件已保留，可重试解析，或先查看原始文件。
      </p>
    </div>

    <div class="job-actions">
      <button
        v-if="paper.readable"
        type="button"
        class="btn btn-primary"
        @click="emit('reading')"
      >
        开始阅读
      </button>
      <button
        v-if="isJobActive"
        type="button"
        class="btn btn-secondary"
        :disabled="canceling"
        @click="emit('cancel')"
      >
        {{ canceling ? '正在停止…' : '取消任务' }}
      </button>
      <button
        v-if="showError"
        type="button"
        class="btn btn-primary"
        @click="emit('retry')"
      >
        重试
      </button>
      <button
        v-if="paper.file_url"
        type="button"
        class="btn btn-ghost"
        @click="openOriginalFile"
      >
        查看原始文件
      </button>
      <button
        v-if="showError || paper.parse_status === 'failed'"
        type="button"
        class="btn btn-ghost job-delete"
        @click="emit('delete')"
      >
        删除论文
      </button>
    </div>
  </section>
</template>

<style scoped>
.job-panel {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

.job-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-3);
}

.job-title {
  font-size: var(--font-size-md);
  font-weight: var(--font-weight-semibold);
  word-break: break-word;
}

.job-sub {
  margin-top: var(--space-1);
  color: var(--color-text-secondary);
  font-size: var(--font-size-xs);
}

.job-hint {
  color: var(--color-text-tertiary);
}

.job-progress {
  margin-top: var(--space-1);
}

.job-steps {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2) var(--space-5);
  padding: var(--space-2) 0;
  border-top: 1px solid var(--color-border-subtle);
  border-bottom: 1px solid var(--color-border-subtle);
}

.job-step {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1-5);
  font-size: var(--font-size-xs);
  color: var(--color-text-tertiary);
}

.job-step-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--color-border-default);
  flex: 0 0 auto;
}

.job-step.is-done {
  color: var(--color-text-secondary);
}

.job-step.is-done .job-step-dot {
  background: var(--color-success);
}

.job-step.is-active,
.job-step.is-queued {
  color: var(--color-primary);
  font-weight: var(--font-weight-semibold);
}

.job-step.is-active .job-step-dot,
.job-step.is-queued .job-step-dot {
  background: var(--color-primary);
  animation: pulse 1.2s ease-in-out infinite;
}

.job-step.is-error {
  color: var(--color-danger);
  font-weight: var(--font-weight-semibold);
}

.job-step.is-error .job-step-dot {
  background: var(--color-danger);
}

.job-step.is-canceled {
  color: var(--color-text-secondary);
}

.job-step.is-canceled .job-step-dot {
  background: var(--color-text-tertiary);
}

.job-step.is-warning {
  color: var(--color-warning);
}

.job-step.is-warning .job-step-dot {
  background: var(--color-warning);
}

.job-step-state {
  font-weight: var(--font-weight-regular);
  opacity: 0.85;
}

.job-error {
  padding: var(--space-3) var(--space-4);
  border-radius: var(--radius-md);
  background: var(--color-danger-subtle);
  border: 1px solid var(--color-danger);
  color: var(--color-danger);
  font-size: var(--font-size-xs);
}

.job-error-hint {
  margin-top: var(--space-1);
  color: var(--color-text-secondary);
}

.job-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.job-delete {
  margin-left: auto;
  color: var(--color-danger);
}

@media (max-width: 767px) {
  .job-sub {
    font-size: var(--font-size-xs);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .job-steps {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--space-2) var(--space-3);
  }

  .job-step {
    min-height: 44px;
    align-items: center;
  }

  .job-step-state {
    font-size: var(--font-size-2xs);
  }

  .job-progress :deep(.progressbar-track) {
    height: 6px;
  }
}

@keyframes pulse {
  0%, 100% {
    opacity: 1;
  }
  50% {
    opacity: 0.35;
  }
}
</style>

<script setup>
import { computed } from 'vue'
import StatusChip from '../common/StatusChip.vue'
import OriginalPdfPane from './OriginalPdfPane.vue'
import {
  displayStatusOf,
  displayStatusLabel,
  formatPercent,
} from '../../utils/format.js'

/**
 * 阅读页顶部工具栏：
 * 返回、标题、状态胶囊、原文/双语/译文、上下/左右、字号、进度、
 * 原 PDF、重新翻译；窄屏下目录切换按钮出现。
 */
const props = defineProps({
  reparsing: { type: Boolean, default: false },
  paper: { type: Object, default: null },
  mode: { type: String, default: 'bilingual' },
  layout: { type: String, default: 'stacked' },
  fontSize: { type: Number, default: 17 },
  percent: { type: Number, default: 0 },
  translationPercent: { type: Number, default: null },
  failedCount: { type: Number, default: 0 },
  fileUrl: { type: String, default: '' },
  pdfPage: { type: Number, default: null },
  translating: { type: Boolean, default: false },
  /** 当前正文栏是否够宽支持左右排布（<680px 时禁用并提示） */
  canSide: { type: Boolean, default: true },
})

const emit = defineEmits([
  'back',
  'mode-change',
  'layout-change',
  'font-decrease',
  'font-increase',
  'retranslate',
  'reparse',
  'toggle-outline',
  'toggle-study',
])

const MODES = [
  { value: 'original', label: '原文' },
  { value: 'bilingual', label: '双语' },
  { value: 'translation', label: '译文' },
]

const statusText = computed(() => {
  if (!props.paper) return '加载中'
  if (props.failedCount > 0) return `部分段落失败（${props.failedCount}）`
  const status = displayStatusOf(props.paper)
  if (status === 'translating') {
    const percent =
      props.translationPercent ?? props.paper.progress?.translation ?? 0
    return `翻译中 ${formatPercent(percent)}`
  }
  if (status === 'partial') return '部分失败'
  return displayStatusLabel(status)
})

const statusTone = computed(() => {
  if (props.failedCount > 0) return 'warning'
  const status = displayStatusOf(props.paper)
  if (status === 'translating') return 'info'
  return ''
})

const layoutDisabled = computed(
  () => props.mode !== 'bilingual' || !props.canSide
)

const layoutHint = computed(() => {
  if (props.mode !== 'bilingual') return '仅双语模式可设置排布'
  if (!props.canSide) return '当前窗口较窄，已临时使用上下排布'
  return '切换上下/左右排布'
})
</script>

<template>
  <header class="reader-toolbar">
    <div class="rt-left">
      <button
        type="button"
        class="icon-btn rt-back"
        aria-label="返回我的论文"
        title="返回我的论文"
        @click="emit('back')"
      >
        ←
      </button>
      <button
        type="button"
        class="icon-btn rt-compact-only"
        aria-label="打开目录"
        title="目录"
        @click="emit('toggle-outline')"
      >
        ☰
      </button>
      <div class="rt-title-wrap">
        <h1 class="rt-title" :title="paper?.title || '论文'">
          {{ paper?.title || '加载中…' }}
        </h1>
        <StatusChip
          v-if="paper"
          :status="displayStatusOf(paper)"
          :label="statusText"
          :tone="statusTone"
        />
      </div>
    </div>

    <div class="rt-center">
      <div class="segmented" role="radiogroup" aria-label="阅读模式">
        <button
          v-for="item in MODES"
          :key="item.value"
          type="button"
          role="radio"
          class="segmented-btn"
          :class="{ 'is-active': mode === item.value }"
          :aria-checked="mode === item.value ? 'true' : 'false'"
          @click="emit('mode-change', item.value)"
        >
          {{ item.label }}
        </button>
      </div>

      <button
        type="button"
        class="btn btn-secondary btn-sm rt-layout-btn"
        :disabled="layoutDisabled"
        :title="layoutHint"
        :aria-label="layout === 'stacked' ? '当前上下排布，点击切换为左右排布' : '当前左右排布，点击切换为上下排布'"
        @click="emit('layout-change', layout === 'stacked' ? 'side' : 'stacked')"
      >
        {{ layout === 'stacked' ? '上下' : '左右' }}
      </button>

      <div class="rt-font" role="group" aria-label="正文字号">
        <button
          type="button"
          class="icon-btn rt-font-btn"
          aria-label="减小字号"
          :disabled="fontSize <= 15"
          @click="emit('font-decrease')"
        >
          A-
        </button>
        <span class="rt-font-value tabular" title="正文字号" aria-live="polite">
          {{ fontSize }}
        </span>
        <button
          type="button"
          class="icon-btn rt-font-btn"
          aria-label="增大字号"
          :disabled="fontSize >= 22"
          @click="emit('font-increase')"
        >
          A+
        </button>
      </div>
    </div>

    <div class="rt-right">
      <div
        class="rt-progress tabular"
        role="progressbar"
        aria-label="阅读进度"
        :aria-valuemin="0"
        :aria-valuemax="100"
        :aria-valuenow="Math.round(percent)"
        :aria-valuetext="`阅读进度 ${Math.round(percent)}%`"
      >
        {{ Math.round(percent) }}%
      </div>

      <button
        v-if="paper?.readable"
        type="button"
        class="btn btn-secondary btn-sm"
        :disabled="translating || reparsing"
        @click="emit('reparse')"
      >
        {{ reparsing ? '解析中…' : '重新解析' }}
      </button>

      <OriginalPdfPane
        :file-url="fileUrl"
        :page-number="pdfPage"
        label="原 PDF"
      />

      <button
        type="button"
        class="btn btn-secondary btn-sm rt-retranslate"
        :disabled="translating || reparsing"
        :title="translating ? '翻译正在进行中' : '重新翻译失败/未译段落'"
        @click="emit('retranslate')"
      >
        {{ translating ? '翻译中…' : '重新翻译' }}
      </button>

    </div>

    <div
      class="rt-progress-line"
      aria-hidden="true"
      :style="{ width: `${Math.max(0, Math.min(100, percent))}%` }"
    />
  </header>
</template>

<style scoped>
.reader-toolbar {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  height: var(--layout-toolbar);
  padding: 0 var(--space-4);
  background: var(--color-bg-surface);
  border-bottom: 1px solid var(--color-border-subtle);
  flex: 0 0 auto;
  z-index: var(--z-sticky);
}

.rt-left {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  min-width: 0;
  flex: 1 1 280px;
}

.rt-title-wrap {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  min-width: 0;
}

.rt-title {
  max-width: 320px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-family: var(--font-family-serif-en);
  font-size: var(--font-size-md);
  font-weight: var(--font-weight-semibold);
  color: var(--color-text-primary);
}

.rt-center {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex: 0 0 auto;
}

.segmented {
  display: inline-flex;
  padding: 2px;
  border-radius: var(--radius-md);
  background: var(--color-bg-sunken);
  border: 1px solid var(--color-border-subtle);
}

.segmented-btn {
  height: 28px;
  padding: 0 var(--space-3);
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--color-text-secondary);
  font-size: var(--font-size-xs);
  font-weight: var(--font-weight-medium);
  cursor: pointer;
}

.segmented-btn.is-active {
  background: var(--color-primary-subtle);
  color: var(--color-primary);
  font-weight: var(--font-weight-semibold);
  box-shadow: var(--shadow-sm);
}

.rt-font {
  display: inline-flex;
  align-items: center;
  gap: 2px;
}

.rt-font-btn {
  width: 30px;
  font-size: var(--font-size-xs);
}

.rt-font-value {
  min-width: 20px;
  text-align: center;
  font-size: var(--font-size-xs);
  color: var(--color-text-secondary);
}

.rt-right {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex: 1 1 280px;
  justify-content: flex-end;
}

.rt-progress {
  font-size: var(--font-size-sm);
  font-weight: var(--font-weight-semibold);
  color: var(--color-primary);
  min-width: 40px;
  text-align: right;
}

.rt-progress-line {
  position: absolute;
  left: 0;
  bottom: -1px;
  height: 3px;
  background: var(--color-primary);
  transition: width var(--duration-base) var(--easing-standard);
}

.rt-compact-only {
  display: none;
}

@media (max-width: 1279px) {
  .rt-title {
    max-width: 200px;
  }

  .rt-retranslate {
    display: none;
  }
}

@media (max-width: 1023px) {
  .rt-compact-only {
    display: inline-flex;
  }

  .reader-toolbar {
    flex-wrap: wrap;
    height: auto;
    min-height: var(--layout-toolbar);
    padding: var(--space-2) var(--space-3);
    row-gap: var(--space-2);
  }

  .rt-left {
    flex: 1 1 100%;
  }

  .rt-title {
    max-width: none;
    flex: 1;
  }

  .rt-center {
    order: 3;
    width: 100%;
    justify-content: flex-start;
    overflow-x: auto;
    padding-bottom: 2px;
  }

  .rt-right {
    flex: 0 0 auto;
  }

  .rt-progress-line {
    display: none;
  }
}

@media (max-width: 767px) {
  .rt-progress {
    font-size: var(--font-size-xs);
  }

  .rt-center {
    gap: var(--space-1-5);
  }

  .segmented-btn {
    padding: 0 var(--space-2);
  }
}
</style>

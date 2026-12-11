<script setup>
import { computed } from 'vue'
import { splitTextRuns } from '../../utils/richtext.js'

/**
 * 双语块：原文 + 译文配对。
 * - mode：bilingual / original / translation（仅渲染层隐藏，块集合不变）；
 * - layout：stacked（上下）/ side（左右，仅双语模式、部分块类型）；
 * - translation_status：
 *   succeeded 显示译文；pending/translating/stale 原文 + 20px 骨架条；
 *   failed 原文 + 行内失败条 + “重试本段”；skipped 不显示译文位。
 * - 译文模式译文缺失时回退原文 + 状态提示，绝不空白。
 * - 术语用 run 数组 + 模板插值渲染（禁止 HTML 注入指令）。
 */
const props = defineProps({
  block: { type: Object, required: true },
  mode: { type: String, default: 'bilingual' },
  layout: { type: String, default: 'stacked' },
  /** paragraph / heading / list / footnote / caption */
  variant: { type: String, default: 'paragraph' },
  /** 引用、未知类型：只显示原文，不进入翻译状态 */
  notranslate: { type: Boolean, default: false },
  /** notranslate 时的说明标签 */
  notranslateLabel: { type: String, default: '' },
})

const emit = defineEmits(['term-click', 'retry-block'])

const terms = computed(() =>
  Array.isArray(props.block.protected_terms) ? props.block.protected_terms : []
)

const originalRuns = computed(() =>
  splitTextRuns(props.block.original_text || '', terms.value, { useSpans: true })
)

// 译文中的术语按相同原词字面匹配：去掉仅对原文有效的 spans
const translationTerms = computed(() =>
  terms.value.map((term) => ({ ...term, spans: undefined }))
)

const translatedRuns = computed(() =>
  splitTextRuns(props.block.translated_text || '', translationTerms.value, {
    useSpans: false,
  })
)

const status = computed(() => props.block.translation_status || 'pending')
const isSkipped = computed(() => props.notranslate || status.value === 'skipped')

const translationState = computed(() => {
  if (isSkipped.value) return 'skipped'
  if (status.value === 'failed') return 'failed'
  if (props.block.translated_text) return 'ready'
  if (status.value === 'pending' || status.value === 'translating' || status.value === 'stale') {
    return 'pending'
  }
  return 'pending'
})

const showOriginal = computed(() => {
  if (props.mode === 'original') return true
  if (props.mode === 'bilingual') return true
  // 译文模式：译文可用时隐藏原文；不可用时回退原文
  return translationState.value !== 'ready' || isSkipped.value
})

const showTranslation = computed(
  () => props.mode !== 'original' && !isSkipped.value && translationState.value === 'ready'
)

const showPending = computed(
  () => props.mode !== 'original' && !isSkipped.value && translationState.value === 'pending'
)

const showFailed = computed(
  () => props.mode !== 'original' && !isSkipped.value && translationState.value === 'failed'
)

const showFallbackNote = computed(
  () =>
    props.mode === 'translation' &&
    !isSkipped.value &&
    translationState.value !== 'ready'
)

const useSideLayout = computed(
  () =>
    props.layout === 'side' &&
    props.mode === 'bilingual' &&
    ['paragraph', 'heading', 'list', 'footnote'].includes(props.variant)
)

const rootClass = computed(() => [
  'bilingual',
  `bilingual--${props.variant}`,
  useSideLayout.value ? 'bilingual--side' : 'bilingual--stacked',
])

const tagName = computed(() => {
  if (props.variant === 'heading') return 'h2'
  if (props.variant === 'footnote') return 'p'
  return 'p'
})

function emitTermClick(event, term) {
  const rect = event.currentTarget.getBoundingClientRect()
  emit('term-click', {
    original: term.original,
    term,
    rect,
    block: props.block,
    // 触发元素用于关闭浮卡后归还焦点
    target: event.currentTarget,
  })
}
</script>

<template>
  <div :class="rootClass" :data-status="translationState">
    <div class="bilingual-original-wrap">
      <component
        :is="tagName"
        v-if="showOriginal"
        class="bilingual-original"
        lang="en"
      >
        <template v-for="(run, index) in originalRuns" :key="`o-${index}`">
          <template v-if="run.type === 'text'">{{ run.text }}</template>
          <button
            v-else
            type="button"
            class="term"
            :aria-label="`查看术语 ${run.term.original} 的解释`"
            @click="emitTermClick($event, run.term)"
            @keydown.enter.prevent="emitTermClick($event, run.term)"
            @keydown.space.prevent="emitTermClick($event, run.term)"
          >{{ run.text }}</button>
        </template>
        <span v-if="notranslate && notranslateLabel" class="block-note">
          {{ notranslateLabel }}
        </span>
      </component>
    </div>

    <div v-if="showTranslation || showPending || showFailed" class="bilingual-translation-area">
      <p v-if="showTranslation" class="bilingual-translation" lang="zh-CN">
        <template v-for="(run, index) in translatedRuns" :key="`t-${index}`">
          <template v-if="run.type === 'text'">{{ run.text }}</template>
          <button
            v-else
            type="button"
            class="term"
            :aria-label="`查看术语 ${run.term.original} 的解释`"
            @click="emitTermClick($event, run.term)"
            @keydown.enter.prevent="emitTermClick($event, run.term)"
            @keydown.space.prevent="emitTermClick($event, run.term)"
          >{{ run.text }}</button>
        </template>
      </p>

      <div
        v-else-if="showPending"
        class="translation-pending"
        role="status"
        aria-label="译文生成中"
      >
        <span class="translation-skeleton" aria-hidden="true" />
        <span class="translation-pending-text">译文生成中…</span>
      </div>

      <div v-else-if="showFailed" class="translation-failed" role="alert">
        <span class="translation-failed-text">本段翻译失败</span>
        <button
          type="button"
          class="btn btn-sm btn-secondary"
          @click="emit('retry-block', block)"
        >
          重试本段
        </button>
      </div>
    </div>

    <p v-if="showFallbackNote" class="translation-fallback-note">
      译文暂不可用，已显示原文
      <template v-if="translationState === 'pending'">（翻译进行中）</template>
      <template v-else-if="translationState === 'failed'">（翻译失败，可重试）</template>
    </p>
  </div>
</template>

<style scoped>
.bilingual {
  display: flex;
  gap: var(--reader-pair-gap);
  margin-bottom: var(--reader-paragraph-gap);
}

.bilingual--stacked {
  flex-direction: column;
}

.bilingual--side {
  flex-direction: row;
  align-items: flex-start;
  gap: var(--space-6);
}

.bilingual--side .bilingual-original-wrap,
.bilingual--side .bilingual-translation-area {
  flex: 1 1 0;
  min-width: var(--layout-reading-column-min);
}

.bilingual--side .bilingual-original-wrap {
  padding-right: var(--space-6);
  border-right: 1px solid var(--color-border-subtle);
}

.bilingual--side .bilingual-original-wrap:only-child {
  border-right: none;
}

/* 长读 measure：正文段落/标题/列表/脚注 700px 居中；图注与左右排布不套用 */
.bilingual:not(.bilingual--caption):not(.bilingual--side) {
  max-width: var(--reader-measure);
  margin-left: auto;
  margin-right: auto;
}

.bilingual-original-wrap {
  min-width: 0;
}

.bilingual-original {
  margin: 0;
  font-family: var(--reader-font-en);
  font-size: var(--reader-size);
  line-height: var(--reader-line-en);
  color: var(--color-text-primary);
  white-space: pre-wrap;
  overflow-wrap: break-word;
}

.bilingual-translation-area {
  min-width: 0;
}

.bilingual-translation {
  margin: 0;
  padding: 2px var(--space-3);
  border-left: 2px solid var(--reader-translation-border);
  border-radius: var(--radius-md);
  background: var(--reader-translation-bg);
  color: var(--color-text-primary);
  font-family: var(--reader-font-zh);
  font-size: var(--reader-size);
  line-height: var(--reader-line-zh);
  white-space: pre-wrap;
  overflow-wrap: break-word;
}

/* 标题层级 */
.bilingual--heading {
  margin-bottom: var(--space-4);
}

.bilingual--heading .bilingual-original {
  font-size: calc(var(--reader-size) + 5px);
  font-weight: var(--font-weight-semibold);
  line-height: 1.35;
  font-family: var(--reader-font-en);
}

.bilingual--heading .bilingual-translation {
  padding-left: 0;
  border-left: none;
  background: none;
  font-size: calc(var(--reader-size) - 1px);
  font-weight: var(--font-weight-medium);
  color: var(--color-text-secondary);
  line-height: 1.5;
}

.bilingual--heading.bilingual--side .bilingual-translation {
  margin-top: 0;
}

/* 列表：保留原始符号与换行 */
.bilingual--list .bilingual-original,
.bilingual--list .bilingual-translation {
  white-space: pre-wrap;
}

/* 脚注 */
.bilingual--footnote {
  padding-top: var(--space-2);
  border-top: 1px solid var(--color-border-subtle);
}

.bilingual--footnote .bilingual-original,
.bilingual--footnote .bilingual-translation {
  font-size: var(--reader-caption-size);
  line-height: var(--reader-caption-line);
}

/* 图注（CaptionBlock） */
.bilingual--caption {
  margin-bottom: var(--space-3);
}

.bilingual--caption .bilingual-original,
.bilingual--caption .bilingual-translation {
  font-size: var(--reader-caption-size);
  line-height: var(--reader-caption-line);
  font-family: var(--reader-font-en);
}

.bilingual--caption .bilingual-translation {
  font-family: var(--reader-font-zh);
  padding: 1px var(--space-2);
  margin-top: var(--space-0-5);
}

/* 术语 */
.term {
  display: inline;
  padding: 0 1px;
  border: none;
  background: transparent;
  color: inherit;
  font: inherit;
  line-height: inherit;
  text-decoration: underline dotted var(--reader-term-underline);
  text-underline-offset: 3px;
  cursor: pointer;
  border-radius: var(--radius-xs);
}

.term:hover {
  background: var(--color-primary-subtle);
}

.term:focus-visible {
  outline: 2px solid var(--color-focus-ring);
  outline-offset: 1px;
}

.block-note {
  display: inline-block;
  margin-left: var(--space-2);
  padding: 0 var(--space-2);
  border-radius: var(--radius-sm);
  background: var(--color-bg-sunken);
  color: var(--color-text-tertiary);
  font-family: var(--font-family-sans);
  font-size: var(--font-size-2xs);
  vertical-align: middle;
}

/* 翻译状态 */
.translation-pending {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  height: 20px;
}

.translation-skeleton {
  display: inline-block;
  width: 60%;
  height: 14px;
  border-radius: var(--radius-xs);
  background: var(--color-bg-sunken);
}

.translation-pending-text {
  font-size: var(--font-size-2xs);
  color: var(--color-text-tertiary);
}

.translation-failed {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  padding: var(--space-2) var(--space-3);
  border-radius: var(--radius-md);
  background: var(--reader-failed-bg);
  border: 1px solid var(--color-danger);
}

.translation-failed-text {
  font-size: var(--font-size-xs);
  color: var(--reader-failed-text);
}

.translation-fallback-note {
  margin: var(--space-1) 0 0;
  font-size: var(--font-size-2xs);
  color: var(--color-text-tertiary);
}

@media (max-width: 1023px) {
  .bilingual--side {
    flex-direction: column;
    gap: var(--reader-pair-gap);
  }

  .bilingual--side .bilingual-original-wrap {
    padding-right: 0;
    border-right: none;
  }
}

@media (min-width: 768px) and (max-width: 1023px) {
  .bilingual:not(.bilingual--caption):not(.bilingual--side) {
    max-width: 680px;
  }
}

@media (max-width: 767px) {
  .bilingual {
    gap: 8px;
    margin-bottom: 18px;
  }

  .bilingual:not(.bilingual--caption):not(.bilingual--side) {
    max-width: 100%;
  }

  .bilingual-original {
    line-height: 1.8;
  }

  .bilingual-translation {
    line-height: 1.85;
    padding: 2px 10px;
  }
}
</style>

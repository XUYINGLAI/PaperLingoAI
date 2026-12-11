<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { difficultyText, errorTextOf } from '../../utils/format.js'

/**
 * 划词单词浮卡（CR-004）。
 * - 任意单个英文单词都可“加入单词本”，不再用“未收录”阻断，也不引导去提取词列表；
 * - 已收藏显示“已收藏/取消收藏”，保持取消能力；
 * - 释义状态：有释义正常展示；pending 显示“释义待补充”+“重新生成释义”；
 *   none 显示“暂无释义”；生成中显示处理中；
 * - 收藏成功由父组件 toast；position: fixed + Teleport，Esc / 点击外部 / 滚动关闭。
 */
const props = defineProps({
  word: { type: String, required: true },
  anchorRect: { type: Object, default: null },
  /** 论文词汇条目（VocabularyItem）或 null */
  item: { type: Object, default: null },
  /** 个人词库条目（VocabularyEntry）或 null；非 null 表示已收藏 */
  entry: { type: Object, default: null },
  loading: { type: Boolean, default: false },
  error: { type: [String, Object], default: null },
  collecting: { type: Boolean, default: false },
  defining: { type: Boolean, default: false },
})

const emit = defineEmits(['close', 'retry', 'toggle-collect', 'define'])

const popEl = ref(null)
const pos = ref({ top: 8, left: 8, width: 340 })
let openedAt = 0

const wordText = computed(() => props.entry?.word || props.item?.word || props.word)
const phonetic = computed(() => props.entry?.phonetic || props.item?.phonetic || '')
const partOfSpeech = computed(
  () => props.entry?.part_of_speech || props.item?.part_of_speech || ''
)
const meaning = computed(() => props.entry?.meaning_zh || props.item?.meaning_zh || '')
const contextMeaning = computed(
  () => props.entry?.context_meaning || props.item?.context_meaning || ''
)
const exampleSentence = computed(
  () => props.entry?.example_sentence || props.item?.example_sentence || ''
)
const exampleTranslation = computed(
  () => props.entry?.example_translation || props.item?.example_translation || ''
)
const isTechnicalTerm = computed(
  () => Boolean(props.entry?.is_technical_term || props.item?.is_technical_term)
)
const difficulty = computed(() => {
  const value = props.entry || props.item
  return value ? difficultyText(value.difficulty, value.difficulty_source) : ''
})

const hasRecord = computed(() => Boolean(props.entry || props.item))
const collected = computed(() => Boolean(props.entry) || Boolean(props.item?.collected))

/**
 * definition_status 由后端 DTO 派生；本地兜底与后端规则一致：
 * 有释义 ready；manual 且无释义 pending；其余无释义 none。
 */
const definitionStatus = computed(() => {
  if (props.entry?.definition_status) return props.entry.definition_status
  if (meaning.value) return 'ready'
  if (props.item?.source === 'manual') return 'pending'
  return 'none'
})

const errorText = computed(() => (props.error ? errorTextOf(props.error) : ''))

function place() {
  const rect = props.anchorRect
  const el = popEl.value
  const width = Math.min(360, window.innerWidth - 24)
  const height = el?.offsetHeight || 260
  let left = 8
  let top = 8
  if (rect) {
    left = rect.left + (rect.width || 0) / 2 - width / 2
    top = rect.top - height - 8
    if (top < 8) top = (rect.bottom || rect.top) + 8
    if (top + height > window.innerHeight - 8) {
      top = Math.max(8, window.innerHeight - height - 8)
    }
    left = Math.max(8, Math.min(left, window.innerWidth - width - 8))
  } else {
    left = (window.innerWidth - width) / 2
    top = (window.innerHeight - height) / 2
  }
  pos.value = { top, left, width }
}

function handleKeydown(event) {
  if (event.key === 'Escape') {
    event.stopPropagation()
    emit('close')
  }
}

function handleOutside(event) {
  if (!popEl.value) return
  if (!popEl.value.contains(event.target)) emit('close')
}

function handleScroll() {
  if (Date.now() - openedAt > 120) emit('close')
}

onMounted(() => {
  openedAt = Date.now()
  place()
  nextTick(place)
  document.addEventListener('keydown', handleKeydown)
  document.addEventListener('mousedown', handleOutside, true)
  window.addEventListener('scroll', handleScroll, true)
  window.addEventListener('resize', place)
})

onBeforeUnmount(() => {
  document.removeEventListener('keydown', handleKeydown)
  document.removeEventListener('mousedown', handleOutside, true)
  window.removeEventListener('scroll', handleScroll, true)
  window.removeEventListener('resize', place)
})
</script>

<template>
  <Teleport to="body">
    <div
      ref="popEl"
      class="word-popover"
      role="dialog"
      aria-modal="false"
      :aria-label="`单词 ${word} 的详情`"
      tabindex="-1"
      :style="{ top: `${pos.top}px`, left: `${pos.left}px`, width: `${pos.width}px` }"
    >
      <div class="word-popover-head">
        <div class="word-popover-title">
          <span class="word-popover-word">{{ wordText }}</span>
          <span v-if="phonetic" class="word-popover-phonetic">{{ phonetic }}</span>
          <span v-if="partOfSpeech" class="tag">{{ partOfSpeech }}</span>
        </div>
        <button type="button" class="icon-btn word-popover-close" aria-label="关闭单词详情" @click="emit('close')">
          ✕
        </button>
      </div>

      <div v-if="loading" class="word-popover-skeleton" aria-hidden="true">
        <div class="skeleton skeleton-line w-40" />
        <div class="skeleton skeleton-line" />
        <div class="skeleton skeleton-line w-60" />
      </div>

      <div v-else-if="error" class="word-popover-error" role="alert">
        <p>{{ errorText }}</p>
        <button type="button" class="btn btn-sm btn-secondary" @click="emit('retry')">重试</button>
      </div>

      <template v-else>
        <!-- 释义与释义状态 -->
        <p v-if="meaning" class="word-popover-meaning">{{ meaning }}</p>

        <div v-else-if="defining" class="word-popover-pending" role="status">
          正在生成释义…
        </div>

        <div v-else-if="definitionStatus === 'pending' && hasRecord" class="word-popover-pending">
          <span>释义待补充</span>
          <button
            v-if="entry?.id"
            type="button"
            class="btn btn-sm btn-secondary"
            :disabled="defining"
            @click="emit('define', entry)"
          >
            重新生成释义
          </button>
        </div>

        <p v-else-if="definitionStatus === 'none' && hasRecord" class="word-popover-pending">
          暂无释义
        </p>

        <p v-else class="word-popover-hint">加入单词本后会自动生成释义。</p>

        <p v-if="contextMeaning" class="word-popover-context">
          <span class="word-popover-label">文中语境：</span>{{ contextMeaning }}
        </p>

        <div v-if="exampleSentence" class="word-popover-example">
          <p lang="en">{{ exampleSentence }}</p>
          <p v-if="exampleTranslation" class="word-popover-example-zh">
            {{ exampleTranslation }}
          </p>
        </div>

        <p v-if="difficulty" class="word-popover-difficulty">
          难度：{{ difficulty }}
          <template v-if="isTechnicalTerm"> · 专业术语</template>
        </p>

        <button
          type="button"
          class="btn btn-block"
          :class="collected ? 'btn-secondary' : 'btn-primary'"
          :disabled="collecting"
          @click="emit('toggle-collect')"
        >
          {{ collecting ? '处理中…' : collected ? '★ 已收藏 · 取消收藏' : '☆ 加入单词本' }}
        </button>
      </template>

      <p class="word-popover-foot">支持收藏任意英文单词；释义由模型按需生成，仅供参考。</p>
    </div>
  </Teleport>
</template>

<style scoped>
.word-popover {
  position: fixed;
  z-index: var(--z-popover);
  max-width: 380px;
  padding: var(--space-3);
  background: var(--color-bg-raised);
  border: 1px solid var(--color-border-subtle);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-md);
  color: var(--color-text-primary);
}

.word-popover-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-2);
}

.word-popover-title {
  display: flex;
  align-items: center;
  gap: var(--space-1-5);
  flex-wrap: wrap;
}

.word-popover-word {
  font-family: var(--font-family-serif-en);
  font-size: var(--font-size-lg);
  font-weight: var(--font-weight-semibold);
}

.word-popover-phonetic {
  font-size: var(--font-size-xs);
  color: var(--color-text-tertiary);
}

.word-popover-close {
  width: 24px;
  height: 24px;
  font-size: var(--font-size-xs);
}

.word-popover-meaning {
  margin-top: var(--space-2);
  font-size: var(--font-size-sm);
  line-height: 1.6;
}

.word-popover-pending {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  flex-wrap: wrap;
  margin-top: var(--space-2);
  font-size: var(--font-size-sm);
  color: var(--color-text-secondary);
  line-height: 1.6;
}

.word-popover-hint {
  margin-top: var(--space-2);
  font-size: var(--font-size-xs);
  color: var(--color-text-tertiary);
  line-height: 1.6;
}

.word-popover-context {
  margin-top: var(--space-2);
  font-size: var(--font-size-xs);
  line-height: 1.6;
  color: var(--color-text-secondary);
}

.word-popover-label {
  color: var(--color-text-tertiary);
}

.word-popover-example {
  margin-top: var(--space-2);
  padding: var(--space-2) var(--space-3);
  background: var(--color-bg-subtle);
  border-radius: var(--radius-md);
  font-size: var(--font-size-xs);
  line-height: 1.6;
}

.word-popover-example [lang="en"] {
  font-family: var(--font-family-serif-en);
  color: var(--color-text-primary);
}

.word-popover-example-zh {
  margin-top: var(--space-1);
  color: var(--color-text-secondary);
}

.word-popover-difficulty {
  margin: var(--space-2) 0;
  font-size: var(--font-size-xs);
  color: var(--color-text-tertiary);
}

.word-popover-foot {
  margin-top: var(--space-2);
  padding-top: var(--space-2);
  border-top: 1px solid var(--color-border-subtle);
  font-size: var(--font-size-2xs);
  color: var(--color-text-tertiary);
}

.word-popover-error {
  margin-top: var(--space-2);
  font-size: var(--font-size-xs);
  color: var(--color-danger);
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  align-items: flex-start;
}

.word-popover-skeleton {
  margin-top: var(--space-2);
}

.btn-block {
  display: block;
  width: 100%;
  margin-top: var(--space-2);
}

@media (max-width: 767px) {
  .word-popover {
    left: 12px !important;
    right: 12px;
    top: auto !important;
    bottom: 12px;
    width: auto !important;
    max-width: none;
    max-height: 60vh;
    overflow-y: auto;
  }
}
</style>

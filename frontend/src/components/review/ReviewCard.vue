<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { difficultyText } from '../../utils/format.js'

/**
 * 复习卡：正面单词/音标/词性/来源论文，翻开后显示释义/语境/例句与三档自评。
 * 三档：不认识（unknown）/ 模糊（fuzzy）/ 认识（known）。
 * 快捷键：Space/Enter 翻开；1/2/3 对应三档（仅在焦点不在输入控件时生效）。
 */
const props = defineProps({
  entry: { type: Object, required: true },
  submitting: { type: Boolean, default: false },
})

const emit = defineEmits(['submit'])

const revealed = ref(false)

watch(
  () => props.entry?.vocabulary_item_id,
  () => {
    revealed.value = false
  }
)

function reveal() {
  revealed.value = true
}

function submit(result) {
  if (props.submitting || !revealed.value) return
  emit('submit', result)
}

function isFormTarget(target) {
  const tag = target?.tagName
  return ['INPUT', 'TEXTAREA', 'SELECT', 'BUTTON', 'A'].includes(tag)
}

function handleKeydown(event) {
  if (isFormTarget(event.target)) return
  if (!revealed.value) {
    if (event.key === ' ' || event.key === 'Enter') {
      event.preventDefault()
      reveal()
    }
    return
  }
  if (event.key === '1') {
    event.preventDefault()
    submit('unknown')
  } else if (event.key === '2') {
    event.preventDefault()
    submit('fuzzy')
  } else if (event.key === '3') {
    event.preventDefault()
    submit('known')
  }
}

onMounted(() => {
  document.addEventListener('keydown', handleKeydown)
})

onBeforeUnmount(() => {
  document.removeEventListener('keydown', handleKeydown)
})
</script>

<template>
  <article class="review-card">
    <div class="review-front">
      <p class="review-word">{{ entry.word }}</p>
      <p class="review-subline">
        <span v-if="entry.phonetic" class="review-phonetic">{{ entry.phonetic }}</span>
        <span v-if="entry.part_of_speech" class="tag">{{ entry.part_of_speech }}</span>
        <span v-if="entry.difficulty" class="tag">
          {{ difficultyText(entry.difficulty, entry.difficulty_source) }}
        </span>
      </p>
      <p class="review-source">
        来源：{{ entry.paper_title || '未知论文' }}
      </p>
    </div>

    <div v-if="!revealed" class="review-reveal-row">
      <button type="button" class="btn btn-primary btn-lg" @click="reveal">
        显示释义
      </button>
      <p class="review-hint">快捷键：空格 / 回车</p>
    </div>

    <div v-else class="review-back">
      <div class="review-meaning">
        <p class="review-meaning-text">{{ entry.meaning_zh || '暂无释义' }}</p>
        <p v-if="entry.context_meaning" class="review-context">
          <span class="review-label">文中语境：</span>{{ entry.context_meaning }}
        </p>
      </div>

      <div v-if="entry.example_sentence" class="review-example">
        <p lang="en">{{ entry.example_sentence }}</p>
        <p v-if="entry.example_translation" class="review-example-zh">
          {{ entry.example_translation }}
        </p>
      </div>

      <div class="review-actions" role="group" aria-label="自评结果">
        <button
          type="button"
          class="btn review-btn review-btn--unknown"
          :disabled="submitting"
          @click="submit('unknown')"
        >
          不认识 <kbd>1</kbd>
        </button>
        <button
          type="button"
          class="btn review-btn review-btn--fuzzy"
          :disabled="submitting"
          @click="submit('fuzzy')"
        >
          模糊 <kbd>2</kbd>
        </button>
        <button
          type="button"
          class="btn review-btn review-btn--known"
          :disabled="submitting"
          @click="submit('known')"
        >
          认识 <kbd>3</kbd>
        </button>
      </div>
      <p v-if="submitting" class="review-hint">正在保存本次结果…</p>
    </div>
  </article>
</template>

<style scoped>
.review-card {
  display: flex;
  flex-direction: column;
  gap: var(--space-5);
  padding: var(--space-7);
  background: var(--color-bg-surface);
  border: 1px solid var(--color-border-subtle);
  border-radius: var(--radius-xl);
  box-shadow: var(--shadow-md);
  text-align: center;
}

.review-word {
  font-family: var(--font-family-serif-en);
  font-size: var(--font-size-3xl);
  font-weight: var(--font-weight-semibold);
  color: var(--color-text-primary);
  word-break: break-word;
}

.review-subline {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: var(--space-2);
  margin-top: var(--space-2);
  flex-wrap: wrap;
}

.review-phonetic {
  font-size: var(--font-size-sm);
  color: var(--color-text-tertiary);
}

.review-source {
  margin-top: var(--space-2);
  font-size: var(--font-size-xs);
  color: var(--color-text-tertiary);
}

.review-reveal-row {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-2);
}

.review-hint {
  font-size: var(--font-size-2xs);
  color: var(--color-text-tertiary);
}

.review-back {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
  text-align: left;
  border-top: 1px solid var(--color-border-subtle);
  padding-top: var(--space-5);
}

.review-meaning-text {
  font-size: var(--font-size-md);
  line-height: 1.7;
  color: var(--color-text-primary);
}

.review-context {
  margin-top: var(--space-2);
  font-size: var(--font-size-sm);
  color: var(--color-text-secondary);
  line-height: 1.7;
}

.review-label {
  color: var(--color-text-tertiary);
}

.review-example {
  padding: var(--space-3) var(--space-4);
  border-radius: var(--radius-md);
  background: var(--color-bg-subtle);
  font-size: var(--font-size-sm);
  line-height: 1.7;
}

.review-example [lang="en"] {
  font-family: var(--font-family-serif-en);
}

.review-example-zh {
  margin-top: var(--space-1);
  color: var(--color-text-secondary);
}

.review-actions {
  display: flex;
  gap: var(--space-3);
  justify-content: center;
  flex-wrap: wrap;
}

.review-btn {
  min-width: 120px;
  height: 40px;
}

.review-btn--unknown {
  background: var(--color-danger-subtle);
  color: var(--color-danger);
  border: 1px solid var(--color-danger);
}

.review-btn--fuzzy {
  background: var(--color-warning-subtle);
  color: var(--color-warning);
  border: 1px solid var(--color-warning);
}

.review-btn--known {
  background: var(--color-success-subtle);
  color: var(--color-success);
  border: 1px solid var(--color-success);
}

.review-btn:hover:not(:disabled) {
  filter: brightness(0.97);
}

.review-btn kbd {
  margin-left: var(--space-1);
  padding: 0 4px;
  border-radius: var(--radius-xs);
  border: 1px solid currentColor;
  font-size: var(--font-size-2xs);
  opacity: 0.7;
}

@media (max-width: 767px) {
  .review-card {
    padding: var(--space-5);
  }

  .review-word {
    font-size: var(--font-size-2xl);
  }

  .review-btn {
    flex: 1;
    min-width: 0;
  }
}
</style>

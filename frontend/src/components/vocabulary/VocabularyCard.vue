<script setup>
import { computed } from 'vue'
import {
  categoryLabel,
  difficultyText,
  formatDate,
  learningStatusLabel,
} from '../../utils/format.js'

/**
 * 个人词库条目卡片：单词/音标/词性/释义/难度（估计需标注）/来源论文/
 * 复习状态/收藏时间；操作：详情、删除。
 */
const props = defineProps({
  entry: { type: Object, required: true },
})

const emit = defineEmits(['detail', 'remove'])

const sourceHref = computed(() =>
  props.entry.paper_id
    ? `#/papers/${encodeURIComponent(props.entry.paper_id)}/read`
    : '#'
)
const difficulty = computed(() =>
  difficultyText(props.entry.difficulty, props.entry.difficulty_source)
)
const statusText = computed(() => learningStatusLabel(props.entry.learning_status))
/** CR-004：手动加入且释义生成失败的条目显示“释义待补充” */
const meaningText = computed(() => {
  if (props.entry.meaning_zh) return props.entry.meaning_zh
  if (props.entry.definition_status === 'pending') return '释义待补充'
  return '暂无释义'
})
</script>

<template>
  <article class="vocab-card">
    <div class="vocab-card-main">
      <div class="vocab-card-headline">
        <span class="vocab-word">{{ entry.word }}</span>
        <span v-if="entry.phonetic" class="vocab-phonetic">{{ entry.phonetic }}</span>
        <span v-if="entry.part_of_speech" class="tag">{{ entry.part_of_speech }}</span>
        <span class="tag">{{ categoryLabel(entry.category) }}</span>
      </div>

      <p class="vocab-meaning">{{ meaningText }}</p>
      <p v-if="entry.context_meaning" class="vocab-context">
        文中语境：{{ entry.context_meaning }}
      </p>

      <div class="vocab-meta">
        <span>难度：{{ difficulty }}</span>
        <span aria-hidden="true">·</span>
        <span>
          来源：
          <a :href="sourceHref" class="vocab-source">{{ entry.paper_title || '未知论文' }}</a>
        </span>
        <span aria-hidden="true">·</span>
        <span>{{ statusText }}</span>
        <span aria-hidden="true">·</span>
        <span>收藏于 {{ formatDate(entry.collected_at) }}</span>
      </div>
    </div>

    <div class="vocab-card-actions">
      <button type="button" class="btn btn-sm btn-secondary" @click="emit('detail', entry)">
        详情
      </button>
      <button type="button" class="btn btn-sm btn-ghost vocab-remove" @click="emit('remove', entry)">
        删除
      </button>
    </div>
  </article>
</template>

<style scoped>
.vocab-card {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-4);
  padding: var(--space-4) var(--space-5);
  background: var(--color-bg-surface);
  border: 1px solid var(--color-border-subtle);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-sm);
}

.vocab-card-main {
  min-width: 0;
  flex: 1;
}

.vocab-card-headline {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex-wrap: wrap;
}

.vocab-word {
  font-family: var(--font-family-serif-en);
  font-size: var(--font-size-lg);
  font-weight: var(--font-weight-semibold);
  color: var(--color-text-primary);
}

.vocab-phonetic {
  font-size: var(--font-size-xs);
  color: var(--color-text-tertiary);
}

.vocab-meaning {
  margin-top: var(--space-1);
  font-size: var(--font-size-sm);
  color: var(--color-text-primary);
  line-height: 1.6;
}

.vocab-context {
  margin-top: var(--space-1);
  font-size: var(--font-size-xs);
  color: var(--color-text-secondary);
  line-height: 1.6;
}

.vocab-meta {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
  margin-top: var(--space-2);
  font-size: var(--font-size-xs);
  color: var(--color-text-tertiary);
}

.vocab-source {
  color: var(--color-link);
}

.vocab-card-actions {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  flex: 0 0 auto;
}

.vocab-remove {
  color: var(--color-danger);
}

@media (max-width: 767px) {
  .vocab-card {
    flex-direction: column;
  }

  .vocab-card-actions {
    flex-direction: row;
  }
}
</style>

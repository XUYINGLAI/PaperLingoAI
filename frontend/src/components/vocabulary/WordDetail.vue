<script setup>
import { computed, onBeforeUnmount, watch } from 'vue'
import {
  categoryLabel,
  difficultyText,
  formatDateTime,
  learningStatusLabel,
} from '../../utils/format.js'
import { lockBodyScroll, unlockBodyScroll } from '../../stores/app.js'

/**
 * 词库详情抽屉：完整字段 + 难度来源说明 + 取消收藏入口。
 * 关闭后返回列表（列表状态由父组件保持）。
 */
const props = defineProps({
  open: { type: Boolean, default: false },
  entry: { type: Object, default: null },
  busy: { type: Boolean, default: false },
  /** 释义重新生成中（CR-004） */
  defining: { type: Boolean, default: false },
})

const emit = defineEmits(['update:open', 'close', 'remove', 'define'])

/**
 * 释义状态：优先使用后端 DTO 的 definition_status；
 * 旧数据无该字段时按“有释义 ready / 无释义”兜底。
 */
const definitionStatus = computed(() => {
  if (props.entry?.definition_status) return props.entry.definition_status
  return props.entry?.meaning_zh ? 'ready' : 'none'
})

let locked = false

const difficulty = computed(() =>
  props.entry
    ? difficultyText(props.entry.difficulty, props.entry.difficulty_source)
    : '—'
)

const difficultySourceText = computed(() => {
  if (!props.entry?.difficulty) return '暂无难度信息'
  return props.entry.difficulty_source === 'model_estimate'
    ? '由模型估计，仅作学习参考，不代表权威词典等级。'
    : '来自词典数据。'
})

const sourceHref = computed(() =>
  props.entry?.paper_id
    ? `#/papers/${encodeURIComponent(props.entry.paper_id)}/read`
    : ''
)

function close() {
  emit('update:open', false)
  emit('close')
}

function handleKeydown(event) {
  if (event.key === 'Escape') {
    event.stopPropagation()
    close()
  }
}

watch(
  () => props.open,
  (open) => {
    if (open) {
      if (!locked) {
        lockBodyScroll()
        locked = true
      }
      document.addEventListener('keydown', handleKeydown)
    } else {
      if (locked) {
        unlockBodyScroll()
        locked = false
      }
      document.removeEventListener('keydown', handleKeydown)
    }
  }
)

onBeforeUnmount(() => {
  document.removeEventListener('keydown', handleKeydown)
  if (locked) {
    unlockBodyScroll()
    locked = false
  }
})
</script>

<template>
  <Teleport to="body">
    <div v-if="open && entry">
      <div class="drawer-mask" @click="close" />
      <aside class="drawer" role="dialog" aria-modal="true" :aria-label="`单词 ${entry.word} 的详情`">
        <header class="drawer-header">
          <div>
            <h2 class="drawer-title">{{ entry.word }}</h2>
            <p class="word-detail-sub">
              <span v-if="entry.phonetic">{{ entry.phonetic }}</span>
              <span v-if="entry.part_of_speech" class="tag">{{ entry.part_of_speech }}</span>
              <span class="tag">{{ categoryLabel(entry.category) }}</span>
            </p>
          </div>
          <button type="button" class="icon-btn" aria-label="关闭详情" @click="close">✕</button>
        </header>

        <div class="drawer-body">
          <section class="word-detail-section">
            <h3 class="word-detail-label">中文释义</h3>
            <p v-if="entry.meaning_zh">{{ entry.meaning_zh }}</p>
            <div v-else-if="definitionStatus === 'pending'" class="word-detail-pending">
              <span>释义待补充</span>
              <button
                type="button"
                class="btn btn-sm btn-secondary"
                :disabled="defining"
                @click="emit('define', entry)"
              >
                {{ defining ? '生成中…' : '重新生成释义' }}
              </button>
            </div>
            <p v-else>暂无释义</p>
          </section>

          <section v-if="entry.context_meaning" class="word-detail-section">
            <h3 class="word-detail-label">文中语境</h3>
            <p>{{ entry.context_meaning }}</p>
          </section>

          <section v-if="entry.example_sentence" class="word-detail-section">
            <h3 class="word-detail-label">原文例句</h3>
            <p lang="en" class="word-detail-example">{{ entry.example_sentence }}</p>
            <p v-if="entry.example_translation" class="word-detail-example-zh">
              {{ entry.example_translation }}
            </p>
          </section>

          <section class="word-detail-section">
            <h3 class="word-detail-label">难度</h3>
            <p>{{ difficulty }}</p>
            <p class="word-detail-note">{{ difficultySourceText }}</p>
          </section>

          <section class="word-detail-section">
            <h3 class="word-detail-label">学习状态</h3>
            <p>
              {{ learningStatusLabel(entry.learning_status) }}
              <template v-if="entry.review_count"> · 已复习 {{ entry.review_count }} 次</template>
              <template v-if="entry.interval_days"> · 间隔 {{ entry.interval_days }} 天</template>
            </p>
            <p v-if="entry.next_review_at" class="word-detail-note">
              下次复习：{{ formatDateTime(entry.next_review_at) }}
            </p>
          </section>

          <section class="word-detail-section">
            <h3 class="word-detail-label">来源论文</h3>
            <p>
              <a v-if="sourceHref" :href="sourceHref" class="link-button">{{ entry.paper_title || '打开论文' }}</a>
              <span v-else>{{ entry.paper_title || '未知论文' }}</span>
            </p>
            <p class="word-detail-note">收藏时间：{{ formatDateTime(entry.collected_at) }}</p>
          </section>
        </div>

        <footer class="word-detail-footer">
          <button type="button" class="btn btn-secondary" @click="close">关闭</button>
          <button
            type="button"
            class="btn btn-danger-ghost"
            :disabled="busy"
            @click="emit('remove', entry)"
          >
            {{ busy ? '处理中…' : '从词库移除' }}
          </button>
        </footer>
      </aside>
    </div>
  </Teleport>
</template>

<style scoped>
.word-detail-sub {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  margin-top: var(--space-1);
  font-size: var(--font-size-xs);
  color: var(--color-text-tertiary);
  flex-wrap: wrap;
}

.word-detail-section {
  padding: var(--space-3) 0;
  border-bottom: 1px solid var(--color-border-subtle);
  font-size: var(--font-size-sm);
  line-height: 1.7;
}

.word-detail-section:last-child {
  border-bottom: none;
}

.word-detail-label {
  margin-bottom: var(--space-1);
  font-size: var(--font-size-2xs);
  font-weight: var(--font-weight-semibold);
  color: var(--color-text-tertiary);
  text-transform: none;
  letter-spacing: 0.02em;
}

.word-detail-pending {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  flex-wrap: wrap;
  color: var(--color-text-secondary);
}

.word-detail-example {
  font-family: var(--font-family-serif-en);
}

.word-detail-example-zh {
  margin-top: var(--space-1);
  color: var(--color-text-secondary);
}

.word-detail-note {
  font-size: var(--font-size-xs);
  color: var(--color-text-tertiary);
}

.word-detail-footer {
  display: flex;
  justify-content: space-between;
  gap: var(--space-2);
  padding: var(--space-3) var(--space-5);
  border-top: 1px solid var(--color-border-subtle);
  background: var(--color-bg-surface);
}
</style>

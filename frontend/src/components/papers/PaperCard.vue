<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import StatusChip from '../common/StatusChip.vue'
import ProgressBar from '../common/ProgressBar.vue'
import {
  displayStatusOf,
  paperStatusText,
  sourceTypeLabel,
  formatRelative,
  formatPercent,
} from '../../utils/format.js'

/**
 * 论文列表卡片：标题、来源、状态胶囊、阅读进度、主操作与更多菜单。
 * 主操作唯一：“继续阅读”（可阅读）或“查看进度”（处理中/失败）。
 */
const props = defineProps({
  paper: { type: Object, required: true },
  busy: { type: Boolean, default: false },
  /**
   * 真实阅读进度百分比（来自 /papers/{id}/progress）。
   * 注意 paper.progress 是处理进度，不能当作阅读进度。
   */
  readingPercent: { type: Number, default: null },
})

const emit = defineEmits(['open', 'delete', 'retry', 'rename'])

const menuOpen = ref(false)
const menuWrap = ref(null)

const status = computed(() => displayStatusOf(props.paper))
const readable = computed(() => Boolean(props.paper.readable))
const readingPercentValue = computed(() => {
  const value = Number(props.readingPercent)
  if (!Number.isFinite(value)) return null
  return Math.round(Math.max(0, Math.min(100, value)))
})
const statusText = computed(() =>
  paperStatusText(props.paper, props.paper.progress?.translation)
)
const canRetry = computed(() => {
  const p = props.paper
  // CR-006：词汇提取已停用，旧 vocabulary_status 失败不再提供“重试处理”
  return (
    status.value === 'failed' ||
    p.parse_status === 'failed' ||
    p.translation_status === 'failed'
  )
})
const readHref = computed(() => `#/papers/${encodeURIComponent(props.paper.id)}/read`)

function toggleMenu(event) {
  event.stopPropagation()
  menuOpen.value = !menuOpen.value
}

function handleDocumentClick(event) {
  if (!menuWrap.value?.contains(event.target)) menuOpen.value = false
}

watch(menuOpen, (open) => {
  if (open) {
    document.addEventListener('click', handleDocumentClick)
  } else {
    document.removeEventListener('click', handleDocumentClick)
  }
})

onBeforeUnmount(() => {
  document.removeEventListener('click', handleDocumentClick)
})

function onOpen() {
  emit('open', props.paper)
}

function onRetry() {
  menuOpen.value = false
  emit('retry', props.paper)
}

function onRename() {
  menuOpen.value = false
  emit('rename', props.paper)
}

function onDelete() {
  menuOpen.value = false
  emit('delete', props.paper)
}
</script>

<template>
  <article class="paper-card">
    <div class="paper-card-head">
      <div class="paper-card-heading">
        <a class="paper-card-title clamp-2" :href="readHref" :title="paper.title || '未命名论文'">
          {{ paper.title || '未命名论文' }}
        </a>
        <div class="paper-card-chips">
          <StatusChip :status="status" :label="statusText" />
          <span class="tag">{{ sourceTypeLabel(paper.source_type) }}</span>
        </div>
      </div>

      <div ref="menuWrap" class="menu-wrap">
        <button
          type="button"
          class="icon-btn"
          aria-haspopup="menu"
          :aria-expanded="menuOpen ? 'true' : 'false'"
          aria-label="更多操作"
          :disabled="busy"
          @click="toggleMenu"
        >
          ⋯
        </button>
        <div v-if="menuOpen" class="menu-pop" role="menu">
          <button
            v-if="canRetry"
            type="button"
            class="menu-item"
            role="menuitem"
            :disabled="busy"
            @click="onRetry"
          >
            重试处理
          </button>
          <!-- CR-001：处理中/失败/可阅读三种状态都可改名，busy 时禁用 -->
          <button
            type="button"
            class="menu-item"
            role="menuitem"
            :disabled="busy"
            @click="onRename"
          >
            修改论文名称
          </button>
          <button
            type="button"
            class="menu-item menu-item--danger"
            role="menuitem"
            :disabled="busy"
            @click="onDelete"
          >
            删除论文
          </button>
        </div>
      </div>
    </div>

    <p class="paper-card-meta">
      <span>导入 {{ formatRelative(paper.created_at) }}</span>
      <span aria-hidden="true">·</span>
      <span>
        阅读进度
        {{ readingPercentValue === null ? '—' : formatPercent(readingPercentValue) }}
      </span>
      <template v-if="paper.page_count">
        <span aria-hidden="true">·</span>
        <span>{{ paper.page_count }} 页</span>
      </template>
    </p>

    <ProgressBar
      v-if="readingPercentValue !== null"
      :value="readingPercentValue"
      :label="`阅读进度 ${readingPercentValue}%`"
      class="paper-card-progress"
    />

    <p v-if="status === 'failed'" class="paper-card-failed">
      处理失败，原始记录仍保留；可在更多菜单中重试，或直接查看进度。
    </p>

    <div class="paper-card-actions">
      <button type="button" class="btn" :class="readable ? 'btn-primary' : 'btn-secondary'" @click="onOpen">
        {{ readable ? '继续阅读' : '查看进度' }}
      </button>
      <span v-if="busy" class="paper-card-busy">
        <span class="spinner" aria-hidden="true" />
        处理中…
      </span>
    </div>
  </article>
</template>

<style scoped>
.paper-card {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  padding: var(--space-5);
  background: var(--color-bg-surface);
  border: 1px solid var(--color-border-subtle);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-sm);
}

.paper-card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-3);
}

.paper-card-heading {
  min-width: 0;
  flex: 1;
}

.paper-card-title {
  display: block;
  color: var(--color-text-primary);
  font-family: var(--font-family-serif-en);
  font-size: var(--font-size-md);
  font-weight: var(--font-weight-semibold);
  line-height: 1.45;
  text-decoration: none;
  word-break: break-word;
}

.paper-card-title:hover {
  color: var(--color-primary);
  text-decoration: underline;
}

.paper-card-chips {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  margin-top: var(--space-2);
  flex-wrap: wrap;
}

.paper-card-meta {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
  color: var(--color-text-tertiary);
  font-size: var(--font-size-xs);
}

.paper-card-progress {
  max-width: 360px;
}

.paper-card-failed {
  font-size: var(--font-size-xs);
  color: var(--color-danger);
}

.paper-card-actions {
  display: flex;
  align-items: center;
  gap: var(--space-3);
}

.paper-card-busy {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1-5);
  color: var(--color-text-tertiary);
  font-size: var(--font-size-xs);
}
</style>

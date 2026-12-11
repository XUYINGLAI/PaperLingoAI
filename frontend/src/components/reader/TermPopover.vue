<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { categoryLabel as categoryText } from '../../utils/format.js'

/**
 * 术语解释浮卡：名称（原文）/类别/中文解释/用途（若提供）。
 * - position: fixed + Teleport 到 body，视口内翻转、左右防溢出；
 * - 同时只开一个（由 ReaderView 保证）；
 * - Esc / 点击外部 / 滚动关闭，焦点由父组件归还触发术语。
 * 数据缺失时显示“暂无解释”，不编造。
 */
const props = defineProps({
  original: { type: String, required: true },
  anchorRect: { type: Object, default: null },
  /** GlossaryTerm（effective）或 null */
  data: { type: Object, default: null },
  loading: { type: Boolean, default: false },
})

const emit = defineEmits(['close'])

const popEl = ref(null)
const pos = ref({ top: 8, left: 8, width: 320 })
let openedAt = 0

const category = computed(() => categoryText(props.data?.category))
const explanation = computed(() => props.data?.explanation || '')
const usage = computed(() => props.data?.usage || props.data?.note || '')

function place() {
  const rect = props.anchorRect
  const el = popEl.value
  const width = Math.min(340, window.innerWidth - 24)
  const height = el?.offsetHeight || 220
  let left = 8
  let top = 8
  if (rect) {
    left = rect.left + (rect.width || 0) / 2 - width / 2
    top = rect.top - height - 8
    if (top < 8) {
      top = (rect.bottom || rect.top) + 8
    }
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
      class="term-popover"
      role="dialog"
      aria-modal="false"
      :aria-label="`术语 ${original} 的解释`"
      tabindex="-1"
      :style="{ top: `${pos.top}px`, left: `${pos.left}px`, width: `${pos.width}px` }"
    >
      <div class="term-popover-head">
        <span class="term-popover-name">{{ original }}</span>
        <button type="button" class="icon-btn term-popover-close" aria-label="关闭术语解释" @click="emit('close')">
          ✕
        </button>
      </div>

      <div v-if="loading" class="term-popover-skeleton" aria-hidden="true">
        <div class="skeleton skeleton-line w-60" />
        <div class="skeleton skeleton-line" />
        <div class="skeleton skeleton-line w-40" />
      </div>

      <template v-else>
        <div class="term-popover-meta">
          <span class="tag">{{ category || '术语' }}</span>
        </div>
        <p v-if="explanation" class="term-popover-explanation">{{ explanation }}</p>
        <p v-else class="term-popover-empty">暂无解释</p>
        <p v-if="usage" class="term-popover-usage">
          <span class="term-popover-usage-label">用途：</span>{{ usage }}
        </p>
      </template>

      <p class="term-popover-foot">受保护术语，保留英文原形</p>
    </div>
  </Teleport>
</template>

<style scoped>
.term-popover {
  position: fixed;
  z-index: var(--z-popover);
  max-width: 360px;
  padding: var(--space-3);
  background: var(--color-bg-raised);
  border: 1px solid var(--color-border-subtle);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-md);
  color: var(--color-text-primary);
}

.term-popover-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-2);
}

.term-popover-name {
  font-family: var(--font-family-serif-en);
  font-size: var(--font-size-md);
  font-weight: var(--font-weight-semibold);
  word-break: break-word;
}

.term-popover-close {
  width: 24px;
  height: 24px;
  font-size: var(--font-size-xs);
}

.term-popover-meta {
  margin-top: var(--space-1);
}

.term-popover-explanation {
  margin-top: var(--space-2);
  font-size: var(--font-size-xs);
  line-height: 1.7;
  color: var(--color-text-primary);
}

.term-popover-empty {
  margin-top: var(--space-2);
  font-size: var(--font-size-xs);
  color: var(--color-text-tertiary);
}

.term-popover-usage {
  margin-top: var(--space-2);
  font-size: var(--font-size-xs);
  line-height: 1.6;
  color: var(--color-text-secondary);
}

.term-popover-usage-label {
  color: var(--color-text-tertiary);
}

.term-popover-foot {
  margin-top: var(--space-2);
  padding-top: var(--space-2);
  border-top: 1px solid var(--color-border-subtle);
  font-size: var(--font-size-2xs);
  color: var(--color-text-tertiary);
}

.term-popover-skeleton {
  margin-top: var(--space-2);
}

@media (max-width: 767px) {
  .term-popover {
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

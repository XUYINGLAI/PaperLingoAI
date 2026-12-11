<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import ErrorState from '../common/ErrorState.vue'
import LocalNailong from '../common/LocalNailong.vue'

/**
 * 左侧目录：章节列表、当前章节高亮、点击跳转。
 * 当前章节由 ReaderView 用“当前块 section_id”驱动，与阅读进度同一判定。
 */
const props = defineProps({
  sections: { type: Array, default: () => [] },
  currentSectionId: { type: String, default: '' },
  loading: { type: Boolean, default: false },
  error: { type: [String, Object], default: null },
})

const emit = defineEmits(['select', 'retry'])

const visibleSections = computed(() =>
  [...props.sections]
    .filter((section) => section && (section.title || section.section_key))
    .sort((a, b) => (a.order_index ?? 0) - (b.order_index ?? 0))
)

const navRef = ref(null)

// 当前章节变化时，只滚动左栏目录让高亮项进入可视区（不抢键盘焦点）
watch(
  () => [props.currentSectionId, visibleSections.value.length],
  async () => {
    if (!props.currentSectionId) return
    await nextTick()
    const active = navRef.value?.querySelector('.outline-item.is-active')
    active?.scrollIntoView?.({ block: 'nearest' })
  }
)

function levelClass(section) {
  const level = Math.min(3, Math.max(1, Number(section.level) || 1))
  return `outline-level-${level}`
}

function labelOf(section) {
  if (section.title) return section.title
  if (section.section_key) return `第 ${section.section_key} 节`
  return '未命名章节'
}

function onSelect(section) {
  emit('select', section)
}
</script>

<template>
  <div class="outline-sidebar">
    <div class="outline-header">
      <div class="outline-title-row">
        <LocalNailong
          name="06"
          fallback="/brand/mascot-peek.svg"
          :width="40"
          :height="40"
          class="outline-bookmark"
        />
        <h2 class="outline-title">目录</h2>
      </div>
      <span v-if="visibleSections.length" class="badge-count">{{ visibleSections.length }}</span>
    </div>

    <div v-if="loading" class="outline-skeleton" aria-hidden="true">
      <div v-for="i in 6" :key="i" class="skeleton skeleton-line w-60" />
    </div>

    <ErrorState
      v-else-if="error"
      compact
      title="目录加载失败"
      :message="error"
      @retry="emit('retry')"
    />

    <p v-else-if="!visibleSections.length" class="outline-empty">
      未识别到目录，正文仍可正常阅读。
    </p>

    <nav v-else ref="navRef" aria-label="论文目录">
      <ul class="outline-list">
        <li v-for="section in visibleSections" :key="section.id">
          <button
            type="button"
            class="outline-item"
            :class="[levelClass(section), { 'is-active': section.id === currentSectionId }]"
            :aria-current="section.id === currentSectionId ? 'location' : undefined"
            :title="labelOf(section)"
            @click="onSelect(section)"
          >
            {{ labelOf(section) }}
          </button>
        </li>
      </ul>
    </nav>

  </div>
</template>

<style scoped>
.outline-sidebar {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  height: 100%;
  padding: var(--space-4) var(--space-3);
  overflow-y: auto;
}

.outline-header {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: 0 var(--space-2);
}

.outline-title {
  font-size: var(--font-size-sm);
  font-weight: var(--font-weight-semibold);
  color: var(--color-text-primary);
}

.outline-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.outline-item {
  display: block;
  width: 100%;
  padding: var(--space-1-5) var(--space-2);
  border-left: 3px solid transparent;
  border-radius: var(--radius-sm);
  background: none;
  color: var(--color-text-secondary);
  font-size: var(--font-size-xs);
  line-height: 1.45;
  text-align: left;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  cursor: pointer;
}

.outline-item:hover {
  background: var(--color-bg-subtle);
  color: var(--color-text-primary);
}

.outline-item.is-active {
  border-left-color: var(--color-primary);
  background: var(--color-primary-subtle);
  color: var(--color-primary);
  font-weight: var(--font-weight-semibold);
}

.outline-level-2 {
  padding-left: var(--space-5);
  font-size: var(--font-size-2xs);
}

.outline-level-3 {
  padding-left: var(--space-7);
  font-size: var(--font-size-2xs);
  color: var(--color-text-tertiary);
}

.outline-empty {
  padding: var(--space-4) var(--space-2);
  font-size: var(--font-size-xs);
  color: var(--color-text-tertiary);
}

.outline-skeleton {
  padding: 0 var(--space-2);
}

.outline-title-row {
  display: flex;
  align-items: center;
  gap: var(--space-1);
}

.outline-bookmark {
  width: 48px;
  height: auto;
  padding: 2px;
  opacity: 0.95;
  object-fit: contain;
}

@media (max-width: 1023px) {
  .outline-mascot {
    display: none;
  }
}
</style>

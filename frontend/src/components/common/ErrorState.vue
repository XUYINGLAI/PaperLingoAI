<script setup>
import { computed } from 'vue'
import { errorTextOf } from '../../utils/format.js'

/**
 * 行内/页面级错误：中文原因 + 重试。
 * message 可以直接传 ApiError，也可以传已翻译的文案。
 */
const props = defineProps({
  title: { type: String, default: '加载没有成功' },
  message: { type: [String, Object], default: '' },
  retryText: { type: String, default: '重试' },
  /** 紧凑模式（模块行内使用） */
  compact: { type: Boolean, default: false },
  /** 是否显示重试按钮 */
  retryable: { type: Boolean, default: true },
})

const emit = defineEmits(['retry'])

const text = computed(() => {
  if (!props.message) return '请稍后重试。'
  if (typeof props.message === 'string') return props.message
  return errorTextOf(props.message)
})
</script>

<template>
  <div class="error-state" :class="{ 'error-state--compact': compact }" role="alert">
    <p class="error-state-title">{{ title }}</p>
    <p class="error-state-desc">{{ text }}</p>
    <div v-if="retryable || $slots.actions" class="error-state-actions">
      <button v-if="retryable" type="button" class="btn btn-secondary btn-sm" @click="emit('retry')">
        {{ retryText }}
      </button>
      <slot name="actions" />
    </div>
  </div>
</template>

<style scoped>
.error-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: var(--space-2);
  padding: var(--space-8) var(--space-5);
  color: var(--color-text-secondary);
}

.error-state--compact {
  flex-direction: row;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-start;
  text-align: left;
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--color-danger);
  border-radius: var(--radius-md);
  background: var(--color-danger-subtle);
}

.error-state-title {
  font-size: var(--font-size-sm);
  font-weight: var(--font-weight-semibold);
  color: var(--color-danger);
}

.error-state-desc {
  font-size: var(--font-size-xs);
  line-height: 1.6;
}

.error-state-actions {
  display: flex;
  gap: var(--space-2);
  flex-wrap: wrap;
}
</style>

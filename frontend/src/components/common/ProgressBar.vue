<script setup>
import { computed } from 'vue'

/**
 * 进度条：确定进度传 value（0–100）；未知进度传 indeterminate。
 * 提供 role=progressbar 与 aria 属性；不得伪造百分比。
 */
const props = defineProps({
  value: { type: Number, default: null },
  indeterminate: { type: Boolean, default: false },
  label: { type: String, default: '处理进度' },
  showValue: { type: Boolean, default: false },
})

const isIndeterminate = computed(
  () => props.indeterminate || props.value === null || props.value === undefined
)
const clamped = computed(() => {
  const num = Number(props.value)
  if (!Number.isFinite(num)) return 0
  return Math.max(0, Math.min(100, num))
})

const ariaNow = computed(() => (isIndeterminate.value ? undefined : clamped.value))
</script>

<template>
  <div class="progressbar">
    <div
      class="progressbar-track"
      role="progressbar"
      :aria-label="label"
      :aria-valuemin="isIndeterminate ? undefined : 0"
      :aria-valuemax="isIndeterminate ? undefined : 100"
      :aria-valuenow="ariaNow"
      :aria-valuetext="isIndeterminate ? '处理中' : `${clamped}%`"
    >
      <div
        v-if="!isIndeterminate"
        class="progressbar-fill"
        :style="{ width: `${clamped}%` }"
      />
      <div v-else class="progressbar-fill progressbar-fill--indeterminate" />
    </div>
    <span v-if="showValue && !isIndeterminate" class="progressbar-value tabular">
      {{ clamped }}%
    </span>
  </div>
</template>

<style scoped>
.progressbar {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  width: 100%;
}

.progressbar-track {
  position: relative;
  flex: 1;
  height: 4px;
  border-radius: var(--radius-pill);
  background: var(--color-brand-yellow-soft);
  overflow: hidden;
}

.progressbar-fill {
  height: 100%;
  border-radius: var(--radius-pill);
  background: var(--color-primary);
  transition: width var(--duration-base) var(--easing-standard);
}

.progressbar-fill--indeterminate {
  width: 36%;
  animation: progressbar-slide 1.4s var(--easing-standard) infinite;
}

@keyframes progressbar-slide {
  0% {
    transform: translateX(-100%);
  }
  100% {
    transform: translateX(320%);
  }
}

.progressbar-value {
  flex: 0 0 auto;
  font-size: var(--font-size-xs);
  color: var(--color-text-secondary);
}
</style>

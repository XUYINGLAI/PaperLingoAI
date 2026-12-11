<script setup>
/**
 * 空状态：说明 + 主操作（通过 actions 插槽传入按钮）。
 */
defineProps({
  title: { type: String, default: '这里还没有内容' },
  description: { type: String, default: '' },
  icon: { type: String, default: '○' },
})
</script>

<template>
  <div class="empty-state">
    <span class="empty-icon" aria-hidden="true">{{ icon }}</span>
    <p class="empty-title">{{ title }}</p>
    <p v-if="description" class="empty-desc">{{ description }}</p>
    <div v-if="$slots.actions" class="empty-actions">
      <slot name="actions" />
    </div>
  </div>
</template>

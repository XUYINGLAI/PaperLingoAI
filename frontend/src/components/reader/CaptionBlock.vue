<script setup>
import BilingualBlock from './BilingualBlock.vue'

/**
 * 图注/表注块：固定“原文图注 → 译文图注”上下顺序，
 * 图号保留（原文本自带），译文缺失/失败时回退原文 + 状态提示。
 * 术语点击与单段重试事件向上转发给 ReaderView。
 */
defineProps({
  block: { type: Object, required: true },
  mode: { type: String, default: 'bilingual' },
})

const emit = defineEmits(['term-click', 'retry-block'])
</script>

<template>
  <BilingualBlock
    :block="block"
    :mode="mode"
    layout="stacked"
    variant="caption"
    @term-click="emit('term-click', $event)"
    @retry-block="emit('retry-block', $event)"
  />
</template>

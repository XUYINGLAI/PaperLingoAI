<script setup>
/**
 * 学习栏组件（CR-006 起停用）。
 *
 * MVP 已删除自动词汇提取，阅读页不再渲染右侧“重点词汇”列表；
 * 任意单词收藏改由 WordPopover + /vocabulary/lookup|collect 完成。
 * 文件保留作为 V1 恢复自动提取时的入口占位，当前不引入任何数据请求。
 */
defineProps({
  paperId: { type: String, default: '' },
  vocabularyStatus: { type: String, default: 'not_started' },
  blocks: { type: Array, default: () => [] },
})
</script>

<template>
  <div class="study-panel study-panel--disabled">
    <p class="study-disabled-title">重点词汇列表已停用</p>
    <p class="study-disabled-desc">
      当前版本不自动提取词汇。在正文中双击（或选中）任意英文单词，即可加入个人词库。
    </p>
  </div>
</template>

<style scoped>
.study-panel--disabled {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  padding: var(--space-4);
  color: var(--color-text-tertiary);
  font-size: var(--font-size-xs);
  line-height: 1.6;
}

.study-disabled-title {
  font-weight: var(--font-weight-semibold);
  color: var(--color-text-secondary);
}
</style>

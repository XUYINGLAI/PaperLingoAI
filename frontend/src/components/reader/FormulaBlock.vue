<script setup>
/**
 * 公式块：原文等宽展示，标注“公式（不翻译）”，绝不进入翻译状态。
 * 不引入 KaTeX（契约 0.2）；提供原 PDF 页码入口作为回退。
 */
defineProps({
  block: { type: Object, required: true },
})

const emit = defineEmits(['open-pdf'])
</script>

<template>
  <div class="formula-block">
    <div class="block-tag-row">
      <span class="block-tag">公式（不翻译）</span>
      <button
        v-if="block.page_number"
        type="button"
        class="link-button block-page-link"
        @click="emit('open-pdf', { page: block.page_number, url: '' })"
      >
        查看原 PDF 第 {{ block.page_number }} 页
      </button>
    </div>
    <div class="formula-body">
      <pre class="formula-pre">{{ block.original_text }}</pre>
    </div>
  </div>
</template>

<style scoped>
.formula-block {
  margin: var(--space-4) 0 var(--space-5);
}

.block-tag-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  margin-bottom: var(--space-1-5);
}

.block-tag {
  display: inline-flex;
  align-items: center;
  padding: 0 var(--space-2);
  height: 20px;
  border-radius: var(--radius-sm);
  background: var(--color-bg-sunken);
  color: var(--color-text-tertiary);
  font-size: var(--font-size-2xs);
}

.block-page-link {
  font-size: var(--font-size-2xs);
}

.formula-body {
  overflow-x: auto;
  padding: var(--space-3) var(--space-4);
  border-left: 3px solid var(--color-border-default);
  background: var(--color-bg-subtle);
  border-radius: var(--radius-sm);
}

.formula-pre {
  margin: 0;
  font-family: var(--font-family-mono);
  font-size: calc(var(--reader-size) - 2px);
  line-height: 1.6;
  color: var(--color-text-primary);
  white-space: pre-wrap;
  word-break: break-word;
}
</style>

<script setup>
/**
 * 代码块：等宽原样展示，不翻译。
 */
defineProps({
  block: { type: Object, required: true },
})
</script>

<template>
  <div class="code-block">
    <span class="block-tag">代码（不翻译）</span>
    <pre class="code-pre"><code>{{ block.original_text }}</code></pre>
  </div>
</template>

<style scoped>
.code-block {
  margin: var(--space-4) 0 var(--space-5);
}

.block-tag {
  display: inline-flex;
  align-items: center;
  margin-bottom: var(--space-1-5);
  padding: 0 var(--space-2);
  height: 20px;
  border-radius: var(--radius-sm);
  background: var(--color-bg-sunken);
  color: var(--color-text-tertiary);
  font-size: var(--font-size-2xs);
}

.code-pre {
  margin: 0;
  padding: var(--space-4);
  overflow-x: auto;
  background: var(--color-bg-sunken);
  border-radius: var(--radius-sm);
  font-size: var(--font-size-code);
  line-height: 1.6;
  white-space: pre;
}

.code-pre code {
  font-family: var(--font-family-mono);
  color: var(--color-text-primary);
}
</style>

<script setup>
import { computed } from 'vue'

/**
 * 参考文献块（CR-002）：整段英文原文展示，不翻译。
 * - 后端正常只返回一个 reference 块，整段只显示一次“参考文献（不翻译）”；
 * - 兼容旧数据/多个连续 reference 块：由父级对后续块传 showTag=false，
 *   保证同一参考段视觉标识只出现一次；
 * - 条目按原文换行逐行渲染，用悬挂缩进呈现条目层次，
 *   顺序、空行与空白都以 pre-wrap 保留。
 */
const props = defineProps({
  block: { type: Object, required: true },
  /** 是否显示“参考文献（不翻译）”标识（连续 reference 块的后续块传 false） */
  showTag: { type: Boolean, default: true },
})

/** 按换行拆行；每行单独渲染，才能对每条参考文献应用悬挂缩进 */
const lines = computed(() => {
  const text = props.block.original_text || ''
  return text.split('\n')
})
</script>

<template>
  <div class="reference-block">
    <span v-if="showTag" class="block-tag">参考文献（不翻译）</span>
    <div class="reference-text" lang="en">
      <span
        v-for="(line, index) in lines"
        :key="index"
        class="reference-line"
        :class="{ 'reference-line--blank': !line.trim() }"
      >{{ line }}</span>
    </div>
  </div>
</template>

<style scoped>
.reference-block {
  margin: var(--space-4) 0 var(--space-4);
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

.reference-text {
  /*
   * 整段容器不使用逐块碎片：所有条目都在同一个 reference 块内。
   * 行内保留换行与连续空格；悬挂缩进让续行对齐到条目正文之后。
   */
  white-space: pre-wrap;
  font-family: var(--reader-font-en);
  font-size: var(--font-size-sm);
  line-height: 1.7;
  color: var(--color-text-secondary);
  overflow-wrap: break-word;
}

.reference-line {
  display: block;
  white-space: pre-wrap;
  padding-left: 1.6em;
  text-indent: -1.6em;
}

/* 参考段内部的空行：保留段落间距，但不额外放大 */
.reference-line--blank {
  min-height: 0.9em;
}
</style>

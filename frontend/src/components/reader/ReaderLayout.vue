<script setup>
import { ref } from 'vue'

/**
 * 阅读页布局与响应式抽屉：
 * - ≥1024px：左目录 / 中正文两栏；CR-006 起不再渲染右侧学习栏；
 * - 768–1023px：目录为覆盖式抽屉；
 * - <768px：单栏 + 抽屉。
 * 工具栏通过插槽置于顶部；正文主滚动容器为 .reader-main。
 */
defineProps({
  outlineOpen: { type: Boolean, default: false },
  studyOpen: { type: Boolean, default: false },
  /** CR-006：右侧学习栏已移除；保留开关便于 V1 恢复 */
  showStudy: { type: Boolean, default: false },
})

const emit = defineEmits(['update:outlineOpen', 'update:studyOpen'])

const mainEl = ref(null)
const outlineEl = ref(null)

defineExpose({ mainEl, outlineEl })

function closeDrawers() {
  emit('update:outlineOpen', false)
  emit('update:studyOpen', false)
}
</script>

<template>
  <div class="reader-shell">
    <slot name="toolbar" />

    <div class="reader-body">
      <aside
        ref="outlineEl"
        class="reader-outline"
        :class="{ 'is-drawer-open': outlineOpen }"
        aria-label="论文目录栏"
      >
        <slot name="outline" />
      </aside>

      <main id="reader-main" ref="mainEl" class="reader-main" tabindex="-1">
        <slot />
      </main>

      <aside
        v-if="showStudy"
        id="reader-study"
        class="reader-study"
        :class="{ 'is-drawer-open': studyOpen }"
        aria-label="学习栏"
      >
        <slot name="study" />
      </aside>

      <div
        v-if="outlineOpen || (showStudy && studyOpen)"
        class="reader-drawer-mask"
        @click="closeDrawers"
      />
    </div>
  </div>
</template>

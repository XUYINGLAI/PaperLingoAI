<script setup>
import { computed } from 'vue'
import BilingualBlock from './BilingualBlock.vue'
import CaptionBlock from './CaptionBlock.vue'
import FigureBlock from './FigureBlock.vue'
import TableBlock from './TableBlock.vue'
import FormulaBlock from './FormulaBlock.vue'
import CodeBlock from './CodeBlock.vue'
import ReferenceBlock from './ReferenceBlock.vue'

/**
 * 按 block_type 分发块组件。
 * 未知类型按段落样式回退显示原文（标记“未识别内容类型”），不得丢弃内容。
 */
const props = defineProps({
  block: { type: Object, required: true },
  mode: { type: String, default: 'bilingual' },
  layout: { type: String, default: 'stacked' },
  paperFileUrl: { type: String, default: '' },
  /** CR-002：连续 reference 块的后续块不再重复显示“参考文献（不翻译）” */
  hideReferenceTag: { type: Boolean, default: false },
  /** CR-003：图注块已在正文流中渲染时为 true，FigureBlock 不再重复图注 */
  captionBlockRendered: { type: Boolean, default: false },
})

const emit = defineEmits(['term-click', 'retry-block', 'open-pdf'])

const KNOWN_TEXT_TYPES = ['heading', 'paragraph', 'list', 'footnote']

const textVariant = computed(() => {
  if (props.block.block_type === 'heading') return 'heading'
  if (props.block.block_type === 'list') return 'list'
  if (props.block.block_type === 'footnote') return 'footnote'
  return 'paragraph'
})

const isKnown = computed(() =>
  [
    'heading',
    'paragraph',
    'figure',
    'caption',
    'table',
    'formula',
    'code',
    'citation',
    'reference',
    'list',
    'footnote',
  ].includes(props.block.block_type)
)
</script>

<template>
  <div class="block-renderer">
    <FigureBlock
      v-if="block.block_type === 'figure'"
      :block="block"
      :paper-file-url="paperFileUrl"
      :caption-block-rendered="captionBlockRendered"
      @open-pdf="emit('open-pdf', $event)"
    />

    <CaptionBlock
      v-else-if="block.block_type === 'caption'"
      :block="block"
      :mode="mode"
      @term-click="emit('term-click', $event)"
      @retry-block="emit('retry-block', $event)"
    />

    <TableBlock
      v-else-if="block.block_type === 'table'"
      :block="block"
      :paper-file-url="paperFileUrl"
      @open-pdf="emit('open-pdf', $event)"
    />

    <FormulaBlock
      v-else-if="block.block_type === 'formula'"
      :block="block"
      @open-pdf="emit('open-pdf', $event)"
    />

    <CodeBlock v-else-if="block.block_type === 'code'" :block="block" />

    <ReferenceBlock
      v-else-if="block.block_type === 'reference'"
      :block="block"
      :show-tag="!hideReferenceTag"
    />

    <BilingualBlock
      v-else-if="block.block_type === 'citation'"
      :block="block"
      :mode="mode"
      layout="stacked"
      variant="paragraph"
      notranslate
      notranslate-label="引用（不翻译）"
      @term-click="emit('term-click', $event)"
    />

    <BilingualBlock
      v-else-if="KNOWN_TEXT_TYPES.includes(block.block_type)"
      :block="block"
      :mode="mode"
      :layout="layout"
      :variant="textVariant"
      @term-click="emit('term-click', $event)"
      @retry-block="emit('retry-block', $event)"
    />

    <!-- 未知类型：按段落回退，只读原文，不伪造翻译 -->
    <BilingualBlock
      v-else
      :block="block"
      :mode="mode"
      layout="stacked"
      variant="paragraph"
      notranslate
      :notranslate-label="isKnown ? '' : '未识别内容类型'"
      @term-click="emit('term-click', $event)"
    />
  </div>
</template>

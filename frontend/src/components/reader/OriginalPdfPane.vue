<script setup>
/**
 * 原始 PDF 打开逻辑封装（契约 0.2：不引入 PDF.js）。
 * 使用浏览器内置 PDF 查看器，在新标签打开后端签名 file_url 并定位到 #page=N。
 * 也可通过 ref 调用 open()，供工具栏/回退入口复用。
 */
import { computed } from 'vue'

const props = defineProps({
  fileUrl: { type: String, default: '' },
  pageNumber: { type: Number, default: null },
  label: { type: String, default: '打开原 PDF' },
  /** 按钮尺寸：default / sm */
  size: { type: String, default: 'sm' },
})

const emit = defineEmits(['opened'])

const disabled = computed(() => !props.fileUrl)

/** 打开原文件；返回是否成功发起打开 */
function open() {
  if (!props.fileUrl) return false
  const url = props.pageNumber
    ? `${props.fileUrl}#page=${props.pageNumber}`
    : props.fileUrl
  window.open(url, '_blank', 'noopener')
  emit('opened')
  return true
}

defineExpose({ open })
</script>

<template>
  <button
    type="button"
    class="btn btn-secondary"
    :class="size === 'sm' ? 'btn-sm' : ''"
    :disabled="disabled"
    :title="pageNumber ? `按当前块页码第 ${pageNumber} 页打开原始 PDF` : '打开原始 PDF'"
    @click="open"
  >
    {{ label }}
  </button>
</template>

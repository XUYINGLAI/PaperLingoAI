<script setup>
import { computed, ref } from 'vue'
import { formatFileSize } from '../../utils/format.js'

/**
 * 拖拽 / 点击选择 PDF、DOCX 文件。
 * 前端只做友好校验（扩展名、大小）；真实格式与页数校验以后端为准。
 */
const props = defineProps({
  maxPdfMb: { type: Number, default: 50 },
  maxDocxMb: { type: Number, default: 20 },
  disabled: { type: Boolean, default: false },
  /** 已选择的文件（父组件展示用） */
  selectedFile: { type: Object, default: null },
})

const emit = defineEmits(['file', 'invalid'])

const inputRef = ref(null)
const dragActive = ref(false)
const error = ref('')
// Q3：一次只能导入一篇论文；多选/多文件拖拽时提示并只取第一个
const multiNotice = ref('')
const MULTI_FILE_NOTICE = '一次只能导入一篇论文'

const limitsText = computed(
  () => `支持 PDF（≤ ${props.maxPdfMb} MB）与 DOCX（≤ ${props.maxDocxMb} MB），单文件`
)

function openPicker() {
  if (props.disabled) return
  inputRef.value?.click()
}

function validate(file) {
  const ext = (file.name.split('.').pop() || '').toLowerCase()
  if (!['pdf', 'docx'].includes(ext)) {
    return '仅支持 PDF 或 DOCX 文件，请更换文件后重试。'
  }
  const maxMb = ext === 'pdf' ? props.maxPdfMb : props.maxDocxMb
  if (file.size > maxMb * 1024 * 1024) {
    return `文件大小为 ${formatFileSize(file.size)}，超过 ${ext.toUpperCase()} 的 ${maxMb} MB 上限，请压缩或拆分后再上传。`
  }
  if (file.size === 0) {
    return '文件是空的，请选择有效文件。'
  }
  return ''
}

function handleFile(file) {
  if (!file || props.disabled) return
  const message = validate(file)
  if (message) {
    error.value = message
    emit('invalid', message)
    return
  }
  error.value = ''
  emit('file', file)
}

function onInputChange(event) {
  const files = event.target.files
  multiNotice.value = files && files.length > 1 ? MULTI_FILE_NOTICE : ''
  const file = files?.[0]
  handleFile(file)
  // 允许重复选择同一文件
  event.target.value = ''
}

function onDrop(event) {
  dragActive.value = false
  if (props.disabled) return
  const files = event.dataTransfer?.files
  multiNotice.value = files && files.length > 1 ? MULTI_FILE_NOTICE : ''
  const file = files?.[0]
  handleFile(file)
}

function onDragOver(event) {
  if (props.disabled) return
  event.preventDefault()
  dragActive.value = true
}

function onDragLeave() {
  dragActive.value = false
}

function onKeydown(event) {
  if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault()
    openPicker()
  }
}
</script>

<template>
  <div>
    <div
      class="dropzone"
      :class="{ 'is-drag': dragActive, 'is-disabled': disabled }"
      role="button"
      tabindex="0"
      aria-label="选择或拖拽 PDF、DOCX 文件"
      @click="openPicker"
      @keydown="onKeydown"
      @dragover="onDragOver"
      @dragleave="onDragLeave"
      @drop.prevent="onDrop"
    >
      <span class="dropzone-icon" aria-hidden="true">⇪</span>
      <p class="dropzone-title">拖拽文件到此处，或点击选择文件</p>
      <p class="dropzone-hint">{{ limitsText }}</p>
      <p v-if="selectedFile" class="dropzone-selected">
        已选择：<strong>{{ selectedFile.name }}</strong>
        （{{ formatFileSize(selectedFile.size) }}）
      </p>
      <input
        ref="inputRef"
        class="visually-hidden"
        type="file"
        accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        :disabled="disabled"
        @change="onInputChange"
      />
    </div>
    <p v-if="error" class="field-error" role="alert">{{ error }}</p>
    <p v-else-if="multiNotice" class="dropzone-notice" role="status">{{ multiNotice }}</p>
  </div>
</template>

<style scoped>
.dropzone {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: var(--space-2);
  min-height: 200px;
  padding: var(--space-8) var(--space-5);
  border: 2px dashed var(--color-border-default);
  border-radius: var(--radius-lg);
  background: var(--color-bg-subtle);
  text-align: center;
  cursor: pointer;
  transition: border-color var(--duration-fast) var(--easing-standard),
    background var(--duration-fast) var(--easing-standard);
}

.dropzone:hover,
.dropzone.is-drag {
  border-color: var(--color-primary);
  background: var(--color-primary-subtle);
}

.dropzone.is-disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.dropzone-icon {
  font-size: var(--font-size-3xl);
  color: var(--color-primary);
  line-height: 1;
}

.dropzone-title {
  font-size: var(--font-size-md);
  font-weight: var(--font-weight-medium);
  color: var(--color-text-primary);
}

.dropzone-hint {
  font-size: var(--font-size-xs);
  color: var(--color-text-tertiary);
}

.dropzone-selected {
  margin-top: var(--space-2);
  padding: var(--space-1-5) var(--space-3);
  border-radius: var(--radius-md);
  background: var(--color-bg-surface);
  border: 1px solid var(--color-border-subtle);
  font-size: var(--font-size-xs);
  color: var(--color-text-secondary);
}

.dropzone-notice {
  margin-top: var(--space-2);
  font-size: var(--font-size-xs);
  color: var(--color-warning);
}
</style>

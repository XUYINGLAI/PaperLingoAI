<script setup>
import { computed } from 'vue'
import { displayStatusLabel } from '../../utils/format.js'

/**
 * 论文/任务状态胶囊：文字 + 颜色双重表达（不只靠颜色）。
 * status 可传 display_status，也可传 job/block 状态。
 */
const props = defineProps({
  status: { type: String, default: '' },
  /** 覆盖显示文案（如“翻译中 62%”“部分段落失败（3）”） */
  label: { type: String, default: '' },
  /** 覆盖颜色语义：info/success/warning/danger/neutral/learning */
  tone: { type: String, default: '' },
})

const TONE_BY_STATUS = {
  importing: 'info',
  parsing: 'info',
  translating: 'info',
  vocabulary: 'info',
  queued: 'info',
  running: 'info',
  ready: 'success',
  succeeded: 'success',
  partial: 'warning',
  failed: 'danger',
  canceled: 'neutral',
  skipped: 'neutral',
  not_started: 'neutral',
}

const tone = computed(() => props.tone || TONE_BY_STATUS[props.status] || 'neutral')
const text = computed(() => props.label || displayStatusLabel(props.status))
</script>

<template>
  <span class="chip" :class="`chip--${tone}`">{{ text }}</span>
</template>

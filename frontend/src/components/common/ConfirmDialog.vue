<script setup>
import { watch, nextTick, ref, onBeforeUnmount } from 'vue'
import { lockBodyScroll, unlockBodyScroll } from '../../stores/app.js'

/**
 * 通用确认对话框：删除/整篇重译/退出复习等二次确认。
 * - Esc 或点击遮罩取消；
 * - 打开时默认焦点在“取消”（危险操作防误触）；
 * - 打开时锁定背景滚动。
 */
const props = defineProps({
  open: { type: Boolean, default: false },
  title: { type: String, default: '请确认' },
  confirmText: { type: String, default: '确认' },
  cancelText: { type: String, default: '取消' },
  /** 危险操作：确认按钮用危险色 */
  danger: { type: Boolean, default: false },
  /** 提交中禁用按钮 */
  busy: { type: Boolean, default: false },
})

const emit = defineEmits(['update:open', 'confirm', 'cancel'])

const cancelBtn = ref(null)
let locked = false

function close() {
  if (props.busy) return
  emit('update:open', false)
  emit('cancel')
}

function confirm() {
  if (props.busy) return
  emit('confirm')
}

function handleKeydown(event) {
  if (event.key === 'Escape') {
    event.preventDefault()
    close()
  }
}

watch(
  () => props.open,
  (open) => {
    if (open) {
      if (!locked) {
        lockBodyScroll()
        locked = true
      }
      document.addEventListener('keydown', handleKeydown)
      nextTick(() => cancelBtn.value?.focus())
    } else {
      if (locked) {
        unlockBodyScroll()
        locked = false
      }
      document.removeEventListener('keydown', handleKeydown)
    }
  }
)

onBeforeUnmount(() => {
  if (locked) unlockBodyScroll()
  document.removeEventListener('keydown', handleKeydown)
})
</script>

<template>
  <Teleport to="body">
    <Transition name="dialog">
      <div v-if="open" class="dialog-mask" @click.self="close">
        <div
          class="dialog"
          role="alertdialog"
          aria-modal="true"
          :aria-label="title"
        >
          <h2 class="dialog-title">{{ title }}</h2>
          <div class="dialog-body">
            <slot />
          </div>
          <div class="dialog-actions">
            <button
              ref="cancelBtn"
              type="button"
              class="btn btn-secondary"
              :disabled="busy"
              @click="close"
            >
              {{ cancelText }}
            </button>
            <button
              type="button"
              class="btn"
              :class="danger ? 'btn-danger' : 'btn-primary'"
              :disabled="busy"
              @click="confirm"
            >
              {{ busy ? '处理中…' : confirmText }}
            </button>
          </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.dialog-enter-active,
.dialog-leave-active {
  transition: opacity var(--duration-slow) var(--easing-standard);
}

.dialog-enter-active .dialog,
.dialog-leave-active .dialog {
  transition: transform var(--duration-slow) var(--easing-standard);
}

.dialog-enter-from,
.dialog-leave-to {
  opacity: 0;
}

.dialog-enter-from .dialog,
.dialog-leave-to .dialog {
  transform: translateY(12px);
}
</style>

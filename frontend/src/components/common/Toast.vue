<script setup>
import { app, dismissToast } from '../../stores/app.js'

/**
 * 全局轻提示：3 秒自动消失（由 store 控制计时）。
 * 消息为必读内容时，页面还应保留行内错误（Toast 不承载唯一信息）。
 */
</script>

<template>
  <Teleport to="body">
    <TransitionGroup name="toast" tag="div" class="toast-stack" aria-live="polite">
      <button
        v-for="toast in app.toasts"
        :key="toast.id"
        type="button"
        class="toast"
        :class="`toast--${toast.type}`"
        @click="dismissToast(toast.id)"
      >
        {{ toast.message }}
      </button>
    </TransitionGroup>
  </Teleport>
</template>

<style scoped>
.toast-enter-active,
.toast-leave-active {
  transition: opacity var(--duration-base) var(--easing-standard),
    transform var(--duration-base) var(--easing-standard);
}

.toast-enter-from,
.toast-leave-to {
  opacity: 0;
  transform: translateY(8px);
}

.toast {
  text-align: left;
}
</style>

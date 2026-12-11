<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { lockBodyScroll, unlockBodyScroll } from '../../stores/app.js'

/**
 * 修改论文名称弹窗（CR-001）。
 * - 打开时预填 display_title || title，输入框自动聚焦；
 * - 前端校验与后端一致：去首尾空白后 1–200 字符，禁止纯空白与控制字符；
 * - 保存中禁用关闭与按钮；保存失败由父组件传回中文错误，弹窗不关闭；
 * - Esc / 取消只关闭弹窗，不发请求、不改原名。
 */
const props = defineProps({
  open: { type: Boolean, default: false },
  /** 当前论文（PaperSummary）：用于预填显示名 */
  paper: { type: Object, default: null },
  /** 父组件保存中：禁用按钮与所有关闭入口 */
  saving: { type: Boolean, default: false },
  /** 父组件保存失败的中文错误文案 */
  error: { type: String, default: '' },
})

const emit = defineEmits(['update:open', 'save'])

const inputRef = ref(null)
const value = ref('')
let locked = false

const CONTROL_CHARS_RE = /[\u0000-\u001F\u007F-\u009F]/

/** 按 Unicode 码点计数，和后端 Python len 口径一致（emoji 计 1 个字符） */
function charCount(text) {
  return Array.from(text).length
}

const trimmed = computed(() => value.value.trim())

/** 本地校验错误；空串表示合法 */
const validationError = computed(() => {
  if (CONTROL_CHARS_RE.test(value.value)) {
    return '论文名称不能包含控制字符，请删除后重试。'
  }
  if (!trimmed.value) return '请输入论文名称。'
  if (charCount(trimmed.value) > 200) return '论文名称不能超过 200 个字符。'
  return ''
})

const canSave = computed(
  () => !props.saving && !validationError.value && trimmed.value.length > 0
)

function close() {
  if (props.saving) return
  emit('update:open', false)
}

function submit() {
  if (!canSave.value) return
  emit('save', trimmed.value)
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
      value.value = props.paper?.display_title || props.paper?.title || ''
      if (!locked) {
        lockBodyScroll()
        locked = true
      }
      document.addEventListener('keydown', handleKeydown)
      // 自动聚焦并选中全部文本，方便直接覆盖输入
      nextTick(() => {
        inputRef.value?.focus()
        inputRef.value?.select?.()
      })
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
  document.removeEventListener('keydown', handleKeydown)
  if (locked) {
    unlockBodyScroll()
    locked = false
  }
})
</script>

<template>
  <Teleport to="body">
    <Transition name="rename-dialog">
      <div v-if="open" class="rename-mask" @click.self="close">
        <div
          class="rename-dialog"
          role="dialog"
          aria-modal="true"
          aria-labelledby="rename-dialog-title"
        >
          <h2 id="rename-dialog-title" class="rename-title">修改论文名称</h2>
          <p class="rename-desc">
            名称只用于列表、阅读页和词库来源展示，不会修改论文原文或解析结果。
          </p>

          <form class="rename-form" @submit.prevent="submit">
            <label class="rename-label" for="rename-paper-input">论文名称</label>
            <input
              id="rename-paper-input"
              ref="inputRef"
              v-model="value"
              class="input"
              type="text"
              autocomplete="off"
              :disabled="saving"
              :aria-invalid="validationError ? 'true' : 'false'"
              aria-describedby="rename-paper-hint"
            />
            <p id="rename-paper-hint" class="rename-hint">
              1–200 个字符；仅首尾空格会被自动去除。
            </p>

            <p v-if="validationError" class="field-error" role="alert">
              {{ validationError }}
            </p>
            <p v-else-if="error" class="field-error" role="alert">{{ error }}</p>

            <div class="rename-actions">
              <button
                type="button"
                class="btn btn-secondary"
                :disabled="saving"
                @click="close"
              >
                取消
              </button>
              <button
                type="submit"
                class="btn btn-primary"
                :disabled="!canSave"
              >
                {{ saving ? '保存中…' : '保存' }}
              </button>
            </div>
          </form>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.rename-mask {
  position: fixed;
  inset: 0;
  z-index: var(--z-modal);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: var(--space-5);
  background: var(--color-overlay);
}

.rename-dialog {
  width: min(460px, 100%);
  padding: var(--space-5);
  border-radius: var(--radius-lg);
  background: var(--color-bg-raised);
  box-shadow: var(--shadow-lg);
}

.rename-title {
  font-size: var(--font-size-md);
  font-weight: var(--font-weight-semibold);
}

.rename-desc {
  margin-top: var(--space-1);
  font-size: var(--font-size-xs);
  color: var(--color-text-tertiary);
  line-height: 1.6;
}

.rename-form {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  margin-top: var(--space-4);
}

.rename-label {
  font-size: var(--font-size-xs);
  font-weight: var(--font-weight-medium);
  color: var(--color-text-secondary);
}

.rename-hint {
  font-size: var(--font-size-2xs);
  color: var(--color-text-tertiary);
}

.rename-actions {
  display: flex;
  justify-content: flex-end;
  gap: var(--space-2);
  margin-top: var(--space-3);
}

.rename-dialog-enter-active,
.rename-dialog-leave-active {
  transition: opacity var(--duration-slow) var(--easing-standard);
}

.rename-dialog-enter-from,
.rename-dialog-leave-to {
  opacity: 0;
}
</style>

<script setup>
import { ref, watch } from 'vue'

/**
 * 论文在线地址输入。
 * 前端只做基础格式校验；URL 协议/私网/端口等安全校验以后端为准。
 */
const props = defineProps({
  prefill: { type: String, default: '' },
  busy: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
})

const emit = defineEmits(['submit'])

const url = ref(props.prefill || '')
const error = ref('')

watch(
  () => props.prefill,
  (value) => {
    if (value) url.value = value
  }
)

function validate(value) {
  const text = value.trim()
  if (!text) return '请输入论文地址。'
  let parsed
  try {
    parsed = new URL(text)
  } catch {
    return '地址格式不正确，请粘贴完整的 http/https 链接。'
  }
  if (!['http:', 'https:'].includes(parsed.protocol)) {
    return '仅支持 http 或 https 地址。'
  }
  return ''
}

function submit() {
  if (props.busy || props.disabled) return
  const message = validate(url.value)
  if (message) {
    error.value = message
    return
  }
  error.value = ''
  emit('submit', url.value.trim())
}
</script>

<template>
  <div class="url-form">
    <label class="field-label" for="paper-url-input">论文地址</label>
    <div class="url-form-row">
      <input
        id="paper-url-input"
        v-model="url"
        class="input"
        type="url"
        inputmode="url"
        placeholder="https://arxiv.org/pdf/1706.03762"
        :disabled="busy || disabled"
        @keydown.enter.prevent="submit"
      />
      <button
        type="button"
        class="btn btn-primary"
        :disabled="busy || disabled"
        @click="submit"
      >
        <span v-if="busy" class="spinner" aria-hidden="true" />
        {{ busy ? '正在获取…' : '获取论文' }}
      </button>
    </div>
    <p v-if="error" class="field-error" role="alert">{{ error }}</p>
    <p class="field-hint">
      支持 arXiv 论文页或公开可下载的 PDF/DOCX 链接；需要登录或付费的地址不会被绕过。
    </p>
  </div>
</template>

<style scoped>
.url-form {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

.url-form-row {
  display: flex;
  gap: var(--space-2);
}

.url-form-row .input {
  flex: 1;
  min-width: 0;
}

@media (max-width: 480px) {
  .url-form-row {
    flex-direction: column;
  }
}
</style>

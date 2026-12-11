<script setup>
import { computed, ref } from 'vue'

/**
 * 本地演示奶龙图（仅 local-only）。
 * - 根节点仍是 <img>，外部 class/宽高/CSS 结构不变；
 * - PNG 加载失败 → 回退原创 SVG；SVG 也失败 → 不渲染，避免破图；
 * - 纯装饰：alt=""、aria-hidden、pointer-events:none 由使用方 CSS 保证。
 */
const props = defineProps({
  /** 01–06 */
  name: { type: String, required: true },
  fallback: { type: String, default: '/brand/mascot-hello.svg' },
  width: { type: Number, default: null },
  height: { type: Number, default: null },
  lazy: { type: Boolean, default: true },
})

const useFallback = ref(false)
const failed = ref(false)

const src = computed(() =>
  useFallback.value
    ? props.fallback
    : `/brand/local-nailong/nailong-${props.name}.png`
)

function onError() {
  if (!useFallback.value) {
    useFallback.value = true
    return
  }
  failed.value = true
}
</script>

<template>
  <img
    v-if="!failed"
    class="local-nailong"
    :src="src"
    :width="width || undefined"
    :height="height || undefined"
    alt=""
    aria-hidden="true"
    draggable="false"
    decoding="async"
    :loading="lazy ? 'lazy' : 'eager'"
    @error="onError"
  />
</template>

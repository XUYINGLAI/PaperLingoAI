<script setup>
import { computed } from 'vue'

/**
 * 奶龙装饰唯一入口（架构约束：aria-hidden、pointer-events:none、
 * 层级低于内容、≤767px 由使用方隐藏或缩小）。
 *
 * - 素材统一走 frontend/public/brand/（UI 设计 §7.2，本地静态、无外链请求）；
 * - 只给 width/height 属性防 CLS，实际显示尺寸由使用方 scoped CSS 按断点控制；
 * - 纯装饰：alt=""、aria-hidden、不进 Tab 顺序、不响应鼠标。
 */
const props = defineProps({
  /** hello | peek | read | cheer | sad | head */
  variant: { type: String, default: 'hello' },
  /** 仅用于 width/height 属性（防 CLS），显示尺寸由外部 CSS 控制 */
  size: { type: Number, default: 96 },
  lazy: { type: Boolean, default: true },
})

const SOURCES = {
  hello: '/brand/mascot-hello.svg',
  peek: '/brand/mascot-peek.svg',
  read: '/brand/mascot-read.svg',
  cheer: '/brand/mascot-cheer.svg',
  sad: '/brand/mascot-sad.svg',
  head: '/brand/mascot-head.svg',
}

const src = computed(() => SOURCES[props.variant] || SOURCES.hello)
</script>

<template>
  <img
    class="mascot"
    :class="`mascot--${variant}`"
    :src="src"
    :width="size"
    :height="size"
    alt=""
    aria-hidden="true"
    draggable="false"
    decoding="async"
    :loading="lazy ? 'lazy' : 'eager'"
  />
</template>

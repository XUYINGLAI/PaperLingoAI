<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'

/**
 * 图片块：
 * - block.figure 存在且 url 有效时渲染原图（宽高/aspect-ratio 固定，不裁剪、不修改像素）；
 * - 图片加载失败或 extraction_status=unavailable 时显示占位 +
 *   “查看原 PDF 第 N 页”入口；
 * - 图片块自身不渲染图注（图注由 caption 块按 order_index 输出，避免重复）；
 * - 点击图片打开简易灯箱（Esc / 点击遮罩关闭）。
 */
const props = defineProps({
  block: { type: Object, required: true },
  paperFileUrl: { type: String, default: '' },
  /**
   * 图注块（caption_block_id 对应的块）是否已出现在正文流中。
   * 已出现时图注由 CaptionBlock 按 order_index 渲染，这里不重复；
   * 未出现时用 figure.caption_* 兜底，保证“原图 → 原文图注 → 译文图注”不丢。
   */
  captionBlockRendered: { type: Boolean, default: false },
})

const emit = defineEmits(['open-pdf'])

const imageFailed = ref(false)
const lightboxOpen = ref(false)

const figure = computed(() => props.block.figure || null)
const extractionStatus = computed(() => figure.value?.extraction_status || 'unavailable')
const isUnavailable = computed(
  () => extractionStatus.value === 'unavailable' || !figure.value?.url
)
const pageNumber = computed(
  () => figure.value?.page_number ?? props.block.page_number ?? null
)

const imageUrl = computed(() => figure.value?.url || '')
const widthPx = computed(() => Number(figure.value?.width) || null)
const heightPx = computed(() => Number(figure.value?.height) || null)

const aspectRatio = computed(() => {
  if (widthPx.value && heightPx.value) return `${widthPx.value} / ${heightPx.value}`
  return undefined
})

const altText = computed(() => {
  const caption = figure.value?.caption_original
  if (caption) return caption.slice(0, 120)
  if (figure.value?.fig_label) {
    return `${figure.value.fig_label}，来自论文第 ${pageNumber.value ?? '?'} 页`
  }
  return pageNumber.value
    ? `论文插图，来自第 ${pageNumber.value} 页`
    : '论文插图'
})

const showImage = computed(() => !isUnavailable.value && !imageFailed.value)

/** 图注块存在且已渲染时，FigureBlock 不再输出图注，避免重复 */
const showInlineCaption = computed(() => {
  const figureValue = figure.value
  if (!figureValue) return false
  const hasCaptionText = Boolean(
    figureValue.caption_original || figureValue.caption_translated
  )
  if (!hasCaptionText) return false
  return !(figureValue.caption_block_id && props.captionBlockRendered)
})

const captionOriginal = computed(() => figure.value?.caption_original || '')
const captionTranslated = computed(() => figure.value?.caption_translated || '')

// 图片 URL 变化（如签名 URL 刷新）时允许重新尝试加载
watch(
  () => imageUrl.value,
  () => {
    imageFailed.value = false
  }
)

function openPdf() {
  emit('open-pdf', {
    page: pageNumber.value,
    url: figure.value?.fallback?.pdf_url || props.paperFileUrl || '',
  })
}

function openLightbox() {
  if (!showImage.value) return
  lightboxOpen.value = true
  document.addEventListener('keydown', handleKeydown)
}

function closeLightbox() {
  lightboxOpen.value = false
  document.removeEventListener('keydown', handleKeydown)
}

function handleKeydown(event) {
  if (event.key === 'Escape') {
    event.stopPropagation()
    closeLightbox()
  }
}

watch(lightboxOpen, (open) => {
  if (!open) document.removeEventListener('keydown', handleKeydown)
})

onBeforeUnmount(() => {
  document.removeEventListener('keydown', handleKeydown)
})
</script>

<template>
  <figure class="figure-block">
    <template v-if="showImage">
      <button
        type="button"
        class="figure-image-btn"
        :aria-label="`放大查看图片：${altText}`"
        @click="openLightbox"
      >
        <img
          class="figure-image"
          :src="imageUrl"
          :alt="altText"
          :width="widthPx || undefined"
          :height="heightPx || undefined"
          :style="aspectRatio ? { aspectRatio } : undefined"
          loading="lazy"
          decoding="async"
          @error="imageFailed = true"
        />
      </button>
    </template>

    <div v-else-if="imageFailed" class="figure-placeholder">
      <span class="figure-placeholder-icon" aria-hidden="true">▧</span>
      <p class="figure-placeholder-title">图片加载失败</p>
      <p class="figure-placeholder-desc">
        原始论文中此处有图片，但当前无法显示，可查看原 PDF 对应页。
      </p>
      <button type="button" class="btn btn-secondary btn-sm" @click="openPdf">
        查看原 PDF 第 {{ pageNumber ?? '?' }} 页
      </button>
    </div>

    <div v-else class="figure-placeholder">
      <span class="figure-placeholder-icon" aria-hidden="true">▧</span>
      <p class="figure-placeholder-title">图片提取失败</p>
      <p class="figure-placeholder-desc">
        原始论文中此处有图片，系统未能提取。图片内容不会被修改或替代。
      </p>
      <button
        v-if="pageNumber || figure?.fallback?.pdf_url"
        type="button"
        class="btn btn-secondary btn-sm"
        @click="openPdf"
      >
        查看原 PDF 第 {{ pageNumber ?? '?' }} 页
      </button>
    </div>

    <!-- CR-003：图注块缺失时的兜底，顺序固定“原图 → 原文图注 → 译文图注” -->
    <div v-if="showInlineCaption" class="figure-caption">
      <p v-if="captionOriginal" class="figure-caption-original" lang="en">
        {{ captionOriginal }}
      </p>
      <p v-if="captionTranslated" class="figure-caption-translated" lang="zh-CN">
        {{ captionTranslated }}
      </p>
    </div>

    <figcaption v-if="figure?.fig_label" class="visually-hidden">
      {{ figure.fig_label }}
    </figcaption>

    <Teleport to="body">
      <div
        v-if="lightboxOpen"
        class="figure-lightbox"
        role="dialog"
        aria-modal="true"
        aria-label="图片放大预览"
        @click.self="closeLightbox"
      >
        <button
          type="button"
          class="figure-lightbox-close"
          aria-label="关闭图片预览"
          @click="closeLightbox"
        >
          ✕
        </button>
        <img class="figure-lightbox-img" :src="imageUrl" :alt="altText" />
      </div>
    </Teleport>
  </figure>
</template>

<style scoped>
.figure-block {
  margin: 0 0 var(--reader-paragraph-gap);
}

.figure-image-btn {
  display: block;
  width: 100%;
  padding: 0;
  border: 1px solid var(--color-border-subtle);
  border-radius: var(--reader-figure-radius);
  background: var(--color-bg-surface);
  cursor: zoom-in;
  overflow: hidden;
}

.figure-image {
  display: block;
  max-width: 100%;
  max-height: var(--reader-figure-max-height);
  width: auto;
  height: auto;
  margin: 0 auto;
  object-fit: contain;
}

.figure-caption {
  margin-top: var(--space-2);
  font-size: var(--reader-caption-size);
  line-height: var(--reader-caption-line);
}

.figure-caption-original {
  font-family: var(--reader-font-en);
  color: var(--color-text-secondary);
  white-space: pre-wrap;
}

.figure-caption-translated {
  margin-top: var(--space-1);
  font-family: var(--reader-font-zh);
  color: var(--color-text-secondary);
  white-space: pre-wrap;
}

.figure-placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: var(--space-2);
  min-height: 160px;
  padding: var(--space-5);
  border: 1px dashed var(--color-border-default);
  border-radius: var(--radius-lg);
  background: var(--color-bg-subtle);
  text-align: center;
}

.figure-placeholder-icon {
  font-size: var(--font-size-2xl);
  color: var(--color-text-tertiary);
  line-height: 1;
}

.figure-placeholder-title {
  font-size: var(--font-size-sm);
  font-weight: var(--font-weight-semibold);
  color: var(--color-text-primary);
}

.figure-placeholder-desc {
  max-width: 420px;
  font-size: var(--font-size-xs);
  color: var(--color-text-tertiary);
}

.figure-lightbox {
  position: fixed;
  inset: 0;
  z-index: var(--z-lightbox);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: var(--space-5);
  background: var(--color-overlay-strong);
}

.figure-lightbox-img {
  max-width: 90vw;
  max-height: 85vh;
  object-fit: contain;
  background: var(--color-bg-surface);
  border-radius: var(--radius-sm);
}

.figure-lightbox-close {
  position: fixed;
  top: var(--space-3);
  right: var(--space-3);
  width: 44px;
  height: 44px;
  border-radius: 50%;
  background: var(--color-bg-raised);
  color: var(--color-text-primary);
  font-size: var(--font-size-lg);
  box-shadow: var(--shadow-md);
  cursor: pointer;
}
</style>

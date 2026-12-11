<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import ReviewCard from '../components/review/ReviewCard.vue'
import ProgressBar from '../components/common/ProgressBar.vue'
import EmptyState from '../components/common/EmptyState.vue'
import ErrorState from '../components/common/ErrorState.vue'
import ConfirmDialog from '../components/common/ConfirmDialog.vue'
import LocalNailong from '../components/common/LocalNailong.vue'
import { getReviewQueue, submitReview } from '../api/vocabulary.js'
import { navigate } from '../router.js'
import { showToast } from '../stores/app.js'
import { errorTextOf, reviewResultLabel } from '../utils/format.js'

/**
 * 单词复习：
 * - GET /vocabulary/review 拉取到期队列（最多 100）；
 * - 逐词翻开 → 三档自评 → POST /vocabulary/review → 下一词；
 * - 提交失败停留在当前词，可重试；提交中禁用按钮防重复；
 * - 完成后展示各档数量总结与后续入口。
 */

const loading = ref(true)
const error = ref(null)
const entries = ref([])
const index = ref(0)
const finished = ref(false)
const submitting = ref(false)
const exitDialogOpen = ref(false)

const tally = reactive({ unknown: 0, fuzzy: 0, known: 0 })

const phase = computed(() => {
  if (loading.value) return 'loading'
  if (error.value && !entries.value.length) return 'error'
  if (finished.value) return 'done'
  if (!entries.value.length) return 'empty'
  return 'active'
})

const currentEntry = computed(() => entries.value[index.value] || null)
const total = computed(() => entries.value.length)
const progressPercent = computed(() => {
  if (!total.value) return 0
  if (finished.value) return 100
  return Math.round(((index.value + 1) / total.value) * 100)
})

async function loadQueue() {
  loading.value = true
  error.value = null
  finished.value = false
  index.value = 0
  tally.unknown = 0
  tally.fuzzy = 0
  tally.known = 0
  try {
    const data = await getReviewQueue({ limit: 100 })
    const raw = Array.isArray(data?.items) ? data.items : []
    // 兼容 {vocabulary_entry} 包装与直接返回词条两种形态
    entries.value = raw
      .map((item) => item?.vocabulary_entry || item)
      .filter((item) => item && item.vocabulary_item_id)
  } catch (err) {
    error.value = err
    entries.value = []
  } finally {
    loading.value = false
  }
}

async function handleSubmit(result) {
  if (submitting.value || !currentEntry.value) return
  submitting.value = true
  try {
    await submitReview({
      vocabulary_item_id: currentEntry.value.vocabulary_item_id,
      result,
    })
    tally[result] += 1
    if (index.value + 1 >= entries.value.length) {
      finished.value = true
    } else {
      index.value += 1
    }
  } catch (err) {
    showToast(errorTextOf(err), 'error')
  } finally {
    submitting.value = false
  }
}

function requestExit() {
  if (phase.value === 'active') {
    exitDialogOpen.value = true
  } else {
    navigate('/vocabulary')
  }
}

function confirmExit() {
  exitDialogOpen.value = false
  navigate('/vocabulary')
}

onMounted(loadQueue)

onBeforeUnmount(() => {
  // 无定时器；保留钩子便于未来扩展
})
</script>

<template>
  <div class="page review-page">
    <header class="page-header">
      <div>
        <h1 class="page-title">单词复习</h1>
        <p class="page-subtitle">按到期队列逐词自评：不认识 / 模糊 / 认识，系统会安排下次复习时间。</p>
      </div>
      <div class="page-actions">
        <button
          v-if="phase === 'active' || phase === 'done' || phase === 'empty'"
          type="button"
          class="btn btn-ghost"
          @click="requestExit"
        >
          {{ phase === 'active' ? '退出复习' : '返回我的词库' }}
        </button>
      </div>
    </header>

    <template v-if="phase === 'loading'">
      <div class="card review-loading" aria-hidden="true">
        <div class="skeleton skeleton-line w-40 review-loading-word" />
        <div class="skeleton skeleton-line w-60" />
        <div class="skeleton skeleton-line" />
      </div>
    </template>

    <ErrorState
      v-else-if="phase === 'error'"
      title="复习队列加载失败"
      :message="error"
      @retry="loadQueue"
    />

    <div v-else-if="phase === 'empty'" class="card">
      <EmptyState
        title="今天没有到期单词"
        description="你已复习完到期词汇。可以去词库看看，或继续阅读论文、收藏新的单词。"
        icon="✓"
      >
        <template #actions>
          <a class="btn btn-secondary" href="#/vocabulary">去词库看看</a>
          <a class="btn btn-primary" href="#/papers">去阅读</a>
        </template>
      </EmptyState>
    </div>

    <template v-else-if="phase === 'active' && currentEntry">
      <div class="review-progress-row">
        <span class="review-progress-text tabular">
          进度 {{ index + 1 }} / {{ total }}
        </span>
        <ProgressBar
          class="review-progress-bar"
          :value="progressPercent"
          label="复习进度"
        />
      </div>

      <ReviewCard
        :key="currentEntry.vocabulary_item_id"
        :entry="currentEntry"
        :submitting="submitting"
        @submit="handleSubmit"
      />
    </template>

    <div v-else-if="phase === 'done'" class="card review-summary" aria-live="polite">
      <LocalNailong
        name="05"
        fallback="/brand/mascot-cheer.svg"
        :width="128"
        :height="104"
        class="review-summary-mascot"
      />
      <div class="review-stars" aria-hidden="true">★★★★★</div>
      <h2 class="review-summary-title">本轮复习完成</h2>
      <p class="review-summary-sub">已提交 {{ total }} 个单词的自评结果，系统已安排下次复习时间。</p>
      <div class="review-summary-grid">
        <div class="review-summary-item review-summary-item--unknown">
          <span class="review-summary-label">{{ reviewResultLabel('unknown') }}</span>
          <span class="review-summary-value tabular">{{ tally.unknown }}</span>
        </div>
        <div class="review-summary-item review-summary-item--fuzzy">
          <span class="review-summary-label">{{ reviewResultLabel('fuzzy') }}</span>
          <span class="review-summary-value tabular">{{ tally.fuzzy }}</span>
        </div>
        <div class="review-summary-item review-summary-item--known">
          <span class="review-summary-label">{{ reviewResultLabel('known') }}</span>
          <span class="review-summary-value tabular">{{ tally.known }}</span>
        </div>
      </div>
      <div class="review-summary-actions">
        <a class="btn btn-primary" href="#/vocabulary">返回我的词库</a>
        <button type="button" class="btn btn-secondary" @click="loadQueue">再检查一轮</button>
        <a class="btn btn-ghost" href="#/papers">去阅读</a>
      </div>
    </div>

    <ConfirmDialog
      v-model:open="exitDialogOpen"
      title="退出复习"
      confirm-text="退出"
      cancel-text="继续复习"
      @confirm="confirmExit"
    >
      <p>
        已完成 {{ tally.unknown + tally.fuzzy + tally.known }} 个单词的结果会保留，
        剩余单词稍后仍会出现在到期队列中。
      </p>
    </ConfirmDialog>
  </div>
</template>

<style scoped>
.review-page {
  max-width: 720px;
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}

.review-loading {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  padding: var(--space-7);
}

.review-loading-word {
  height: 36px;
}

.review-progress-row {
  display: flex;
  align-items: center;
  gap: var(--space-3);
}

.review-progress-text {
  flex: 0 0 auto;
  font-size: var(--font-size-xs);
  color: var(--color-text-secondary);
}

.review-progress-bar {
  flex: 1;
}

.review-summary {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-4);
  padding: var(--space-8);
  text-align: center;
}

.review-summary-mascot {
  width: 128px;
  height: auto;
  margin-top: calc(var(--space-2) * -1);
}

@media (max-width: 767px) {
  .review-summary-mascot {
    width: 96px;
  }
}

.review-stars {
  color: var(--color-brand-yellow-deep);
  font-size: 20px;
  letter-spacing: 6px;
  pointer-events: none;
  animation: review-stars-pop 600ms ease-out forwards;
}

@keyframes review-stars-pop {
  0% { opacity: 0; transform: translateY(6px) scale(0.9); }
  35% { opacity: 1; transform: translateY(0) scale(1.05); }
  100% { opacity: 0; transform: translateY(-4px) scale(1); }
}

@media (prefers-reduced-motion: reduce) {
  .review-stars {
    animation: none;
    opacity: 1;
  }
}

.review-summary-title {
  font-size: var(--font-size-xl);
  font-weight: var(--font-weight-semibold);
}

.review-summary-sub {
  font-size: var(--font-size-sm);
  color: var(--color-text-secondary);
}

.review-summary-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: var(--space-3);
  width: 100%;
}

.review-summary-item {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  padding: var(--space-4);
  border-radius: var(--radius-lg);
}

.review-summary-item--unknown {
  background: var(--color-danger-subtle);
  color: var(--color-danger);
}

.review-summary-item--fuzzy {
  background: var(--color-warning-subtle);
  color: var(--color-warning);
}

.review-summary-item--known {
  background: var(--color-success-subtle);
  color: var(--color-success);
}

.review-summary-label {
  font-size: var(--font-size-xs);
}

.review-summary-value {
  font-size: var(--font-size-2xl);
  font-weight: var(--font-weight-semibold);
}

.review-summary-actions {
  display: flex;
  gap: var(--space-2);
  flex-wrap: wrap;
  justify-content: center;
}
</style>

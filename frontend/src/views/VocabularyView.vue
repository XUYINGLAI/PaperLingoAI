<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import VocabularyCard from '../components/vocabulary/VocabularyCard.vue'
import WordDetail from '../components/vocabulary/WordDetail.vue'
import EmptyState from '../components/common/EmptyState.vue'
import ErrorState from '../components/common/ErrorState.vue'
import ConfirmDialog from '../components/common/ConfirmDialog.vue'
import LocalNailong from '../components/common/LocalNailong.vue'
import {
  vocabularyStore,
  loadMyVocabulary,
  loadMoreMyVocabulary,
  removeMyVocabularyEntry,
  defineVocabularyEntry,
} from '../stores/vocabulary.js'
import { listPapers } from '../api/papers.js'
import { listMyVocabulary } from '../api/vocabulary.js'
import { showToast } from '../stores/app.js'
import { errorTextOf } from '../utils/format.js'

/**
 * 我的词库：
 * - GET /vocabulary 游标分页；搜索 300ms 防抖；按论文/难度筛选；
 * - 删除二次确认；详情抽屉；
 * - 导出 CSV（当前筛选，最多 10 页保护，UTF-8 BOM）；
 * - 空态引导去阅读。
 */

const my = vocabularyStore.my
const qInput = ref(my.filters.q || '')
const paperOptions = ref([])
const paperOptionsLoading = ref(false)
const detailEntry = ref(null)
const deleteTarget = ref(null)
const deleting = ref(false)
const exporting = ref(false)
// CR-004：正在重新生成释义的条目 ID
const definingId = ref('')

let searchTimer = null

const difficultyOptions = ['A1', 'A2', 'B1', 'B2', 'C1', 'C2']

const hasActiveFilters = computed(
  () =>
    Boolean(my.filters.q) ||
    Boolean(my.filters.paper_id) ||
    Boolean(my.filters.difficulty)
)

const detailOpen = computed(() => Boolean(detailEntry.value))

async function loadPaperOptions() {
  paperOptionsLoading.value = true
  try {
    const data = await listPapers({ limit: 100 })
    paperOptions.value = Array.isArray(data?.items) ? data.items : []
  } catch {
    paperOptions.value = []
  } finally {
    paperOptionsLoading.value = false
  }
}

function reload() {
  loadMyVocabulary({ reset: true })
}

function clearFilters() {
  qInput.value = ''
  my.filters.q = ''
  my.filters.paper_id = ''
  my.filters.difficulty = ''
  reload()
}

function openDetail(entry) {
  detailEntry.value = entry
}

function closeDetail() {
  detailEntry.value = null
}

function requestDelete(entry) {
  deleteTarget.value = entry
}

/** 重新生成释义（CR-004）：成功后同步详情抽屉与列表条目 */
async function defineWord(entry) {
  if (!entry?.id || definingId.value) return
  definingId.value = entry.id
  try {
    const updated = await defineVocabularyEntry(entry.id)
    if (detailEntry.value?.id === entry.id && updated) {
      Object.assign(detailEntry.value, updated)
    }
    if (updated?.meaning_zh) {
      showToast('释义已生成', 'success')
    } else {
      showToast('释义仍未生成，可稍后重试。', 'warning')
    }
  } catch (error) {
    showToast(errorTextOf(error), 'error')
  } finally {
    definingId.value = ''
  }
}

async function confirmDelete() {
  if (!deleteTarget.value || deleting.value) return
  deleting.value = true
  try {
    const removed = deleteTarget.value
    await removeMyVocabularyEntry(removed)
    if (detailEntry.value?.id === removed.id) detailEntry.value = null
    deleteTarget.value = null
    showToast('已从词库移除', 'success')
  } catch (error) {
    showToast(errorTextOf(error), 'error')
  } finally {
    deleting.value = false
  }
}

/* 搜索防抖 300ms */
watch(qInput, (value) => {
  if (searchTimer) clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    searchTimer = null
    const next = value.trim()
    if (next === my.filters.q) return
    my.filters.q = next
    reload()
  }, 300)
})

watch(
  () => my.filters.paper_id,
  () => reload()
)

watch(
  () => my.filters.difficulty,
  () => reload()
)

/* ---------- CSV 导出 ---------- */

function csvCell(value) {
  const text = value === null || value === undefined ? '' : String(value)
  return `"${text.replace(/"/g, '""')}"`
}

async function exportCsv() {
  if (exporting.value) return
  exporting.value = true
  try {
    const items = []
    let cursor = null
    // 最多 10 页保护，避免异常游标导致无限请求
    for (let page = 0; page < 10; page += 1) {
      const data = await listMyVocabulary({
        limit: 100,
        cursor,
        q: my.filters.q || undefined,
        paper_id: my.filters.paper_id || undefined,
        difficulty: my.filters.difficulty || undefined,
      })
      if (Array.isArray(data?.items)) items.push(...data.items)
      if (!data?.has_more || !data?.next_cursor) break
      cursor = data.next_cursor
    }
    if (!items.length) {
      showToast('当前筛选没有可导出的词条。', 'warning')
      return
    }

    const header = [
      '单词',
      '音标',
      '词性',
      '中文释义',
      '语境含义',
      '例句',
      '例句翻译',
      '难度',
      '难度来源',
      '类别',
      '来源论文',
      '学习状态',
      '收藏时间',
    ]
    const rows = items.map((entry) => [
      entry.word,
      entry.phonetic,
      entry.part_of_speech,
      entry.meaning_zh,
      entry.context_meaning,
      entry.example_sentence,
      entry.example_translation,
      entry.difficulty,
      entry.difficulty_source,
      entry.category,
      entry.paper_title,
      entry.learning_status,
      entry.collected_at,
    ])
    // UTF-8 BOM，保证 Excel 正确识别中文
    const csv = '﻿' + [header, ...rows].map((row) => row.map(csvCell).join(',')).join('\r\n')
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `paperlingo-vocabulary-${new Date().toISOString().slice(0, 10)}.csv`
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
    showToast('CSV 已开始下载', 'success')
  } catch (error) {
    showToast(errorTextOf(error), 'error')
  } finally {
    exporting.value = false
  }
}

onMounted(() => {
  loadMyVocabulary()
  loadPaperOptions()
})

onBeforeUnmount(() => {
  if (searchTimer) clearTimeout(searchTimer)
})
</script>

<template>
  <div class="page vocab-page">
    <header class="page-header">
      <div>
        <h1 class="page-title">我的词库</h1>
        <p class="page-subtitle">从阅读中收藏的单词，支持搜索、筛选、导出与复习。</p>
      </div>
      <div class="page-actions">
        <a class="btn btn-secondary" href="#/review">开始复习</a>
        <button
          type="button"
          class="btn btn-primary"
          :disabled="exporting"
          @click="exportCsv"
        >
          {{ exporting ? '导出中…' : '导出当前筛选' }}
        </button>
      </div>
      <LocalNailong
        name="04"
        fallback="/brand/mascot-head.svg"
        :width="88"
        :height="69"
        class="page-mascot"
      />
    </header>

    <section class="vocab-toolbar card" aria-label="词库筛选">
      <div class="field vocab-search">
        <label class="visually-hidden" for="vocab-search-input">搜索单词</label>
        <input
          id="vocab-search-input"
          v-model="qInput"
          class="input"
          type="search"
          placeholder="搜索单词…"
        />
      </div>

      <div class="field vocab-filter">
        <label class="visually-hidden" for="vocab-paper-filter">按来源论文筛选</label>
        <select
          id="vocab-paper-filter"
          v-model="my.filters.paper_id"
          class="select"
          :disabled="paperOptionsLoading"
        >
          <option value="">全部论文</option>
          <option v-for="paper in paperOptions" :key="paper.id" :value="paper.id">
            {{ paper.title || '未命名论文' }}
          </option>
        </select>
      </div>

      <div class="field vocab-filter vocab-filter--small">
        <label class="visually-hidden" for="vocab-difficulty-filter">按难度筛选</label>
        <select id="vocab-difficulty-filter" v-model="my.filters.difficulty" class="select">
          <option value="">全部难度</option>
          <option v-for="level in difficultyOptions" :key="level" :value="level">
            {{ level }}
          </option>
        </select>
      </div>

      <button
        v-if="hasActiveFilters"
        type="button"
        class="btn btn-ghost btn-sm"
        @click="clearFilters"
      >
        清除筛选
      </button>
    </section>

    <div v-if="my.loading" class="vocab-skeleton" aria-hidden="true">
      <div v-for="i in 5" :key="i" class="card vocab-skeleton-item">
        <div class="skeleton skeleton-line w-40" />
        <div class="skeleton skeleton-line w-60" />
        <div class="skeleton skeleton-line" />
      </div>
    </div>

    <ErrorState
      v-else-if="my.error && !my.items.length"
      title="词库加载失败"
      :message="my.error"
      @retry="reload"
    />

    <template v-else>
      <div v-if="!my.items.length" class="card">
        <EmptyState
          v-if="!hasActiveFilters"
          title="词库还是空的"
          description="在阅读论文时，双击（或选中）任意英文单词，在浮卡中点击“加入单词本”，单词就会出现在这里。"
          icon="☰"
        >
          <template #actions>
            <a class="btn btn-primary" href="#/papers">去阅读论文</a>
          </template>
        </EmptyState>
        <EmptyState
          v-else
          title="当前筛选下没有词条"
          description="换一个关键词或筛选条件后重试。"
          icon="⌕"
        >
          <template #actions>
            <button type="button" class="btn btn-secondary" @click="clearFilters">清除筛选</button>
          </template>
        </EmptyState>
      </div>

      <div v-else class="vocab-list">
        <VocabularyCard
          v-for="entry in my.items"
          :key="entry.id"
          :entry="entry"
          @detail="openDetail"
          @remove="requestDelete"
        />
      </div>

      <div v-if="my.items.length" class="load-more">
        <button
          v-if="my.hasMore"
          type="button"
          class="btn btn-secondary"
          :disabled="my.loadingMore"
          @click="loadMoreMyVocabulary"
        >
          {{ my.loadingMore ? '加载中…' : '加载更多' }}
        </button>
        <p v-else class="load-more-end">已显示全部词条</p>
        <p v-if="my.error && my.items.length" class="load-more-error">
          刷新失败，当前显示已加载的词条。
          <button type="button" class="link-button" @click="reload">重试</button>
        </p>
      </div>
    </template>

    <WordDetail
      :open="detailOpen"
      :entry="detailEntry"
      :busy="deleting"
      :defining="Boolean(definingId) && definingId === detailEntry?.id"
      @update:open="(value) => { if (!value) closeDetail() }"
      @close="closeDetail"
      @remove="requestDelete"
      @define="defineWord"
    />

    <ConfirmDialog
      :open="Boolean(deleteTarget)"
      title="从词库移除"
      confirm-text="移除"
      danger
      :busy="deleting"
      @update:open="(value) => { if (!value) deleteTarget = null }"
      @confirm="confirmDelete"
    >
      <p v-if="deleteTarget">
        将从词库移除 <strong>{{ deleteTarget.word }}</strong>。该操作只影响个人词库，不影响论文原文与译文。
      </p>
    </ConfirmDialog>
  </div>
</template>

<style scoped>
.vocab-page {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
  max-width: var(--layout-settings-max);
}

.page-mascot {
  flex: 0 0 auto;
  width: 88px;
  height: auto;
  margin-left: auto;
}

@media (max-width: 767px) {
  .page-mascot {
    width: 64px;
  }
}

.vocab-toolbar {
  display: flex;
  align-items: flex-end;
  gap: var(--space-3);
  padding: var(--space-3) var(--space-4);
  flex-wrap: wrap;
}

.vocab-search {
  flex: 1 1 220px;
}

.vocab-filter {
  flex: 1 1 220px;
}

.vocab-filter--small {
  flex: 0 0 140px;
}

.vocab-list {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

.vocab-skeleton {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

.vocab-skeleton-item {
  padding: var(--space-4);
}

.load-more {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-4) 0;
}

.load-more-end {
  font-size: var(--font-size-xs);
  color: var(--color-text-tertiary);
}

.load-more-error {
  font-size: var(--font-size-xs);
  color: var(--color-danger);
}

@media (max-width: 767px) {
  .vocab-filter--small {
    flex: 1 1 120px;
  }
}
</style>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import PaperCard from '../components/papers/PaperCard.vue'
import RenamePaperDialog from '../components/papers/RenamePaperDialog.vue'
import EmptyState from '../components/common/EmptyState.vue'
import ErrorState from '../components/common/ErrorState.vue'
import ConfirmDialog from '../components/common/ConfirmDialog.vue'
import LocalNailong from '../components/common/LocalNailong.vue'
import {
  papersStore,
  loadPapers,
  loadMorePapers,
  refreshProcessingPapers,
  refreshPaperItem,
  removePaperFromStore,
  upsertPaper,
  isProcessingPaper,
  loadReadingProgressForAll,
} from '../stores/papers.js'
import { getPaper, deletePaper, renamePaper } from '../api/papers.js'
import { retryJob } from '../api/jobs.js'
import { navigate } from '../router.js'
import { showToast } from '../stores/app.js'
import { displayStatusOf, errorTextOf } from '../utils/format.js'

/**
 * 我的论文：
 * - 卡片列表（StatusChip/阅读进度/继续阅读/更多菜单删除）；
 * - 筛选标签在前端对已加载数据过滤，分页继续用游标；
 * - 删除确认写明标题、清理范围与 P4“收藏单词一并删除”；
 * - 失败重试找 latest_jobs 中失败任务并 POST retry；
 * - 处理中的论文定时刷新，离开页面清理定时器。
 */

const FILTERS = [
  { key: 'all', label: '全部', test: () => true },
  {
    key: 'processing',
    label: '处理中',
    test: (paper) =>
      ['importing', 'parsing', 'translating'].includes(displayStatusOf(paper)),
  },
  {
    key: 'readable',
    label: '可阅读',
    test: (paper) => ['ready', 'partial'].includes(displayStatusOf(paper)),
  },
  { key: 'failed', label: '失败', test: (paper) => displayStatusOf(paper) === 'failed' },
]

const activeFilter = ref('all')
const busyIds = reactive({})
const deleteTarget = ref(null)
const deleting = ref(false)
// CR-001 重命名弹窗状态：target 为当前论文，error 为保存失败的中文提示
const renameTarget = ref(null)
const renaming = ref(false)
const renameError = ref('')

let refreshTimer = null

const visibleItems = computed(() => {
  const filter = FILTERS.find((f) => f.key === activeFilter.value) || FILTERS[0]
  return papersStore.items.filter((paper) => filter.test(paper))
})

const hasProcessing = computed(() => papersStore.items.some(isProcessingPaper))

function openPaper(paper) {
  navigate(`/papers/${paper.id}/read`)
}

function requestDelete(paper) {
  deleteTarget.value = paper
}

/* ---------- CR-001 重命名 ---------- */

function requestRename(paper) {
  renameTarget.value = paper
  renameError.value = ''
}

/**
 * 保存显示名：调用 PATCH /papers/{id}，成功后用返回的 PaperSummary
 * 同步列表与详情缓存；失败时保留弹窗并展示中文错误。
 */
async function confirmRename(value) {
  if (!renameTarget.value?.id || renaming.value) return
  renaming.value = true
  renameError.value = ''
  try {
    const updated = await renamePaper(renameTarget.value.id, value)
    // upsertPaper 会同时合并 detailCache，阅读页/标题读取的都是有效标题
    upsertPaper(updated)
    renameTarget.value = null
    showToast('论文名称已更新', 'success')
  } catch (error) {
    renameError.value = errorTextOf(error)
  } finally {
    renaming.value = false
  }
}

async function confirmDelete() {
  if (!deleteTarget.value?.id || deleting.value) return
  deleting.value = true
  try {
    await deletePaper(deleteTarget.value.id)
    removePaperFromStore(deleteTarget.value.id)
    showToast('论文已删除', 'success')
    deleteTarget.value = null
  } catch (error) {
    showToast(errorTextOf(error), 'error')
  } finally {
    deleting.value = false
  }
}

async function retryPaper(paper) {
  if (!paper?.id || busyIds[paper.id]) return
  busyIds[paper.id] = true
  try {
    const detail = await getPaper(paper.id)
    const jobs = detail.latest_jobs || {}
    let failedJob = null
    // CR-006：词汇提取已停用，重试只考虑解析/翻译任务
    for (const key of ['parse', 'translate']) {
      const job = jobs[key]
      if (job && (job.status === 'failed' || job.status === 'canceled')) {
        failedJob = job
        break
      }
    }
    if (!failedJob?.id) {
      showToast('当前没有可重试的失败任务。', 'error')
      return
    }
    await retryJob(failedJob.id)
    await refreshPaperItem(paper.id)
    showToast('已重新提交处理', 'success')
  } catch (error) {
    showToast(errorTextOf(error), 'error')
  } finally {
    busyIds[paper.id] = false
  }
}

async function refreshList() {
  if (document.visibilityState === 'hidden') return
  await loadPapers({ reset: true })
}

function tickProcessing() {
  if (document.visibilityState === 'hidden') return
  if (hasProcessing.value) refreshProcessingPapers()
}

// 论文处理进度不是阅读进度：列表出现新条目时按需拉取真实阅读进度
watch(
  () => papersStore.items.map((item) => item.id).join('|'),
  () => {
    loadReadingProgressForAll(papersStore.items.map((item) => item.id))
  }
)

onMounted(() => {
  loadPapers()
  refreshTimer = setInterval(tickProcessing, 6000)
})

onBeforeUnmount(() => {
  if (refreshTimer) clearInterval(refreshTimer)
})
</script>

<template>
  <div class="page paper-list-page">
    <header class="page-header">
      <div>
        <h1 class="page-title">我的论文</h1>
        <p class="page-subtitle">管理导入的论文：查看处理状态、继续阅读、重命名、重试或删除。</p>
      </div>
      <div class="page-actions">
        <a class="btn btn-primary" href="#/upload">＋ 新建阅读</a>
      </div>
      <LocalNailong
        name="03"
        fallback="/brand/mascot-read.svg"
        :width="96"
        :height="87"
        class="page-mascot"
      />
    </header>

    <div class="filter-bar" role="tablist" aria-label="论文筛选">
      <button
        v-for="filter in FILTERS"
        :key="filter.key"
        type="button"
        role="tab"
        class="filter-chip"
        :class="{ 'is-active': activeFilter === filter.key }"
        :aria-selected="activeFilter === filter.key ? 'true' : 'false'"
        @click="activeFilter = filter.key"
      >
        {{ filter.label }}
      </button>
    </div>

    <div v-if="papersStore.loading" class="paper-skeleton" aria-hidden="true">
      <div v-for="i in 5" :key="i" class="card paper-skeleton-item">
        <div class="skeleton skeleton-line w-60" />
        <div class="skeleton skeleton-line w-40" />
        <div class="skeleton skeleton-line" />
      </div>
    </div>

    <ErrorState
      v-else-if="papersStore.error && !papersStore.items.length"
      title="论文列表加载失败"
      :message="papersStore.error"
      @retry="refreshList"
    />

    <template v-else>
      <div v-if="!papersStore.items.length" class="card">
        <EmptyState
          title="还没有导入任何论文"
          description="导入 PDF、DOCX 或论文地址后，解析完成的论文会出现在这里。"
          icon="▤"
        >
          <template #actions>
            <a class="btn btn-primary" href="#/upload">新建阅读</a>
          </template>
        </EmptyState>
      </div>

      <div v-else-if="!visibleItems.length" class="card">
        <EmptyState
          title="当前筛选下没有论文"
          description="换一个筛选条件，或清除筛选查看全部论文。"
          icon="⌕"
        >
          <template #actions>
            <button type="button" class="btn btn-secondary" @click="activeFilter = 'all'">
              清除筛选
            </button>
          </template>
        </EmptyState>
      </div>

      <div v-else class="paper-grid">
        <PaperCard
          v-for="paper in visibleItems"
          :key="paper.id"
          :paper="paper"
          :busy="Boolean(busyIds[paper.id])"
          :reading-percent="papersStore.readingProgress[paper.id]?.percent ?? null"
          @open="openPaper"
          @delete="requestDelete"
          @retry="retryPaper"
          @rename="requestRename"
        />
      </div>

      <div v-if="papersStore.items.length" class="load-more">
        <button
          v-if="papersStore.hasMore"
          type="button"
          class="btn btn-secondary"
          :disabled="papersStore.loadingMore"
          @click="loadMorePapers"
        >
          {{ papersStore.loadingMore ? '加载中…' : '加载更多' }}
        </button>
        <p v-else class="load-more-end">已显示全部论文</p>
        <p v-if="papersStore.error && papersStore.items.length" class="load-more-error">
          刷新列表失败，当前显示的是已加载数据。
          <button type="button" class="link-button" @click="refreshList">重试</button>
        </p>
      </div>
    </template>

    <ConfirmDialog
      :open="Boolean(deleteTarget)"
      title="删除论文"
      confirm-text="删除"
      danger
      :busy="deleting"
      @update:open="(value) => { if (!value) deleteTarget = null }"
      @confirm="confirmDelete"
    >
      <template v-if="deleteTarget">
        <p>
          将删除论文 <strong>{{ deleteTarget.title || '未命名论文' }}</strong>，包括原始文件、解析结果、译文与提取的图片资源，且不可恢复。
        </p>
        <p>按当前版本规则，该论文中已收藏的单词将一并删除。</p>
      </template>
    </ConfirmDialog>

    <RenamePaperDialog
      :open="Boolean(renameTarget)"
      :paper="renameTarget"
      :saving="renaming"
      :error="renameError"
      @update:open="(value) => { if (!value) { renameTarget = null; renameError = '' } }"
      @save="confirmRename"
    />
  </div>
</template>

<style scoped>
.paper-list-page {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}

.page-mascot {
  flex: 0 0 auto;
  width: 96px;
  height: auto;
  margin-left: auto;
}

@media (max-width: 767px) {
  .page-mascot {
    width: 72px;
  }
}

.filter-bar {
  display: flex;
  gap: var(--space-2);
  flex-wrap: wrap;
}

.filter-chip {
  height: 30px;
  padding: 0 var(--space-4);
  border-radius: var(--radius-pill);
  border: 1px solid var(--color-border-default);
  background: var(--color-bg-surface);
  color: var(--color-text-secondary);
  font-size: var(--font-size-xs);
  cursor: pointer;
}

.filter-chip:hover {
  border-color: var(--color-primary-border);
}

.filter-chip.is-active {
  background: var(--color-primary-subtle);
  border-color: var(--color-primary);
  color: var(--color-primary);
  font-weight: var(--font-weight-semibold);
}

.paper-grid {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

.paper-skeleton {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

.paper-skeleton-item {
  padding: var(--space-5);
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
</style>

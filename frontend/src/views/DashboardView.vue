<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { listPapers } from '../api/papers.js'
import { getReviewQueue, listMyVocabulary } from '../api/vocabulary.js'
import { papersStore, loadReadingProgressForAll } from '../stores/papers.js'
import { navigate, buildHash } from '../router.js'
import ProgressBar from '../components/common/ProgressBar.vue'
import ErrorState from '../components/common/ErrorState.vue'
import LocalNailong from '../components/common/LocalNailong.vue'
import {
  displayStatusOf,
  formatPercent,
  formatRelative,
  sourceTypeLabel,
} from '../utils/format.js'

/**
 * 首页 Dashboard：
 * - 统计卡：论文总数 / 待复习词数 / 已收藏词数（API 无 total，
 *   用 limit=100 拉取后计数；has_more=true 显示“100+”）；
 * - 最近阅读：GET /papers?limit=5（API 无最近阅读排序，按 updated_at 前端倒序，已知限制）；
 * - 各模块独立加载/失败/重试，互不拖垮；
 * - 新建阅读主 CTA + URL 快捷输入（跳转上传页预填）。
 */

const stats = reactive({
  papers: { loading: true, error: null, count: 0, hasMore: false },
  review: { loading: true, error: null, count: 0, hasMore: false },
  vocab: { loading: true, error: null, count: 0, hasMore: false },
})

const recent = reactive({
  loading: true,
  error: null,
  items: [],
})

const quickUrl = ref('')
const quickUrlError = ref('')

function countText(module) {
  if (module.loading) return '—'
  if (module.error) return '—'
  return module.hasMore ? `${module.count}+` : String(module.count)
}

const firstUse = computed(
  () =>
    !stats.papers.loading &&
    !stats.papers.error &&
    !stats.review.loading &&
    !stats.review.error &&
    !stats.vocab.loading &&
    !stats.vocab.error &&
    stats.papers.count === 0 &&
    stats.review.count === 0 &&
    stats.vocab.count === 0
)

async function loadPapersStat() {
  stats.papers.loading = true
  stats.papers.error = null
  try {
    const data = await listPapers({ limit: 100 })
    stats.papers.count = Array.isArray(data?.items) ? data.items.length : 0
    stats.papers.hasMore = Boolean(data?.has_more)
  } catch (error) {
    stats.papers.error = error
  } finally {
    stats.papers.loading = false
  }
}

async function loadReviewStat() {
  stats.review.loading = true
  stats.review.error = null
  try {
    const data = await getReviewQueue({ limit: 100 })
    const items = Array.isArray(data?.items) ? data.items : []
    stats.review.count = items.length
    // review 接口无 has_more；数量达到 limit 时保守显示 100+
    stats.review.hasMore = items.length >= 100
  } catch (error) {
    stats.review.error = error
  } finally {
    stats.review.loading = false
  }
}

async function loadVocabStat() {
  stats.vocab.loading = true
  stats.vocab.error = null
  try {
    const data = await listMyVocabulary({ limit: 100 })
    stats.vocab.count = Array.isArray(data?.items) ? data.items.length : 0
    stats.vocab.hasMore = Boolean(data?.has_more)
  } catch (error) {
    stats.vocab.error = error
  } finally {
    stats.vocab.loading = false
  }
}

async function loadRecent() {
  recent.loading = true
  recent.error = null
  try {
    const data = await listPapers({ limit: 5 })
    const items = Array.isArray(data?.items) ? data.items : []
    // 接口无最近阅读排序：按 updated_at 倒序近似（限制已在页面注明）
    recent.items = [...items]
      .sort(
        (a, b) =>
          new Date(b.updated_at || b.created_at || 0).getTime() -
          new Date(a.updated_at || a.created_at || 0).getTime()
      )
      .slice(0, 5)
    // 阅读进度需要单独获取（列表接口的 progress 是处理进度）
    loadReadingProgressForAll(recent.items.map((paper) => paper.id))
  } catch (error) {
    recent.error = error
  } finally {
    recent.loading = false
  }
}

function submitQuickUrl() {
  const value = quickUrl.value.trim()
  if (!value) {
    quickUrlError.value = '请输入论文地址。'
    return
  }
  try {
    const parsed = new URL(value)
    if (!['http:', 'https:'].includes(parsed.protocol)) throw new Error('protocol')
  } catch {
    quickUrlError.value = '地址格式不正确，请粘贴完整的 http/https 链接。'
    return
  }
  quickUrlError.value = ''
  navigate(buildHash('/upload', { url: value }))
}

function openRecent(paper) {
  navigate(`/papers/${paper.id}/read`)
}

/** 真实阅读进度；未知返回 null（处理进度不能替代阅读进度） */
function progressOf(paper) {
  const value = Number(papersStore.readingProgress[paper.id]?.percent)
  return Number.isFinite(value) ? Math.round(Math.max(0, Math.min(100, value))) : null
}

onMounted(() => {
  loadPapersStat()
  loadReviewStat()
  loadVocabStat()
  loadRecent()
})
</script>

<template>
  <div class="page dashboard">
    <header class="page-header">
      <div class="dashboard-header-main">
        <div>
          <h1 class="page-title">PaperLingo AI</h1>
          <p class="page-subtitle">
            论文双语阅读与英语学习：导入论文，阅读原文与译文，收藏单词并复习。
          </p>
        </div>
        <div class="page-actions">
          <a class="btn btn-primary btn-lg" href="#/upload">＋ 新建阅读</a>
        </div>
      </div>
      <LocalNailong
        name="01"
        fallback="/brand/mascot-hello.svg"
        :width="200"
        :height="206"
        :lazy="false"
        class="dashboard-hero"
      />
    </header>

    <section class="quick-url card" aria-label="通过论文地址新建阅读">
      <label class="field-label" for="dashboard-url">输入论文地址，快速新建阅读</label>
      <div class="quick-url-row">
        <input
          id="dashboard-url"
          v-model="quickUrl"
          class="input"
          type="url"
          placeholder="https://arxiv.org/pdf/1706.03762"
          @keydown.enter.prevent="submitQuickUrl"
        />
        <button type="button" class="btn btn-secondary" @click="submitQuickUrl">
          前往导入
        </button>
      </div>
      <p v-if="quickUrlError" class="field-error" role="alert">{{ quickUrlError }}</p>
      <p class="field-hint">完整的校验与任务进度在上传页完成；支持 arXiv 论文页或公开可下载的 PDF/DOCX 链接；需要登录或付费的地址不会被绕过。</p>
    </section>

    <div class="stat-grid">
      <div class="stat-card">
        <a class="stat-card-link" href="#/papers">
          <span class="stat-label">论文总数</span>
          <span v-if="stats.papers.loading" class="skeleton stat-skeleton" aria-hidden="true" />
          <span v-else class="stat-value tabular">{{ countText(stats.papers) }}</span>
          <span v-if="!stats.papers.error" class="stat-link">查看我的论文 →</span>
        </a>
        <span v-if="stats.papers.error" class="stat-error">
          统计加载失败
          <button type="button" class="link-button" @click="loadPapersStat">重试</button>
        </span>
      </div>

      <div class="stat-card">
        <a class="stat-card-link" href="#/review">
          <span class="stat-label">待复习词数</span>
          <span v-if="stats.review.loading" class="skeleton stat-skeleton" aria-hidden="true" />
          <span v-else class="stat-value tabular">{{ countText(stats.review) }}</span>
          <span v-if="!stats.review.error" class="stat-link">开始复习 →</span>
        </a>
        <span v-if="stats.review.error" class="stat-error">
          统计加载失败
          <button type="button" class="link-button" @click="loadReviewStat">重试</button>
        </span>
      </div>

      <div class="stat-card">
        <a class="stat-card-link" href="#/vocabulary">
          <span class="stat-label">已收藏词数</span>
          <span v-if="stats.vocab.loading" class="skeleton stat-skeleton" aria-hidden="true" />
          <span v-else class="stat-value tabular">{{ countText(stats.vocab) }}</span>
          <span v-if="!stats.vocab.error" class="stat-link">打开词库 →</span>
        </a>
        <span v-if="stats.vocab.error" class="stat-error">
          统计加载失败
          <button type="button" class="link-button" @click="loadVocabStat">重试</button>
        </span>
      </div>
    </div>

    <section v-if="firstUse" class="card first-use" aria-label="首次使用引导">
      <div class="first-use-copy">
        <h2 class="first-use-title">从导入第一篇论文开始</h2>
        <ol class="first-use-steps">
          <li>导入 PDF、DOCX 或论文地址</li>
          <li>阅读原文与逐段译文，点击术语查看解释</li>
          <li>双击（或选中）任意单词加入词库，在词库与复习中巩固</li>
        </ol>
        <a class="btn btn-primary" href="#/upload">新建阅读</a>
      </div>
    </section>

    <section class="recent-section" aria-label="最近阅读">
      <div class="section-head">
        <h2 class="section-title">最近阅读</h2>
        <a class="link-button" href="#/papers">查看全部</a>
      </div>
      <p class="section-note">按更新时间倒序展示最近 5 篇（接口未提供最近阅读排序，已在前端近似）。</p>

      <div v-if="recent.loading" class="recent-skeleton" aria-hidden="true">
        <div v-for="i in 3" :key="i" class="card recent-skeleton-item">
          <div class="skeleton skeleton-line w-60" />
          <div class="skeleton skeleton-line w-40" />
        </div>
      </div>

      <ErrorState
        v-else-if="recent.error"
        compact
        title="最近阅读加载失败"
        :message="recent.error"
        @retry="loadRecent"
      />

      <div v-else-if="!recent.items.length" class="card recent-empty">
        <div class="recent-empty-copy">
          <p>还没有阅读记录。导入一篇论文后，这里会显示最近阅读。</p>
          <a class="btn btn-primary btn-sm" href="#/upload">新建阅读</a>
        </div>
      </div>

      <ul v-else class="recent-list">
        <li v-for="paper in recent.items" :key="paper.id">
          <button type="button" class="recent-item" @click="openRecent(paper)">
            <span class="recent-main">
              <span class="recent-title clamp-2">{{ paper.title || '未命名论文' }}</span>
              <span class="recent-meta">
                {{ sourceTypeLabel(paper.source_type) }} ·
                {{ formatRelative(paper.updated_at || paper.created_at) }} ·
                阅读 {{ progressOf(paper) === null ? '—' : formatPercent(progressOf(paper)) }}
              </span>
              <ProgressBar
                v-if="progressOf(paper) !== null"
                class="recent-progress"
                :value="progressOf(paper)"
                :label="`阅读进度 ${progressOf(paper)}%`"
              />
            </span>
            <span class="recent-status">
              {{ displayStatusOf(paper) === 'ready' ? '已就绪' : '继续阅读' }} →
            </span>
          </button>
        </li>
      </ul>
    </section>
  </div>
</template>

<style scoped>
.dashboard {
  display: flex;
  flex-direction: column;
  gap: var(--space-6);
  padding-top: var(--space-5);
}

.dashboard .page-header {
  align-items: center;
}

.dashboard-header-main {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--space-3);
}

@media (max-width: 767px) {
  .dashboard-header-main {
    align-items: stretch;
    width: 100%;
  }
}

.dashboard-hero {
  flex: 0 0 auto;
  width: 200px;
  height: auto;
  margin-left: auto;
  align-self: center;
}

@media (max-width: 1023px) {
  .dashboard-hero {
    width: 160px;
  }
}

@media (min-width: 768px) and (max-width: 1023px) {
  .dashboard .page-header > div:first-child {
    max-width: 360px;
  }
}

@media (max-width: 767px) {
  .dashboard-hero {
    display: none;
  }
}

.quick-url {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  padding: var(--space-4) var(--space-5);
}

.quick-url-row {
  display: flex;
  gap: var(--space-2);
}

.quick-url-row .input {
  flex: 1;
}

.stat-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: var(--space-4);
}

.stat-card {
  position: relative;
  background: var(--color-bg-surface);
  border: 1px solid var(--color-border-subtle);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-sm);
  padding: var(--space-5);
}

.stat-card > * {
  position: relative;
  z-index: 1;
}

.stat-card:hover {
  border-color: var(--color-primary-border);
}

.stat-card-link {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  color: var(--color-text-primary);
  text-decoration: none;
}

.stat-card-link:hover {
  text-decoration: none;
}

.stat-label {
  font-size: var(--font-size-xs);
  color: var(--color-text-secondary);
}

.stat-value {
  font-size: var(--font-size-3xl);
  font-weight: var(--font-weight-semibold);
  line-height: 1.2;
}

.stat-skeleton {
  width: 56px;
  height: 38px;
  margin: 4px 0;
}

.stat-link {
  font-size: var(--font-size-xs);
  color: var(--color-primary);
}

.stat-error {
  font-size: var(--font-size-xs);
  color: var(--color-danger);
}

.first-use {
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: var(--space-6);
}

.first-use-copy {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--space-3);
  flex: 1;
  min-width: 0;
}

.first-use-mascot {
  flex: 0 0 auto;
  width: 112px;
}

@media (max-width: 1023px) {
  .first-use-mascot {
    width: 96px;
  }
}

@media (max-width: 767px) {
  .first-use {
    flex-direction: column;
    align-items: stretch;
  }

  .first-use-mascot {
    order: 2;
    align-self: center;
    width: 96px;
    margin-top: var(--space-2);
  }
}

.first-use-title {
  font-size: var(--font-size-lg);
  font-weight: var(--font-weight-semibold);
}

.first-use-steps {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  padding-left: var(--space-5);
  list-style: decimal;
  color: var(--color-text-secondary);
  font-size: var(--font-size-sm);
}

.section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
}

.section-title {
  font-size: var(--font-size-lg);
  font-weight: var(--font-weight-semibold);
}

.section-note {
  margin: var(--space-1) 0 var(--space-3);
  font-size: var(--font-size-xs);
  color: var(--color-text-tertiary);
}

.recent-skeleton {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

.recent-skeleton-item {
  padding: var(--space-4);
}

.recent-empty {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-4);
  flex-wrap: wrap;
  color: var(--color-text-secondary);
  font-size: var(--font-size-sm);
}

.recent-empty-copy {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--space-2);
  flex: 1;
  min-width: 0;
}

.recent-empty-mascot {
  flex: 0 0 auto;
  width: 88px;
}

@media (max-width: 767px) {
  .recent-empty {
    flex-direction: column;
    align-items: center;
    text-align: center;
  }

  .recent-empty-copy {
    align-items: center;
  }
}

.recent-list {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

.recent-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-4);
  width: 100%;
  padding: var(--space-4) var(--space-5);
  background: var(--color-bg-surface);
  border: 1px solid var(--color-border-subtle);
  border-radius: var(--radius-lg);
  text-align: left;
  cursor: pointer;
}

.recent-item:hover {
  border-color: var(--color-primary-border);
  background: var(--color-bg-subtle);
}

.recent-main {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  min-width: 0;
  flex: 1;
}

.recent-title {
  font-family: var(--font-family-serif-en);
  font-size: var(--font-size-sm);
  font-weight: var(--font-weight-semibold);
  color: var(--color-text-primary);
}

.recent-meta {
  font-size: var(--font-size-xs);
  color: var(--color-text-tertiary);
}

.recent-progress {
  max-width: 280px;
  margin-top: 2px;
}

.recent-status {
  flex: 0 0 auto;
  font-size: var(--font-size-xs);
  color: var(--color-primary);
  font-weight: var(--font-weight-medium);
}

@media (max-width: 767px) {
  .stat-grid {
    grid-template-columns: 1fr;
  }

  .quick-url-row {
    flex-direction: column;
  }

  .dashboard .page-actions {
    width: 100%;
  }

  .dashboard .page-actions .btn {
    width: 100%;
  }
}
</style>

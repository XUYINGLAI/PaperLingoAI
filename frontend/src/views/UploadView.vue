<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import DropZone from '../components/upload/DropZone.vue'
import UrlImportForm from '../components/upload/UrlImportForm.vue'
import JobProgress from '../components/upload/JobProgress.vue'
import ProgressBar from '../components/common/ProgressBar.vue'
import ErrorState from '../components/common/ErrorState.vue'
import ConfirmDialog from '../components/common/ConfirmDialog.vue'
import LocalNailong from '../components/common/LocalNailong.vue'
import { uploadPaper, importUrl, getPaper, deletePaper } from '../api/papers.js'
import { retryJob, cancelJob } from '../api/jobs.js'
import { isActiveJob, useJobWatcher } from '../composables/useJobWatcher.js'
import { navigate, route } from '../router.js'
import { showToast, uploadLimits } from '../stores/app.js'
import { errorTextOf, formatDateTime, formatFileSize } from '../utils/format.js'

/**
 * 新建阅读：
 * - PDF/DOCX 上传（XHR 真实进度）与论文 URL 导入；
 * - 上传成功后展示 paper + job，JobProgress 按阶段展示；
 * - 解析完成（readable）即可“开始阅读”，翻译可在后台继续；
 * - 重复文件 409 → 提示打开已有论文；
 * - 失败展示阶段 + 中文原因 + 重试/删除；
 * - 任务在后台继续，离开页面不取消。
 */

const limits = computed(() => uploadLimits())
const tab = ref(route.query.url ? 'url' : 'file')
const prefillUrl = ref(route.query.url || '')

const selectedFile = ref(null)
const uploading = ref(false)
const uploadPercent = ref(0)
const importBusy = ref(false)

const pageError = ref(null)
let lastAction = null

const activePaper = ref(null)
const activeJob = ref(null)
const jobPollError = ref(null)
const canceling = ref(false)

const duplicate = ref({ open: false, title: '', existingId: '', importedAt: '' })
const deleteDialogOpen = ref(false)
const deleting = ref(false)

let watcher = null
let paperTimer = null
let lastWatchedJobId = null

const busySubmitting = computed(() => uploading.value || importBusy.value)

/**
 * CR-005 G8：刷新/重新进入上传页后恢复最近一次导入的论文进度。
 * 仅记录论文 ID（sessionStorage，按标签页），阶段与百分比仍全部
 * 来自重新拉取的 GET /papers/{id} 与 GET /jobs/{id}，不缓存推导结果。
 */
const LAST_PAPER_KEY = 'paperlingo:last-upload-paper'

function rememberLastPaper(id) {
  if (!id) return
  try {
    sessionStorage.setItem(LAST_PAPER_KEY, id)
  } catch {
    // 隐私模式等不可用时静默降级
  }
}

function forgetLastPaper() {
  try {
    sessionStorage.removeItem(LAST_PAPER_KEY)
  } catch {
    // ignore
  }
}

function onFile(file) {
  selectedFile.value = file
  pageError.value = null
}

function startUpload() {
  if (!selectedFile.value || uploading.value) return
  uploading.value = true
  uploadPercent.value = 0
  pageError.value = null
  lastAction = startUpload
  uploadPaper(selectedFile.value, {
    onProgress: (percent) => {
      uploadPercent.value = percent
    },
  })
    .then((result) => {
      onAccepted(result)
    })
    .catch((error) => {
      handleSubmitError(error)
    })
    .finally(() => {
      uploading.value = false
    })
}

function submitUrl(url) {
  if (importBusy.value) return
  importBusy.value = true
  pageError.value = null
  lastAction = () => submitUrl(url)
  importUrl(url)
    .then((result) => {
      prefillUrl.value = url
      onAccepted(result)
    })
    .catch((error) => {
      handleSubmitError(error)
    })
    .finally(() => {
      importBusy.value = false
    })
}

function handleSubmitError(error) {
  if (error?.code === 'PAPER_DUPLICATE') {
    const existingId = error.details?.existing_paper_id || null
    duplicate.value = {
      open: true,
      title: error.details?.title || '已导入的论文',
      existingId,
      importedAt: error.details?.imported_at || error.details?.created_at || '',
    }
    // 409 details 只带标题/ID；补一次详情用于展示导入时间（失败也不影响对话框）
    if (existingId) {
      getPaper(existingId)
        .then((detail) => {
          if (duplicate.value.existingId !== existingId) return
          if (!duplicate.value.title || duplicate.value.title === '已导入的论文') {
            duplicate.value.title = detail?.title || duplicate.value.title
          }
          duplicate.value.importedAt = detail?.created_at || duplicate.value.importedAt
        })
        .catch(() => {})
    }
    return
  }
  pageError.value = error
}

function onAccepted(result) {
  if (!result?.paper) {
    pageError.value = new Error('上传结果缺少论文信息，请重试。')
    return
  }
  pageError.value = null
  activePaper.value = result.paper
  rememberLastPaper(result.paper.id)
  activeJob.value = null
  jobPollError.value = null
  lastWatchedJobId = null
  if (result.job?.job_id) {
    watchJob({ job_id: result.job.job_id, status: result.job.status || 'queued' })
  }
  startPaperPolling()
}

function watchJob(jobRef) {
  if (!jobRef?.job_id) return
  stopJobWatcher()
  lastWatchedJobId = jobRef.job_id
  activeJob.value = {
    id: jobRef.job_id,
    status: jobRef.status || 'queued',
    progress: 0,
    stage: null,
  }
  watcher = useJobWatcher({
    jobId: jobRef.job_id,
    onUpdate(job) {
      activeJob.value = job
      jobPollError.value = null
    },
    onDone(job) {
      activeJob.value = job
      refreshPaper()
    },
    onError(error) {
      jobPollError.value = error
    },
  })
}

function stopJobWatcher() {
  if (watcher) {
    watcher.stop()
    watcher = null
  }
}

function startPaperPolling() {
  stopPaperPolling()
  refreshPaper()
  paperTimer = setInterval(refreshPaper, 3000)
}

function stopPaperPolling() {
  if (paperTimer) {
    clearInterval(paperTimer)
    paperTimer = null
  }
}

async function refreshPaper() {
  if (!activePaper.value?.id) return
  try {
    const detail = await getPaper(activePaper.value.id)
    activePaper.value = detail

    // 当前任务结束后，接续 latest_jobs 里仍在进行中的下一阶段任务
    const jobs = detail.latest_jobs || {}
    const candidates = [jobs.url_import, jobs.parse, jobs.translate, jobs.vocabulary].filter(Boolean)
    const nextActive = candidates.find(
      (job) => isActiveJob(job.status) && job.id !== lastWatchedJobId
    )
    if (nextActive) {
      watchJob({ job_id: nextActive.id, status: nextActive.status })
    }

    // 处理链路结束（已就绪 / 部分失败 / 失败）后停止高频轮询
    const display = detail.display_status || ''
    if (['ready', 'partial', 'failed'].includes(display)) {
      stopPaperPolling()
    }
  } catch (error) {
    if (error?.code === 'PAPER_NOT_FOUND') {
      stopPaperPolling()
      stopJobWatcher()
      activePaper.value = null
      showToast('论文已被删除，无法继续查看进度。', 'error')
    }
    // 其它错误保留当前状态，下一轮继续尝试
  }
}

async function retryActive() {
  if (!activePaper.value?.id) return
  try {
    const detail = await getPaper(activePaper.value.id)
    activePaper.value = detail
    const jobs = detail.latest_jobs || {}
    let failedJob = null
    // CR-006：词汇提取已停用；重试按 URL 导入 → 解析 → 翻译顺序
    for (const key of ['url_import', 'parse', 'translate']) {
      const job = jobs[key]
      if (job && (job.status === 'failed' || job.status === 'canceled')) {
        failedJob = job
        break
      }
    }
    if (
      !failedJob &&
      activeJob.value &&
      (activeJob.value.status === 'failed' || activeJob.value.status === 'canceled')
    ) {
      failedJob = activeJob.value
    }
    if (!failedJob?.id) {
      showToast('暂无可重试的任务。', 'error')
      return
    }
    const jobRef = await retryJob(failedJob.id)
    activeJob.value = null
    jobPollError.value = null
    if (jobRef?.job_id) {
      watchJob({ job_id: jobRef.job_id, status: jobRef.status || 'queued' })
    }
    startPaperPolling()
    showToast('已重新提交处理', 'success')
  } catch (error) {
    showToast(errorTextOf(error), 'error')
  }
}

async function cancelActive() {
  const job = activeJob.value
  if (!job?.id || !isActiveJob(job.status) || canceling.value) return
  canceling.value = true
  try {
    const updated = await cancelJob(job.id)
    activeJob.value = updated
    showToast(
      updated?.status === 'running' ? '已请求取消，正在停止…' : '任务已取消',
      'info'
    )
  } catch (error) {
    showToast(errorTextOf(error), 'error')
  } finally {
    canceling.value = false
  }
}

function openDuplicate() {
  const id = duplicate.value.existingId
  duplicate.value.open = false
  if (id) navigate(`/papers/${id}/read`)
}

async function doDelete() {
  if (!activePaper.value?.id || deleting.value) return
  deleting.value = true
  try {
    await deletePaper(activePaper.value.id)
    resetState()
    showToast('论文已删除', 'success')
  } catch (error) {
    showToast(errorTextOf(error), 'error')
  } finally {
    deleting.value = false
    deleteDialogOpen.value = false
  }
}

function resetState() {
  stopJobWatcher()
  stopPaperPolling()
  forgetLastPaper()
  activePaper.value = null
  activeJob.value = null
  jobPollError.value = null
  selectedFile.value = null
  uploadPercent.value = 0
  pageError.value = null
  lastWatchedJobId = null
}

function startReading() {
  if (!activePaper.value?.id) return
  navigate(`/papers/${activePaper.value.id}/read`)
}

function retryPage() {
  if (typeof lastAction === 'function') {
    lastAction()
  } else {
    pageError.value = null
  }
}

function retryJobPolling() {
  if (lastWatchedJobId) {
    watchJob({ job_id: lastWatchedJobId })
    jobPollError.value = null
  }
}

watch(
  () => route.query.url,
  (value) => {
    if (value) {
      tab.value = 'url'
      prefillUrl.value = value
    }
  }
)

/**
 * 进入上传页时恢复上次导入的论文：重新拉取 detail 与 latest_jobs，
 * 若仍有进行中的解析/翻译任务则继续轮询；终态论文只展示最终状态。
 */
async function restoreLastPaper() {
  let id = ''
  try {
    id = sessionStorage.getItem(LAST_PAPER_KEY) || ''
  } catch {
    id = ''
  }
  if (!id) return
  try {
    const detail = await getPaper(id)
    if (route.name !== 'upload') return
    activePaper.value = detail
    pageError.value = null
    const jobs = detail.latest_jobs || {}
    const active = [jobs.url_import, jobs.parse, jobs.translate].find(
      (job) => job && isActiveJob(job.status)
    )
    if (active?.id) {
      watchJob({ job_id: active.id, status: active.status })
    }
    startPaperPolling()
  } catch (error) {
    if (error?.code === 'PAPER_NOT_FOUND') forgetLastPaper()
  }
}

onMounted(() => {
  // URL 预填场景无需额外动作，表单会读取 prefill
  restoreLastPaper()
})

onBeforeUnmount(() => {
  stopJobWatcher()
  stopPaperPolling()
})
</script>

<template>
  <div class="page upload-page">
    <header class="page-header">
      <div>
        <h1 class="page-title">新建阅读</h1>
        <p class="page-subtitle">
          导入 PDF / DOCX 或论文地址；解析完成后即可开始阅读，翻译会在后台继续补齐。
        </p>
      </div>
      <a class="btn btn-ghost" href="#/papers">查看我的论文</a>
    </header>

    <div class="upload-tabs" role="tablist" aria-label="导入方式">
      <button
        type="button"
        role="tab"
        class="upload-tab"
        :class="{ 'is-active': tab === 'file' }"
        :aria-selected="tab === 'file' ? 'true' : 'false'"
        @click="tab = 'file'"
      >
        上传文件
      </button>
      <button
        type="button"
        role="tab"
        class="upload-tab"
        :class="{ 'is-active': tab === 'url' }"
        :aria-selected="tab === 'url' ? 'true' : 'false'"
        @click="tab = 'url'"
      >
        在线论文地址
      </button>
    </div>

    <section v-show="tab === 'file'" class="card upload-panel" role="tabpanel" aria-label="上传文件">
      <div class="upload-panel-main">
        <DropZone
          :max-pdf-mb="limits.maxPdfMb"
          :max-docx-mb="limits.maxDocxMb"
          :selected-file="selectedFile"
          :disabled="uploading"
          @file="onFile"
        />

        <div v-if="selectedFile" class="file-info">
          <div class="file-info-main">
            <span class="file-info-name">{{ selectedFile.name }}</span>
            <span class="file-info-meta">
              {{ selectedFile.name.split('.').pop()?.toUpperCase() }} ·
              {{ formatFileSize(selectedFile.size) }}
            </span>
          </div>
          <button
            type="button"
            class="btn btn-primary"
            :disabled="uploading"
            @click="startUpload"
          >
            {{ uploading ? '上传中…' : '开始上传' }}
          </button>
        </div>

        <div v-if="uploading" class="upload-progress">
          <ProgressBar
            :value="uploadPercent"
            label="文件上传进度"
            show-value
          />
          <p class="field-hint">正在上传文件，请保持页面打开；上传完成后会自动开始解析。</p>
        </div>
      </div>

      <aside class="upload-mascot" aria-hidden="true">
        <LocalNailong
          name="02"
          fallback="/brand/mascot-hello.svg"
          :width="132"
          :height="140"
          class="upload-mascot-img"
        />
        <p class="upload-mascot-bubble">把论文交给我吧，拖进来或点一下都能开始。</p>
      </aside>
    </section>

    <section v-show="tab === 'url'" class="card upload-panel" role="tabpanel" aria-label="在线论文地址">
      <UrlImportForm
        :prefill="prefillUrl"
        :busy="importBusy"
        :disabled="uploading"
        @submit="submitUrl"
      />
    </section>

    <ErrorState
      v-if="pageError"
      title="导入没有成功"
      :message="pageError"
      retry-text="重新尝试"
      @retry="retryPage"
    />

    <ErrorState
      v-if="jobPollError"
      compact
      title="任务状态查询失败"
      :message="jobPollError"
      retry-text="重新查询"
      @retry="retryJobPolling"
    />

    <JobProgress
      v-if="activePaper"
      :job="activeJob"
      :paper="activePaper"
      :canceling="canceling"
      @reading="startReading"
      @retry="retryActive"
      @cancel="cancelActive"
      @delete="deleteDialogOpen = true"
    />

    <p class="upload-footnote">
      任务在后台继续执行；离开本页不会取消任务，可在“我的论文”查看进度。前端校验仅作友好提示，真实校验以后端为准。
    </p>

    <ConfirmDialog
      v-model:open="duplicate.open"
      title="发现重复论文"
      confirm-text="打开已有论文"
      cancel-text="取消"
      @confirm="openDuplicate"
    >
      <p>
        这篇论文已经导入过：<strong>{{ duplicate.title }}</strong><template v-if="duplicate.importedAt">（导入时间 {{ formatDateTime(duplicate.importedAt) }}）。</template><template v-else>。</template>
      </p>
      <p>为避免重复创建，请直接打开已有论文继续阅读。</p>
    </ConfirmDialog>

    <ConfirmDialog
      v-model:open="deleteDialogOpen"
      title="删除论文"
      confirm-text="删除"
      danger
      :busy="deleting"
      @confirm="doDelete"
    >
      <p>
        将删除论文 <strong>{{ activePaper?.title || '未命名论文' }}</strong> 的原始文件、解析结果、译文与图片资源，且不可恢复。
      </p>
      <p>按当前版本规则，该论文中已收藏的单词将一并删除。</p>
    </ConfirmDialog>
  </div>
</template>

<style scoped>
.upload-page {
  max-width: var(--layout-form-max);
  display: flex;
  flex-direction: column;
  gap: var(--space-5);
}

.upload-mascot {
  flex: 0 0 auto;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-2);
  width: 132px;
  margin: 0;
}

.upload-mascot-img {
  flex: 0 0 auto;
  width: 132px;
  height: auto;
}

.upload-mascot-bubble {
  padding: var(--space-2) var(--space-3);
  background: var(--color-mascot-surface);
  border: 1px solid var(--color-mascot-border);
  border-radius: var(--radius-lg);
  color: var(--color-text-secondary);
  font-size: var(--font-size-xs);
  line-height: 1.6;
  text-align: center;
}

@media (min-width: 768px) and (max-width: 1023px) {
  .upload-mascot {
    width: 104px;
  }

  .upload-mascot-img {
    width: 104px;
  }
}

.upload-tabs {
  display: inline-flex;
  gap: var(--space-1);
  padding: 3px;
  border-radius: var(--radius-lg);
  background: var(--color-bg-sunken);
  width: fit-content;
}

.upload-tab {
  padding: var(--space-2) var(--space-4);
  border-radius: var(--radius-md);
  background: transparent;
  color: var(--color-text-secondary);
  font-size: var(--font-size-sm);
  font-weight: var(--font-weight-medium);
  cursor: pointer;
}

.upload-tab.is-active {
  background: var(--color-bg-surface);
  color: var(--color-primary);
  font-weight: var(--font-weight-semibold);
  box-shadow: var(--shadow-sm);
}

.upload-panel {
  display: flex;
  flex-direction: row;
  align-items: flex-start;
  gap: var(--space-6);
}

.upload-panel-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}

.file-info {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--color-border-subtle);
  border-radius: var(--radius-md);
  background: var(--color-bg-subtle);
  flex-wrap: wrap;
}

.file-info-main {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.file-info-name {
  font-weight: var(--font-weight-medium);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.file-info-meta {
  font-size: var(--font-size-xs);
  color: var(--color-text-tertiary);
}

.upload-progress {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

.upload-footnote {
  font-size: var(--font-size-xs);
  color: var(--color-text-tertiary);
  line-height: 1.7;
}

@media (max-width: 767px) {
  .upload-page {
    padding-bottom: calc(var(--space-8) + env(safe-area-inset-bottom, 0px));
  }

  .upload-panel {
    flex-direction: column;
    gap: var(--space-4);
  }

  .upload-mascot {
    display: none;
  }

  .upload-mascot-img {
    width: 80px;
  }

  .upload-mascot-bubble {
    text-align: left;
  }

  .upload-tabs {
    width: 100%;
  }

  .upload-tab {
    flex: 1;
    height: 44px;
  }

  .file-info {
    flex-direction: column;
    align-items: stretch;
  }

  .file-info .btn {
    width: 100%;
  }

  .upload-progress :deep(.progressbar-track) {
    height: 6px;
  }
}
</style>

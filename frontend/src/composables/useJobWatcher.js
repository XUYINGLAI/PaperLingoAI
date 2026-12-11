import { getCurrentInstance, onBeforeUnmount } from 'vue'
import { getJob, cancelJob } from '../api/jobs.js'
import { app } from '../stores/app.js'

/**
 * 统一任务轮询（契约 5.3）：
 * - 间隔：起步 1s（可参考 /meta.polling_interval_seconds），10s 后 2s，30s 后 3s，上限 5s；
 * - 页面隐藏时暂停，恢复可见立即查询一次；
 * - 终态 succeeded/failed/canceled 停止；
 * - 连续失败 2 次退避、5 次报错并允许手动重试；
 * - stop() 清理定时器，组件卸载自动 stop。
 *
 * @param {Object} options
 * @param {string} options.jobId 任务 ID
 * @param {(job:Object)=>void} [options.onUpdate] 每次拿到任务
 * @param {(job:Object)=>void} [options.onDone] 终态
 * @param {(error:Error)=>void} [options.onError] 连续失败达到上限 / 轮询不可恢复
 */
export function useJobWatcher(options) {
  const { jobId, onUpdate, onDone, onError } = options

  const TERMINAL = ['succeeded', 'failed', 'canceled']

  const state = {
    stopped: false,
    timer: null,
    failures: 0,
    startedAt: Date.now(),
    waitingVisible: false,
    lastJob: null,
  }

  /** 起始间隔：meta 建议值（秒）可用时采用，否则 1s */
  function baseDelay() {
    const metaSeconds = Number(app.meta?.polling_interval_seconds)
    if (Number.isFinite(metaSeconds) && metaSeconds > 0) {
      return Math.min(Math.max(1000, metaSeconds * 1000), 3000)
    }
    return 1000
  }

  /** 按已运行时长选择间隔 */
  function delayForElapsed(elapsed) {
    if (elapsed < 10_000) return baseDelay()
    if (elapsed < 30_000) return 2000
    if (elapsed < 60_000) return 3000
    return 5000
  }

  function clearTimer() {
    if (state.timer) {
      clearTimeout(state.timer)
      state.timer = null
    }
  }

  function schedule() {
    if (state.stopped) return
    clearTimer()
    const elapsed = Date.now() - state.startedAt
    let delay = delayForElapsed(elapsed)
    // 连续失败退避
    if (state.failures >= 2) {
      delay = Math.min(delay * 2 ** (state.failures - 1), 15_000)
    }
    state.timer = setTimeout(tick, delay)
  }

  async function tick() {
    if (state.stopped) return
    // 页面隐藏时暂停轮询，等待 visibilitychange 唤醒
    if (typeof document !== 'undefined' && document.visibilityState === 'hidden') {
      state.waitingVisible = true
      return
    }
    state.waitingVisible = false

    try {
      const job = await getJob(jobId)
      if (state.stopped) return
      state.failures = 0
      state.lastJob = job
      if (onUpdate) onUpdate(job)
      if (TERMINAL.includes(job?.status)) {
        stop()
        if (onDone) onDone(job)
        return
      }
      schedule()
    } catch (error) {
      if (state.stopped) return
      state.failures += 1
      if (state.failures >= 5) {
        stop()
        if (onError) onError(error)
        return
      }
      schedule()
    }
  }

  function handleVisibility() {
    if (state.stopped) return
    if (document.visibilityState === 'visible') {
      if (state.waitingVisible) tick()
    } else {
      // 隐藏时暂停：清掉待执行定时器，并标记恢复可见后立即查询一次
      state.waitingVisible = true
      clearTimer()
    }
  }

  function stop() {
    state.stopped = true
    clearTimer()
    if (typeof document !== 'undefined') {
      document.removeEventListener('visibilitychange', handleVisibility)
    }
  }

  /** 连续失败停止后，允许用户手动重试轮询 */
  function retry() {
    if (typeof document !== 'undefined' && !state.stopped) {
      document.removeEventListener('visibilitychange', handleVisibility)
    }
    state.stopped = false
    state.failures = 0
    state.startedAt = Date.now()
    state.waitingVisible = false
    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', handleVisibility)
    }
    tick()
  }

  /** 取消任务（协作式取消；running 时后端会进入“正在停止”） */
  async function cancel() {
    return cancelJob(jobId)
  }

  function start() {
    state.startedAt = Date.now()
    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', handleVisibility)
    }
    tick()
  }

  start()

  // 组件卸载时自动停止，避免定时器泄漏
  if (getCurrentInstance()) {
    onBeforeUnmount(stop)
  }

  return {
    stop,
    retry,
    cancel,
    getLastJob: () => state.lastJob,
    isStopped: () => state.stopped,
  }
}

/** 任务是否处于活跃状态 */
export function isActiveJob(status) {
  return status === 'queued' || status === 'running'
}

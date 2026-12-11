import { request } from './http.js'

/** 任务查询（轮询用） */
export function getJob(id) {
  return request(`/jobs/${encodeURIComponent(id)}`)
}

/** 重试失败/取消的任务，返回 JobRef */
export function retryJob(id) {
  return request(`/jobs/${encodeURIComponent(id)}/retry`, { method: 'POST' })
}

/** 取消排队中/运行中的任务，返回最新 Job */
export function cancelJob(id) {
  return request(`/jobs/${encodeURIComponent(id)}/cancel`, { method: 'POST' })
}

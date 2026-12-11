import { request } from './http.js'

/**
 * 运行配置：认证模式、上传限制、建议轮询间隔。
 * 后端不可达时应静默降级，不阻塞页面。
 */
export function getMeta() {
  return request('/meta')
}

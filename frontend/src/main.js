import { createApp } from 'vue'
import App from './App.vue'
import './styles/tokens.css'
import './styles/base.css'
import './styles/reader.css'
import './styles/mascot.css'

/**
 * 应用入口：挂载根组件，引入设计令牌与基础/阅读页样式。
 * 阅读页样式全局引入，保证静态结构完整；组件内样式使用 scoped 隔离。
 */
createApp(App).mount('#app')

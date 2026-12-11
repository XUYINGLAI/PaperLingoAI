<script setup>
import { computed, onMounted } from 'vue'
import { route, initRouter } from './router.js'
import { bootApp } from './stores/app.js'
import AppShell from './components/AppShell.vue'
import Toast from './components/common/Toast.vue'
import DashboardView from './views/DashboardView.vue'
import UploadView from './views/UploadView.vue'
import PaperListView from './views/PaperListView.vue'
import ReaderView from './views/ReaderView.vue'
import VocabularyView from './views/VocabularyView.vue'
import ReviewView from './views/ReviewView.vue'
import SettingsView from './views/SettingsView.vue'
import NotFoundView from './views/NotFoundView.vue'

/**
 * 根组件：hash 路由分派。
 * - 阅读页为沉浸式，不套全局导航（AppShell）；
 * - 其他页面使用 AppShell（桌面左侧导航 / 平板抽屉 / 移动底部标签栏）；
 * - 全局 Toast 挂在根节点，供所有页面复用。
 */

const VIEWS = {
  dashboard: DashboardView,
  upload: UploadView,
  papers: PaperListView,
  reader: ReaderView,
  vocabulary: VocabularyView,
  review: ReviewView,
  settings: SettingsView,
  notFound: NotFoundView,
}

// 在首次渲染前解析 hash，避免闪一下首页
initRouter()

const currentView = computed(() => VIEWS[route.name] || NotFoundView)
const immersive = computed(() => route.name === 'reader')
const viewKey = computed(() =>
  route.name === 'reader' ? `reader-${route.params.id}` : route.name
)

onMounted(() => {
  bootApp()
})
</script>

<template>
  <Toast />

  <template v-if="immersive">
    <component :is="currentView" :key="viewKey" />
  </template>
  <AppShell v-else>
    <component :is="currentView" :key="viewKey" />
  </AppShell>
</template>

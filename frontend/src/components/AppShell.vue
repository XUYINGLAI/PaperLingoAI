<script setup>
import { ref, watch } from 'vue'
import { route } from '../router.js'

/**
 * 全局外壳（非阅读页）：
 * - ≥1024px：左侧固定导航 + 主内容区；
 * - 768–1023px：顶栏 + 抽屉导航；
 * - <768px：顶栏精简 + 底部标签栏。
 * 阅读页为沉浸式，不经过 AppShell（由 App.vue 直出）。
 */

const navItems = [
  { name: 'dashboard', label: '首页', href: '#/', icon: '◱' },
  { name: 'papers', label: '我的论文', href: '#/papers', icon: '▤' },
  { name: 'vocabulary', label: '我的词库', href: '#/vocabulary', icon: '☰' },
  { name: 'review', label: '单词复习', href: '#/review', icon: '↻' },
  { name: 'settings', label: '设置', href: '#/settings', icon: '⚙' },
]

const bottomItems = navItems

const drawerOpen = ref(false)

watch(
  () => route.fullPath,
  () => {
    drawerOpen.value = false
  }
)

/** 键盘跳过链接：避免用 #锚点破坏 hash 路由 */
function focusMain(event) {
  event.currentTarget?.blur?.()
  const main = document.getElementById('main-content')
  if (main) {
    main.focus()
    main.scrollIntoView({ block: 'start' })
  }
}
</script>

<template>
  <button type="button" class="skip-link" @click="focusMain">跳到主内容</button>

  <div class="shell">
    <!-- 平板/移动顶栏 -->
    <header class="shell-topbar">
      <button
        type="button"
        class="icon-btn shell-hamburger"
        aria-label="打开导航菜单"
        @click="drawerOpen = true"
      >
        ☰
      </button>
      <a class="shell-logo shell-logo--topbar" href="#/" aria-label="PaperLingo AI 首页">
        <span class="shell-logo-mark" aria-hidden="true">P</span>
        <span class="shell-logo-text">PaperLingo</span>
      </a>
      <a class="btn btn-primary btn-sm" href="#/upload">新建阅读</a>
    </header>

    <!-- 桌面左侧导航 -->
    <aside class="shell-nav" aria-label="全局导航">
      <div class="shell-nav-inner">
        <a class="shell-logo" href="#/" aria-label="PaperLingo AI 首页">
          <span class="shell-logo-mark" aria-hidden="true">P</span>
          <span class="shell-logo-text">PaperLingo<small>AI</small></span>
        </a>
        <a class="btn btn-primary btn-block shell-cta" href="#/upload">＋ 新建阅读</a>
        <nav class="shell-nav-links" aria-label="主导航">
          <a
            v-for="item in navItems"
            :key="item.name"
            class="shell-nav-link"
            :class="{ 'is-active': route.name === item.name }"
            :href="item.href"
            :aria-current="route.name === item.name ? 'page' : undefined"
          >
            <span class="shell-nav-icon" aria-hidden="true">{{ item.icon }}</span>
            {{ item.label }}
          </a>
        </nav>
        <p class="shell-nav-footer">论文双语阅读 · MVP v0.1.0</p>
      </div>
    </aside>

    <!-- 平板抽屉导航 -->
    <div v-if="drawerOpen" class="shell-drawer-mask" @click="drawerOpen = false" />
    <nav v-if="drawerOpen" class="shell-drawer" aria-label="主导航">
      <div class="shell-drawer-header">
        <span class="shell-logo-text">导航</span>
        <button type="button" class="icon-btn" aria-label="关闭导航菜单" @click="drawerOpen = false">
          ✕
        </button>
      </div>
      <a
        v-for="item in navItems"
        :key="item.name"
        class="shell-drawer-link"
        :class="{ 'is-active': route.name === item.name }"
        :href="item.href"
      >
        <span aria-hidden="true">{{ item.icon }}</span>
        {{ item.label }}
      </a>
      <a class="btn btn-primary btn-block" href="#/upload">＋ 新建阅读</a>
    </nav>

    <!-- 主内容 -->
    <main id="main-content" class="shell-main" tabindex="-1">
      <slot />
    </main>

    <!-- 移动底部标签栏 -->
    <nav class="shell-bottomnav" aria-label="底部导航">
      <a
        v-for="item in bottomItems"
        :key="item.name"
        class="shell-bottom-link"
        :class="{ 'is-active': route.name === item.name }"
        :href="item.href"
        :aria-current="route.name === item.name ? 'page' : undefined"
      >
        <span class="shell-bottom-icon" aria-hidden="true">{{ item.icon }}</span>
        <span>{{ item.label }}</span>
      </a>
    </nav>
  </div>
</template>

<style scoped>
.shell {
  min-height: 100vh;
  background-color: var(--color-bg-canvas);
  background-image: url('/brand/pattern-scales.svg');
  background-size: 120px 120px;
}

@media (min-width: 1024px) {
  .shell {
    background-attachment: fixed;
  }
}

@media (max-width: 767px) {
  .shell {
    background-image: none;
  }
}

/* ---------- 顶栏（<1024 显示） ---------- */
.shell-topbar {
  display: none;
  position: sticky;
  top: 0;
  z-index: var(--z-sticky);
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  height: 56px;
  padding: 0 var(--space-4);
  background: var(--color-bg-surface);
  border-bottom: 1px solid var(--color-border-subtle);
}

.shell-hamburger {
  display: none;
}

/* ---------- 左侧导航（≥1024） ---------- */
.shell-nav {
  position: fixed;
  inset: 0 auto 0 0;
  width: var(--layout-nav);
  background: var(--color-bg-surface);
  border-right: 1px solid var(--color-border-subtle);
  z-index: var(--z-sticky);
}

.shell-nav-inner {
  display: flex;
  flex-direction: column;
  height: 100%;
  padding: var(--space-5) var(--space-4);
  gap: var(--space-5);
}

.shell-logo {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  color: var(--color-text-primary);
  text-decoration: none;
  font-weight: var(--font-weight-semibold);
  font-size: var(--font-size-lg);
}

.shell-logo:hover {
  text-decoration: none;
}

.shell-logo-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: var(--radius-md);
  background: var(--color-brand-yellow);
  color: var(--color-brand-ink);
  border: 1px solid var(--color-brand-yellow-deep);
  font-family: var(--font-family-serif-en);
  font-size: var(--font-size-lg);
}

.shell-logo-text small {
  margin-left: 4px;
  font-size: var(--font-size-2xs);
  color: var(--color-text-tertiary);
  font-weight: var(--font-weight-regular);
}

.shell-cta {
  height: 36px;
}

.shell-nav-links {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
}

.shell-nav-link {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-2) var(--space-3);
  border-radius: var(--radius-md);
  color: var(--color-text-secondary);
  text-decoration: none;
  font-size: var(--font-size-sm);
  border-left: 3px solid transparent;
}

.shell-nav-link:hover {
  background: var(--color-bg-subtle);
  color: var(--color-text-primary);
  text-decoration: none;
}

.shell-nav-link.is-active {
  background: var(--color-brand-yellow);
  color: var(--color-brand-ink);
  border-left: 6px solid var(--color-brand-yellow-deep);
  border-radius: 0 var(--radius-md) var(--radius-md) 0;
  font-weight: var(--font-weight-semibold);
}

.shell-nav-icon {
  width: 18px;
  text-align: center;
}

.shell-nav-footer {
  margin-top: auto;
  font-size: var(--font-size-2xs);
  color: var(--color-text-tertiary);
}

/* ---------- 主内容 ---------- */
.shell-main {
  margin-left: var(--layout-nav);
  min-height: 100vh;
  outline: none;
}

/* ---------- 抽屉 ---------- */
.shell-drawer-mask {
  display: none;
}

.shell-drawer {
  display: none;
}

.shell-bottomnav {
  display: none;
}

/* ---------- 响应式 ---------- */
@media (max-width: 1023px) {
  .shell-topbar {
    display: flex;
  }

  .shell-hamburger {
    display: inline-flex;
  }

  .shell-nav {
    display: none;
  }

  .shell-main {
    margin-left: 0;
    padding-top: var(--space-2);
  }

  .shell-drawer-mask {
    display: block;
    position: fixed;
    inset: 0;
    z-index: var(--z-drawer);
    background: var(--color-overlay);
  }

  .shell-drawer {
    display: flex;
    flex-direction: column;
    gap: var(--space-1);
    position: fixed;
    top: 0;
    left: 0;
    bottom: 0;
    z-index: calc(var(--z-drawer) + 1);
    width: min(300px, 84vw);
    padding: var(--space-4);
    background: var(--color-bg-surface);
    border-right: 1px solid var(--color-border-subtle);
    box-shadow: var(--shadow-lg);
    overflow-y: auto;
  }

  .shell-drawer-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: var(--space-1) var(--space-2) var(--space-3);
    font-weight: var(--font-weight-semibold);
  }

  .shell-drawer-link {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    padding: var(--space-3);
    border-radius: var(--radius-md);
    color: var(--color-text-primary);
    text-decoration: none;
    font-size: var(--font-size-md);
  }

  .shell-drawer-link.is-active {
    background: var(--color-primary-subtle);
    color: var(--color-primary);
    font-weight: var(--font-weight-semibold);
  }
}

@media (max-width: 767px) {
  .shell-hamburger {
    display: none;
  }

  .shell-main {
    padding-bottom: 72px;
  }

  .shell-bottomnav {
    display: flex;
    position: fixed;
    left: 0;
    right: 0;
    bottom: 0;
    z-index: var(--z-sticky);
    background: var(--color-bg-surface);
    border-top: 1px solid var(--color-border-subtle);
    padding: var(--space-1) var(--space-1) calc(var(--space-1) + env(safe-area-inset-bottom, 0px));
  }

  .shell-bottom-link {
    flex: 1;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 2px;
    padding: var(--space-1);
    color: var(--color-text-tertiary);
    text-decoration: none;
    font-size: var(--font-size-2xs);
    border-radius: var(--radius-sm);
  }

  .shell-bottom-link.is-active {
    color: var(--color-brand-ink);
    background: var(--color-brand-yellow-soft);
    font-weight: var(--font-weight-semibold);
    border-radius: var(--radius-sm);
  }

  .shell-bottom-icon {
    font-size: var(--font-size-md);
    line-height: 1;
  }
}
</style>

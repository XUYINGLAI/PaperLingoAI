<script setup>
import { ref } from 'vue'
import ConfirmDialog from '../components/common/ConfirmDialog.vue'
import { app, saveSettings, resetSettings } from '../stores/app.js'

/**
 * 设置：
 * - 阅读偏好（默认模式/排布/字号/主题）修改即时保存到 localStorage；
 * - 本版只验收浅色主题（P5），不宣称深色已验收；
 * - 数据与隐私说明：发送给第三方模型的内容与不发送的内容；
 * - 不做术语管理 UI（P6）；
 * - 关于区展示版本号。
 */

const resetDialogOpen = ref(false)

const MODES = [
  { value: 'bilingual', label: '双语（默认）' },
  { value: 'original', label: '仅原文' },
  { value: 'translation', label: '仅译文' },
]

const LAYOUTS = [
  { value: 'stacked', label: '上下（默认）' },
  { value: 'side', label: '左右' },
]

function setMode(value) {
  saveSettings({ mode: value })
}

function setLayout(value) {
  saveSettings({ layout: value })
}

function onFontInput(event) {
  const value = Number(event.target.value)
  app.settings.fontSize = Math.min(22, Math.max(15, value))
}

function persistFont() {
  saveSettings({ fontSize: app.settings.fontSize })
}

function setTheme(event) {
  saveSettings({ theme: event.target.value })
}

function confirmReset() {
  resetSettings()
  resetDialogOpen.value = false
}
</script>

<template>
  <div class="page settings-page">
    <header class="page-header">
      <div>
        <h1 class="page-title">设置</h1>
        <p class="page-subtitle">修改即时生效并自动保存；阅读页会读取同一份偏好。</p>
      </div>
    </header>

    <section class="card settings-section" aria-labelledby="settings-reading">
      <h2 id="settings-reading" class="settings-section-title">阅读偏好</h2>

      <fieldset class="setting-fieldset">
        <legend class="setting-label">默认阅读模式</legend>
        <p class="setting-desc">进入阅读页时默认使用的模式（阅读页内可随时切换）。</p>
        <div class="radio-row">
          <label v-for="item in MODES" :key="item.value" class="radio-option">
            <input
              type="radio"
              name="reading-mode"
              :value="item.value"
              :checked="app.settings.mode === item.value"
              @change="setMode(item.value)"
            />
            <span>{{ item.label }}</span>
          </label>
        </div>
      </fieldset>

      <fieldset class="setting-fieldset">
        <legend class="setting-label">默认排布</legend>
        <p class="setting-desc">上下或左右排布；左右排布仅在双语模式下可用，窗口过窄时会临时回退为上下。</p>
        <div class="radio-row">
          <label v-for="item in LAYOUTS" :key="item.value" class="radio-option">
            <input
              type="radio"
              name="reading-layout"
              :value="item.value"
              :checked="app.settings.layout === item.value"
              @change="setLayout(item.value)"
            />
            <span>{{ item.label }}</span>
          </label>
        </div>
      </fieldset>

      <div class="setting-fieldset">
        <label class="setting-label" for="settings-font-size">正文字号</label>
        <p class="setting-desc">范围 15–22px，默认 17px；图注字号固定，不随正文放大。</p>
        <div class="font-size-row">
          <input
            id="settings-font-size"
            class="font-range"
            type="range"
            min="15"
            max="22"
            step="1"
            :value="app.settings.fontSize"
            @input="onFontInput"
            @change="persistFont"
          />
          <output class="font-size-value tabular" for="settings-font-size">
            {{ app.settings.fontSize }}px
          </output>
        </div>
        <p class="setting-preview" :style="{ fontSize: `${app.settings.fontSize}px` }">
          The proposed model achieves state-of-the-art performance.
        </p>
      </div>

      <div class="setting-fieldset">
        <label class="setting-label" for="settings-theme">主题</label>
        <p class="setting-desc">
          本版只验收浅色主题；深色主题将在后续版本提供，当前即使选择“跟随系统”也使用浅色。
        </p>
        <select
          id="settings-theme"
          class="select settings-select"
          :value="app.settings.theme"
          @change="setTheme"
        >
          <option value="light">浅色（本版默认）</option>
          <option value="system">跟随系统（当前仍渲染浅色）</option>
        </select>
      </div>

      <div class="settings-footer">
        <button type="button" class="btn btn-secondary" @click="resetDialogOpen = true">
          恢复默认阅读设置
        </button>
      </div>
    </section>

    <section class="card settings-section" aria-labelledby="settings-privacy">
      <h2 id="settings-privacy" class="settings-section-title">数据与隐私</h2>
      <ul class="privacy-list">
        <li>
          <strong>发送给第三方模型服务（DeepSeek）的内容：</strong>
          论文正文的文本段落、章节上下文与术语配置，用于生成译文与单词释义。
        </li>
        <li>
          <strong>不会发送的内容：</strong>
          原始文件本身、图片像素、账号密码。
        </li>
        <li>
          第三方模型服务对数据保密的能力取决于其服务条款，本产品不作未经验证的承诺。
        </li>
        <li>
          当前为单用户模式：不提供注册/登录界面，所有数据归属本机固定用户。
        </li>
        <li>
          术语解释仅在本版阅读页展示；本版不提供术语管理界面。
        </li>
      </ul>
    </section>

    <section class="card settings-section" aria-labelledby="settings-about">
      <h2 id="settings-about" class="settings-section-title">关于</h2>
      <dl class="about-list">
        <div class="about-row">
          <dt>产品版本</dt>
          <dd>PaperLingo AI · MVP v0.1.0</dd>
        </div>
        <div class="about-row">
          <dt>实施契约</dt>
          <dd>实施契约 v1.0（CONTRACT-PaperLingo-001）</dd>
        </div>
        <div class="about-row">
          <dt>前端技术栈</dt>
          <dd>Vue 3 + Vite（无第三方 UI 组件库）</dd>
        </div>
        <div class="about-row">
          <dt>接口版本</dt>
          <dd>API v1 · 单用户模式</dd>
        </div>
      </dl>
    </section>

    <ConfirmDialog
      v-model:open="resetDialogOpen"
      title="恢复默认阅读设置"
      confirm-text="恢复默认"
      danger
      @confirm="confirmReset"
    >
      <p>将把默认模式、排布、字号与主题恢复为默认值。该操作只影响阅读偏好，不影响词库与术语。</p>
    </ConfirmDialog>
  </div>
</template>

<style scoped>
.settings-page {
  max-width: var(--layout-settings-max);
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}

.settings-section {
  display: flex;
  flex-direction: column;
  gap: var(--space-5);
}

.settings-section-title {
  font-size: var(--font-size-lg);
  font-weight: var(--font-weight-semibold);
}

.setting-fieldset {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  border: 0;
  padding: 0;
  margin: 0;
}

.setting-label {
  font-size: var(--font-size-sm);
  font-weight: var(--font-weight-medium);
  color: var(--color-text-primary);
}

.setting-desc {
  font-size: var(--font-size-xs);
  color: var(--color-text-tertiary);
  line-height: 1.6;
}

.radio-row {
  display: flex;
  gap: var(--space-2);
  flex-wrap: wrap;
}

.radio-option {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--color-border-default);
  border-radius: var(--radius-md);
  background: var(--color-bg-surface);
  font-size: var(--font-size-sm);
  cursor: pointer;
}

.radio-option:has(input:checked) {
  border-color: var(--color-primary);
  background: var(--color-primary-subtle);
  color: var(--color-primary);
  font-weight: var(--font-weight-medium);
}

.radio-option input {
  accent-color: var(--color-primary);
}

.font-size-row {
  display: flex;
  align-items: center;
  gap: var(--space-3);
}

.font-range {
  width: 240px;
  accent-color: var(--color-primary);
}

.font-size-value {
  font-size: var(--font-size-sm);
  color: var(--color-text-secondary);
  min-width: 48px;
}

.setting-preview {
  margin-top: var(--space-1);
  padding: var(--space-3);
  border-radius: var(--radius-md);
  background: var(--color-bg-subtle);
  font-family: var(--font-family-serif-en);
  line-height: 1.75;
  color: var(--color-text-primary);
}

.settings-select {
  max-width: 320px;
}

.settings-footer {
  display: flex;
  justify-content: flex-end;
  border-top: 1px solid var(--color-border-subtle);
  padding-top: var(--space-4);
}

.privacy-list {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  font-size: var(--font-size-sm);
  color: var(--color-text-secondary);
  line-height: 1.7;
}

.privacy-list li {
  position: relative;
  padding-left: var(--space-4);
}

.privacy-list li::before {
  content: "";
  position: absolute;
  left: 0;
  top: 10px;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--color-primary-border);
}

.privacy-list strong {
  color: var(--color-text-primary);
}

.about-list {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  margin: 0;
}

.about-row {
  display: flex;
  gap: var(--space-4);
  font-size: var(--font-size-sm);
}

.about-row dt {
  flex: 0 0 96px;
  color: var(--color-text-tertiary);
}

.about-row dd {
  margin: 0;
  color: var(--color-text-primary);
}

@media (max-width: 767px) {
  .font-range {
    width: 160px;
  }

  .about-row {
    flex-direction: column;
    gap: 2px;
  }
}
</style>

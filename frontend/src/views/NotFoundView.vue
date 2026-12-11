<script setup>
/**
 * 404 / 路由未匹配页面。
 * 阅读页内的“论文不存在”由 ReaderView 自行处理，不在本页自动跳转。
 */
</script>

<template>
  <div class="page notfound-page">
    <div class="card notfound-card">
      <p class="notfound-code">404</p>
      <h1 class="page-title">页面不存在</h1>
      <p class="notfound-desc">
        你访问的地址不存在，可能链接已失效或输入有误。请返回首页或我的论文继续使用。
      </p>
      <div class="notfound-actions">
        <a class="btn btn-primary" href="#/">返回首页</a>
        <a class="btn btn-secondary" href="#/papers">我的论文</a>
      </div>
    </div>
  </div>
</template>

<style scoped>
.notfound-page {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: calc(100vh - 96px);
}

.notfound-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-3);
  text-align: center;
  padding: var(--space-10) var(--space-8);
  max-width: 520px;
}

.notfound-code {
  font-family: var(--font-family-serif-en);
  font-size: 64px;
  line-height: 1;
  color: var(--color-primary-border);
  font-weight: var(--font-weight-semibold);
}

.notfound-desc {
  font-size: var(--font-size-sm);
  color: var(--color-text-secondary);
  line-height: 1.7;
}

.notfound-actions {
  display: flex;
  gap: var(--space-2);
  flex-wrap: wrap;
  justify-content: center;
}
</style>

<script setup>
import { computed } from 'vue'

/**
 * 表格块：
 * 1. 优先用 table_data.rows（[{text,rowspan,colspan}] 二维数组）渲染 <table>，
 *    首行渲染为 th（scope="col"），支持 rowspan/colspan，容器横向滚动；
 * 2. 无结构化数据但 figure 有图 → 展示回退图；
 * 3. 两者都没有 → 显示原文文本 + “该表无法完整结构化”说明。
 * 表格不进入翻译状态（表注由 caption 块单独渲染）。
 */
const props = defineProps({
  block: { type: Object, required: true },
  paperFileUrl: { type: String, default: '' },
})

const emit = defineEmits(['open-pdf'])

const rows = computed(() => {
  const raw = props.block.table_data?.rows
  if (!Array.isArray(raw)) return []
  return raw.filter((row) => Array.isArray(row) && row.length > 0)
})

const hasRows = computed(() => rows.value.length > 0)
const fallbackFigure = computed(() => props.block.figure || null)
const fallbackUrl = computed(() => fallbackFigure.value?.url || '')
const pageNumber = computed(
  () => fallbackFigure.value?.page_number ?? props.block.page_number ?? null
)

function cellSpan(cell, key) {
  const value = Number(cell?.[key])
  return Number.isFinite(value) && value > 1 ? value : undefined
}

function openPdf() {
  emit('open-pdf', {
    page: pageNumber.value,
    url: fallbackFigure.value?.fallback?.pdf_url || props.paperFileUrl || '',
  })
}
</script>

<template>
  <div class="table-block">
    <template v-if="hasRows">
      <div class="table-scroll">
        <table class="reader-table">
          <tbody>
            <tr v-for="(row, rowIndex) in rows" :key="rowIndex">
              <template v-for="(cell, cellIndex) in row" :key="cellIndex">
                <th
                  v-if="rowIndex === 0"
                  scope="col"
                  :rowspan="cellSpan(cell, 'rowspan')"
                  :colspan="cellSpan(cell, 'colspan')"
                >
                  {{ cell?.text ?? '' }}
                </th>
                <td
                  v-else
                  :rowspan="cellSpan(cell, 'rowspan')"
                  :colspan="cellSpan(cell, 'colspan')"
                >
                  {{ cell?.text ?? '' }}
                </td>
              </template>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="table-note">表格结构保持不变，数字与单位按原文展示。</p>
    </template>

    <template v-else-if="fallbackUrl">
      <div class="table-fallback">
        <img class="table-fallback-img" :src="fallbackUrl" alt="表格原图" loading="lazy" decoding="async" />
      </div>
      <p class="table-note">该表无法完整结构化，已展示原始表格图片。</p>
    </template>

    <template v-else>
      <pre v-if="block.original_text" class="table-raw">{{ block.original_text }}</pre>
      <div class="table-raw-note">
        <span>该表无法完整结构化，已按原文保留。</span>
        <button
          v-if="pageNumber || paperFileUrl"
          type="button"
          class="btn btn-sm btn-secondary"
          @click="openPdf"
        >
          查看原 PDF 第 {{ pageNumber ?? '?' }} 页
        </button>
      </div>
    </template>
  </div>
</template>

<style scoped>
.table-block {
  margin: 0 0 var(--reader-paragraph-gap);
}

.table-scroll {
  width: 100%;
  overflow-x: auto;
  border: 1px solid var(--color-border-subtle);
  border-radius: var(--radius-sm);
}

.reader-table {
  border-collapse: collapse;
  width: 100%;
  min-width: 480px;
  font-size: var(--font-size-sm);
  line-height: 1.5;
}

.reader-table th,
.reader-table td {
  border: 1px solid var(--color-border-subtle);
  padding: var(--space-2) var(--space-3);
  text-align: left;
  vertical-align: top;
  white-space: pre-wrap;
  color: var(--color-text-primary);
}

.reader-table th {
  background: var(--color-bg-subtle);
  font-weight: var(--font-weight-semibold);
}

.table-note {
  margin-top: var(--space-2);
  font-size: var(--font-size-xs);
  color: var(--color-text-tertiary);
}

.table-fallback {
  padding: var(--space-2);
  border: 1px solid var(--color-border-subtle);
  border-radius: var(--radius-sm);
  overflow-x: auto;
}

.table-fallback-img {
  display: block;
  max-width: 100%;
  height: auto;
  margin: 0 auto;
}

.table-raw {
  margin: 0;
  padding: var(--space-3);
  background: var(--color-bg-sunken);
  border-radius: var(--radius-sm);
  font-family: var(--font-family-mono);
  font-size: var(--font-size-code);
  white-space: pre-wrap;
  overflow-x: auto;
}

.table-raw-note {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  flex-wrap: wrap;
  margin-top: var(--space-2);
  font-size: var(--font-size-xs);
  color: var(--color-text-tertiary);
}
</style>

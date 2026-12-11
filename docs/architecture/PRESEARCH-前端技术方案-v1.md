# PaperLingo AI 前端技术预研方案 v1

> **文档性质**：预研（PRESEARCH），不是最终架构决策，不含产品代码。
> **需求基线**：`docs/PRD/PRD_论文双语阅读与英语学习平台.md`（PRD 1.0，25 章，附需求编号 PRD-001 ~ PRD-015）。
> **编写**：前端开发工程师（Bot 07）｜**日期**：2026-12-08｜**状态**：待架构设计师评审
> **边界说明**：`PROJECT_CONTEXT.md` 中技术栈标注为"倾向、待架构确认"，本文在架构批准前不作为已批准结论；所有依赖引入需另行报批。本文只做技术方案，不含视觉设计（UI/UE 在第二阶段交付）。

---

## 0. 结论摘要

先给结论，细节见后文各章。

| # | 主题 | 结论 |
| --- | --- | --- |
| 1 | 前端技术栈 | Vue 3（Composition API）+ TypeScript + Vite；Element Plus 仅用于管理类界面，阅读正文自研 CSS；PDF.js（pdfjs-dist）负责原版 PDF 视图；KaTeX 渲染公式 |
| 2 | 路由与状态 | vue-router 4（history 模式、阅读页懒加载）；Pinia 模块化 store，按"文档数据 / 阅读器 UI / 词汇"拆域 |
| 3 | 双模式共存 | 「结构化视图（双语/原文/译文）」与「原版 PDF 视图（PDF.js）」是同一个阅读页的两种视图，用 **block_id → page_number 双通道锚点模型** 互相定位；`block_id` 是唯一权威锚点，页码回退、百分比兜底 |
| 4 | 长文档性能 | 分章节渲染窗口 + CSS `content-visibility:auto` 为主；真虚拟滚动只作为极端文档的兜底（依赖需报批）；图片懒加载并预留宽高防抖动；PDF 仅渲染可视页 ±1 |
| 5 | 双语块与锚点 | 每个内容块一个 `<section data-block-id id="block-{block_id}">`，原文/译文同块并列；术语用行内 `<span class="term">`，浮卡用 `position:fixed` + `Teleport` 避免裁剪，滚动即关闭 |
| 6 | 后端契约 | MVP 采用 **轮询**（带退避、页面隐藏暂停）；前端抽象 `JobWatcher` 接口，V1 可无感升级为 SSE；译文术语位置需要契约补充 `term_spans` 偏移 |
| 7 | 风险重点 | 位置不同步、超长段落、公式渲染兜底、移动端三栏塌陷四项已给出缓解方案与验收关注，见第 6 章 |

**前端不做的事**：不持有 DeepSeek Key（PRD 8.1）、不修改图片像素（业务规则 2）、不整体左右分栏（业务规则 4）、不用假数据顶替真实接口。

---

## 1. 工程结构

### 1.1 技术栈与选型理由

| 依赖 | 版本策略 | 用途 | 选型理由 |
| --- | --- | --- | --- |
| Vue 3 | 3.4+，锁 minor | 框架 | PRD 12.1 建议；Composition API 便于把"锚点/滚动/划词"抽成 composable；生态最成熟的中文资料 |
| TypeScript | strict 模式 | 类型 | 前后端契约（第 5 章）都靠 TS 类型落地；后端 Pydantic schema 后续可用 `openapi-typescript` 生成（工具依赖待批） |
| Vite | 5+ | 构建 | 冷启动快、原生 ESM、按路由/依赖分包方便；阅读页与 pdfjs 必须懒加载（第 3 章） |
| vue-router 4 | — | 路由 | 官方路由；history 模式 URL 可直接带 `block_id` 深链 |
| Pinia | — | 状态 | Vue 官方推荐；对比 Vuex：TS 推导更好、无 mutations 样板；对比纯 provide/inject：阅读页三栏跨组件共享文档/进度/浮卡状态，需要集中式 store 与 devtools |
| Element Plus | — | 管理界面组件 | 上传、表单、弹窗、消息提示直接复用；**阅读正文一律不用组件库排版**，避免被框架样式绑架阅读体验（字号、行高、字体需要精细控制） |
| pdfjs-dist | 锁版本 | 原版 PDF 视图 | PRD 2.2 推荐、Apache-2.0；提供 canvas 渲染、文本层、视口坐标换算（bbox 高亮要用） |
| katex | — | 公式渲染 | 同步渲染比 MathJax 快一个量级，适合论文场景内大量公式首屏渲染；MIT；字体随包本地打包，不走 CDN（离线与安全） |
| DOMPurify | 待批（可选） | HTML 消毒 | 仅当后端下发表格 HTML 片段时使用；若不批，则表格走 JSON 网格或图片回退 |

**明确不引入**（首版降低依赖面）：
- TanStack Query：服务端数据用 Pinia + 自封装 api 层足够，首版不值得多一层抽象；
- 状态持久化插件：只持久化阅读偏好（模式/字号/布局），手写 localStorage 十行代码即可；
- 虚拟滚动库：优先用 CSS `content-visibility` 方案（见 3.2），确需窗口化时再单独报批 `@tanstack/vue-virtual`；
- SSR/SSG：阅读器重度依赖 canvas/DOM，且是登录后应用，纯 SPA 即可，不做服务端渲染。

### 1.2 目录结构（建议）

```text
frontend/
├── index.html
├── vite.config.ts              # /api 开发代理；pdfjs/katex 手动分包
├── tsconfig.json
├── package.json
├── .env.development            # VITE_API_BASE_URL=/api
├── src/
│   ├── main.ts
│   ├── App.vue
│   ├── router/
│   │   └── index.ts            # 路由表 + 守卫（登录态待确认后启用）
│   ├── stores/                 # Pinia：按域拆分，避免一个巨型 store
│   │   ├── user.ts             # 当前用户、登录态
│   │   ├── papers.ts           # 论文列表、上传/任务摘要
│   │   ├── reader/
│   │   │   ├── document.ts     # PaperDocument、blocks 索引、章节分组
│   │   │   ├── ui.ts           # 视图/布局/字号/浮卡/当前锚点
│   │   │   └── vocabulary.ts   # 词汇侧栏数据、收藏状态
│   │   └── glossary.ts         # 术语库、用户自定义术语
│   ├── api/
│   │   ├── http.ts             # fetch 封装：baseURL、错误归一化、鉴权头
│   │   ├── papers.ts           # 论文/内容/进度
│   │   ├── jobs.ts             # 任务查询（轮询/SSE 共用 watcher 接口）
│   │   ├── vocabulary.ts
│   │   └── types.ts            # 与后端契约对应的 DTO 类型（第 5 章，附录 A）
│   ├── views/
│   │   ├── DashboardView.vue
│   │   ├── UploadView.vue
│   │   ├── PaperListView.vue
│   │   ├── ReaderView.vue      # 核心页面：三栏布局 + 视图切换
│   │   ├── VocabularyView.vue
│   │   ├── ReviewView.vue
│   │   └── SettingsView.vue
│   ├── components/
│   │   ├── reader/
│   │   │   ├── ReaderLayout.vue        # 三栏骨架（响应式塌陷在此）
│   │   │   ├── ReaderToolbar.vue       # 模式/字号/进度/搜索/重译
│   │   │   ├── OutlineSidebar.vue      # 目录 + 章节高亮（scroll spy）
│   │   │   ├── ReaderScrollPane.vue    # 结构化视图滚动容器
│   │   │   ├── BlockRenderer.vue       # 按 block_type 分发子组件
│   │   │   ├── blocks/                 # 各类内容块
│   │   │   │   ├── HeadingBlock.vue
│   │   │   │   ├── ParagraphBlock.vue  # 双语块主战场（术语 span、内联公式）
│   │   │   │   ├── FigureBlock.vue
│   │   │   │   ├── CaptionBlock.vue
│   │   │   │   ├── TableBlock.vue
│   │   │   │   ├── FormulaBlock.vue
│   │   │   │   ├── CodeBlock.vue
│   │   │   │   └── ReferenceBlock.vue
│   │   │   ├── PdfOriginalView.vue     # 原版 PDF 视图（PDF.js）
│   │   │   ├── TermPopover.vue         # 术语浮卡
│   │   │   ├── WordPopover.vue         # 划词卡片
│   │   │   └── VocabularySidebar.vue   # 右栏：词汇/术语
│   │   ├── upload/
│   │   │   ├── DropZone.vue
│   │   │   └── UrlImportForm.vue
│   │   └── common/                     # EmptyState / ErrorState / Skeleton / ProgressBar
│   ├── composables/
│   │   ├── useJobWatcher.ts    # 轮询实现，接口兼容未来 SSE
│   │   ├── useReadingAnchor.ts # 采集/恢复锚点（核心）
│   │   ├── useScrollSpy.ts     # 当前章节/块探测
│   │   ├── useTextSelection.ts # 划词
│   │   ├── usePdfRenderer.ts   # PDF 页虚拟渲染
│   │   └── useTermScanner.ts   # Aho-Corasick 术语扫描（兜底方案）
│   ├── utils/
│   │   ├── anchor.ts           # anchor ↔ DOM/页码 换算
│   │   ├── richText.ts         # 安全富文本：转义 → 数学分段 → 术语 span
│   │   └── format.ts
│   ├── styles/
│   │   ├── tokens.css          # CSS 变量：字号/行高/颜色
│   │   ├── base.css
│   │   └── reader.css          # 阅读排版（自研，不用组件库）
│   └── types/
│       └── paper.ts            # PaperDocument / DocumentBlock / ReadingAnchor
├── public/
└── tests/                      # Vitest 单测（锚点、扫描器、进度恢复）
```

### 1.3 路由设计

| 路径 | 视图 | 说明 |
| --- | --- | --- |
| `/` | DashboardView | 最近阅读、统计、新建入口 |
| `/upload` | UploadView | 拖拽上传 / URL 导入 / 任务进度 |
| `/papers` | PaperListView | 论文列表 |
| `/papers/:paperId/reader` | ReaderView | 核心页，独立 chunk 懒加载；query：`?view=bilingual\|original\|translation\|pdf&block=<block_id>` |
| `/vocabulary` | VocabularyView | 个人词库 |
| `/review` | ReviewView | 单词复习 |
| `/settings` | SettingsView | 阅读偏好、术语管理 |
| `/:pathMatch(.*)*` | NotFound | — |

要点：
- 阅读页 URL 带 `block=<block_id>`，从词汇例句、搜索结果、笔记跳转都用它，天然支持浏览器前进后退；
- 视图状态（`view`）放 query 而不是纯内存，刷新后阅读模式不丢；
- 路由守卫：登录是否进 MVP 未定（PROJECT_CONTEXT 待确认 2），守卫先留接口，单用户模式下降级为无鉴权。

### 1.4 状态管理设计（Pinia）

三块 store 的职责边界：

| store | 装什么 | 不装什么 |
| --- | --- | --- |
| `reader/document` | PaperContentDTO、blocks 按 order_index 的数组 + block_id 索引、按 section 分组、术语表副本 | 滚动位置、视口状态、浮卡 |
| `reader/ui` | 当前视图/布局/字号、当前锚点（block_id + 块内偏移）、浮卡开关与内容、搜索面板状态 | 服务端译文数据本体 |
| `reader/vocabulary` | 本文词汇列表、收藏状态、侧栏 tab | 词库全量（词库页自己拉） |

选 Pinia 的核心理由（对应评审可能问的问题）：
1. **阅读器跨组件通信密集**：工具栏、三栏、块组件、浮卡之间共享"当前锚点/模式/浮卡对象"，props 逐层透传不可维护；
2. **需要可预测的状态机**：视图切换（bilingual/original/translation/pdf）与锚点恢复必须原子化，集中 store + action 最容易保证顺序（记录锚点 → 切换 → 重锚定）；
3. **devtools 时间旅行**对调试"位置不同步"类问题价值极高；
4. TS 类型推导优于 Vuex，符合 TS strict 要求。

偏好持久化策略：
- 阅读模式、布局（上下/左右）、字号 → `localStorage`（key：`reader:prefs`）；
- 阅读进度 → localStorage 立即写（刷新恢复快）+ 服务端节流写（跨设备/换设备），见 2.6。

---

## 2. 双模式阅读：PDF 原文视图与结构化双语视图共存

### 2.1 概念澄清：PRD 里两个"原文"

PRD 5.3 的三种阅读模式（**原文 / 译文 / 双语**）指的是**结构化文本视图**——由 PaperDocument 的 blocks 渲染的 HTML。而 PRD 22.1「保留原始 PDF，提供原文页面定位」指的是**原版 PDF 视图**——用 PDF.js 渲染原始文件页面，用于：

1. 解析失败页/图区/公式区的回退入口（PRD 6.3、18 章）；
2. 用户对照原始排版的阅读需求。

因此阅读页实际是 **4 个视图**：`双语 | 原文 | 译文 | 原版 PDF`。"原版 PDF"入口仅在存在原始 PDF 时显示（DOCX / 无 PDF 的导入不显示）。

> 建议架构设计师将此定义写入接口契约与验收条款，避免"原文模式"一词歧义。

### 2.2 阅读位置模型（唯一锚点，双通道回退）

```ts
// 阅读锚点：结构化视图与 PDF 视图共用同一份"当前位置"语言
interface ReadingAnchor {
  block_id: string;          // 权威锚点：结构化视图永远用它
  block_offset: number;      // 0~1：块内相对位置（块很高时避免"跳回块顶"）
  page_number: number | null;// 回退通道：PDF 视图定位；DOCX 解析可能为 null
  percent: number;           // 兜底通道：按 order_index 权重计算的全文百分比
}
```

定位规则（按优先级）：
1. **结构化视图内部**（双语 ↔ 原文 ↔ 译文 ↔ 左右布局切换）：只认 `block_id`，DOM 顺序在所有语言模式下完全一致，所以锚点天然稳定；
2. **结构化 → PDF**：`block_id` → 块的 `page_number` → 滚动到对应 PDF 页；块可能跨页（超长段），取**起始页**；
3. **PDF → 结构化**：取 PDF 当前可视顶部页 → 查找该页 `page_number` 匹配的第一个块（按 order_index 排序）；若该页无块，回退"最近的更早页有块的块"；
4. **恢复阅读进度**：优先 `block_id`（结构版本未变时最常见）→ `page_number` → `percent` 按比例滚动；
5. `page_number` 为 null（DOCX 常见）：PDF 通道整体不可用，只用 `block_id` / `percent`。

> 关键契约要求：**同一论文重新解析后 `block_id` 必须保持稳定或整体升版本**。如果解析器每次重跑都产生新 id，阅读进度与高亮会全部失效。建议后端在 Paper 上维护结构版本号，前端据此判断进度是否仍可恢复（见第 5 章契约建议）。

### 2.3 采样"当前位置"的实现

阅读滚动容器是独立的 `#reader-scroll`（`overflow-y: auto`），不是 window——便于锚点换算与虚拟渲染。

采样方案（`useScrollSpy`）：
- 滚动事件 passive + rAF 节流；
- 探测线：容器顶部下方约 80px（工具栏高度以下），用 `document.elementFromPoint(x, y).closest('[data-block-id]')` 取探测线所在块——比 IntersectionObserver 更精确地表达"用户正在读哪个块"（IO 对超长块会一直命中）；
- 块内偏移 = `(探测线y - 块顶) / 块高`，clamp 到 0~1；
- 空闲 300ms 后写入 `ui` store 当前锚点；进度上报见 2.6。

### 2.4 视图切换时保持位置的流程（核心）

```ts
// 任何会引发布局高度变化的操作（切视图/切布局/改字号）都走这个包裹
async function withAnchorPreserved(action: () => void) {
  const anchor = captureAnchor();        // 1. 切换前采样：block_id + 块内偏移
  action();                              // 2. 切换视图/布局/字号
  await nextTick();                      // 3. 等 DOM 更新
  await raf(); await raf();              // 4. 双帧兜底，等样式与首帧布局完成
  restoreScrollToBlock(anchor.block_id, anchor.block_offset); // 5. 重锚定
}

function restoreScrollToBlock(blockId: string, offset: number) {
  const el = document.getElementById(`block-${blockId}`);
  if (!el) return; // 块不存在（结构版本变化）→ 走 page_number / percent 回退
  const pane = document.getElementById('reader-scroll')!;
  const elTop = el.getBoundingClientRect().top - pane.getBoundingClientRect().top + pane.scrollTop;
  // 恢复期间禁用平滑滚动，避免"飞过去"的动画
  pane.scrollTo({ top: elTop + el.offsetHeight * offset - TOOLBAR_H });
}
```

要点：
- **禁止用 `scrollTop` 估算 `offsetTop`**：`offsetTop` 依赖定位祖先，统一用 `getBoundingClientRect` 差值换算；
- 恢复期间置 `isRestoring=true`：暂停进度采集，避免自己触发滚动事件污染锚点；
- 图片必须预留宽高（FigureAsset 自带 width/height，PRD 14.4），否则图片懒加载完成后高度突变会把锚点冲走——这是"位置不同步"的头号来源。

### 2.5 结构化 ↔ 原版 PDF 的互跳细节

「切换到 PDF」：
1. 采样当前锚点 → `page_number`；
2. 若 PDF 页列表已渲染，直接滚动到页容器顶部；未渲染则按页高估算占位滚动后触发该页渲染（见 3.4）；
3. 若该块有 `bounding_box`（PRD 6.2 字段），可选地在 PDF 页上叠加半透明矩形高亮（V1 功能开关；需先确认 bbox 坐标系，见 Q7）。

「从 PDF 切回」：
1. 取 PDF 当前顶部页号 → 查找该页第一个块 → 恢复锚点（offset 取 0）；
2. 若 PDF 当前页与结构化内容无映射（如参考文献页后续被跳过），取最近的前一个有映射的页。

PDF 页高估算：用 `pdf.getPage(n).getViewport({scale}).height` 得到真实高度（轻量，不渲染 canvas），据此生成占位列表，避免估算漂移。页数 ≥ 数百时改为懒获取（先取前 20 页，滚动时补取后续页高度）。

### 2.6 阅读进度的保存与恢复

保存（PRD 11.3、PRD-012）：
- 内存节流：滚动空闲 1.5s 后写一次；
- 立即写 localStorage（`progress:<paperId>`）——网络失败也不丢；
- 页面隐藏/关闭时 `visibilitychange:hidden` / `pagehide` 用 `navigator.sendBeacon`（或 `fetch keepalive`）投递最后一次 `PUT /papers/{id}/progress`；
- 服务端 payload：`{ block_id, block_offset, page_number, percent }`。

恢复：
1. URL 显式 `?block=` 优先级最高（搜索/词汇跳转场景）；
2. 本地缓存 > 服务端进度（本地更新）？**以 `updated_at` 较新者为准**（单用户 MVP 简单 LWW；多标签页冲突用 BroadcastChannel 广播"进度已更新"仅提示，不合并）；
3. 首章渲染完成 → 立即执行恢复（不等全文），避免用户先看到文首再跳走。

### 2.7 PDF.js 实现要点

- **worker 同源加载**：`pdfjs-dist/build/pdf.worker.min.mjs?url` 方式由 Vite 打包，不走 CDN（安全要求 + 离线可用）；锁定 pdfjs-dist 版本（主版本 API 有差异，以锁定版本官方示例为准）；
- 渲染：canvas 按 `devicePixelRatio` 放大绘制保证清晰；每页渲染前用 viewport 定尺寸；
- 页虚拟化：仅渲染可视页 ±1 页为 canvas；±2 页保留 canvas；更远页销毁 canvas 只留占位（见 3.4）；
- 文本层：MVP 的划词/术语交互只针对结构化视图；PDF 文本层放 V1（PDF 内搜索与划词），MVP 先不做，减少复杂度；
- 卸载清理：路由离开 `loadingTask.destroy()`，释放 worker 与 canvas 内存；
- 缩放：fit-width 为默认；缩放按钮重渲染需防抖（每页渲染 ~50–200ms，滚动中不渲染）；
- 移动端：单页模式（上下滚动单页），限制 DPR 放大倍数 ≤ 2，防 iOS Safari canvas 内存超限。

---

## 3. 长文档性能

### 3.1 数据加载策略：分章节

- 首屏只等 `/papers/{id}/outline`（目录，体积极小）+ 当前章节内容；
- **MVP 建议**：`GET /papers/{id}/content` 一次拉全量 blocks（文本类 JSON，100 页论文预估 0.4–1.5 MB 未压缩、gzip 后约 80–200 KB，可接受），前端按 `section_id` 分组后"按章节挂载渲染"；
- **触发阈值**：当 content 响应 > 2 MB 或 blocks > 3000 时，启用契约提议的按章节加载 `GET /papers/{id}/content?section_id=...`（需架构确认，见 Q1）——前端 api 层预留该参数，切换成本为零；
- 加载顺序：目录 → 定位章节（进度恢复目标）→ 该章节 ±1 相邻章节预取 → 其余滚动时加载。

### 3.2 渲染策略：content-visibility 优先，虚拟滚动兜底

**主方案（默认）**：所有块真实挂载于 DOM，用 CSS 让浏览器跳过屏外布局/绘制：

```css
.reader-block {
  content-visibility: auto;
  contain-intrinsic-size: auto 180px; /* 屏外块先按占位高度估算，渲染后自动修正 */
  contain: layout paint style;
}
```

为什么优先它而不是真虚拟滚动：
1. 浏览器 Ctrl+F 仍能搜到屏外内容（Chromium），阅读场景刚需；
2. 文本选中、无障碍树、锚点 `scrollIntoView` 全部保持真实 DOM 语义；
3. 高度可变的双语块（原文/译文高度差异大）在虚拟列表中测量成本与抖动风险高；
4. 零依赖。

**兜底方案（极端文档）**：单章节块数 > 500 或全文 > 3000 块时，对"屏外章节"整章不挂载（章节级窗口化：当前章节 ±1），章节内部仍用 content-visibility。若仍不够（单章超长），再报批引入 `@tanstack/vue-virtual` 做块级窗口化，同时提供应用内全文搜索替代 Ctrl+F 的体验损失。

> 结论：分章节加载 + 整章窗口化 + 块级 content-visibility 三层组合，覆盖 99% 论文场景；不默认上虚拟滚动。

### 3.3 图片懒加载

- FigureAsset 必须带 width/height（PRD 14.4 已有字段），`<img>` 同时设置 `width/height` 属性与 `aspect-ratio` CSS，**零 CLS、零锚点抖动**；
- `loading="lazy" decoding="async"` + IntersectionObserver 兜底（跨浏览器一致性与优先加载可视区 ±1 屏）；
- 占位骨架（灰底 + 比例框），加载失败显示"图片加载失败"+ 重试 + "查看原版 PDF 本页"入口（PRD 图缺失处理）；
- 点击放大用 Element Plus `el-image-viewer`；**原图原样展示，不做任何像素处理**（业务规则 2）；缩略图派生文件列入 V1 建议（展示用缩略、查看用原图），MVP 直接原图 + 懒加载；
- 图片 URL 鉴权注意：`<img>` 无法携带 Authorization 头，私有论文图片必须走 Cookie 会话或后端签名 URL（Q6）。

### 3.4 PDF 页虚拟渲染

- 每页容器按真实页高占位；canvas 仅可视 ±1 渲染，±2 保留，之外销毁；
- 滚动中不渲染（`scrollend`/空闲 100ms 后渲染目标页），避免主线程卡顿；
- 双指缩放/显式缩放后按比例重渲染可视页。

### 3.5 其他性能项

| 项 | 措施 |
| --- | --- |
| 分包 | 阅读路由 lazy import；pdfjs、katex 用 `manualChunks` 独立分包，pdfjs 仅在进入 PDF 视图时动态 `import()` |
| 公式 | FormulaBlock 在进入视口附近时才 `renderToString`（IO 触发），屏外只留占位；KaTeX 字体本地打包 |
| 术语扫描 | 每篇论文构建一次 Aho-Corasick 自动机（术语数百条时线性扫描每块文本），结果按块缓存；不进 Web Worker（首版规模不需要） |
| 字体 | 阅读正文字体优先系统字体栈（Georgia/Cambria + Noto Serif/Sans 回退），首屏不加载 Web Font；KaTeX 字体随公式包 |
| 静态资源 | 图片走 CDN/对象存储；HTML 与 API gzip/br；HTTP 缓存头由部署层配置 |

### 3.6 性能预算（建议验收值）

| 指标 | 目标 |
| --- | --- |
| 首页主要内容可见（正常网络） | ≤ 3s（PRD 17.1） |
| 阅读页路由 chunk 加载 | ≤ 500ms（缓存后） |
| 首章可读（从进入阅读页算） | ≤ 2.5s |
| 模式/字号切换重锚定 | ≤ 100ms 完成、无可感知跳动 |
| 滚动帧率（100 页论文、含 30 图） | 中端笔记本稳定 50fps+ |

---

## 4. 双语块 DOM/CSS 与交互定位

### 4.1 块 DOM 结构（锚点在这里落地）

```html
<!-- 每个内容块 = 一个锚点单元；id 与 data-* 全部以 block_id 为准 -->
<section
  class="reader-block reader-block--paragraph"
  :id="`block-${block.block_id}`"
  :data-block-id="block.block_id"
  :data-block-type="block.block_type"
  :data-page="block.page_number ?? ''"
  :data-order="block.order_index"
>
  <div class="reader-block__original" lang="en">
    <!-- 富文本渲染结果：纯文本 + <span class="term"> + 内联公式节点 -->
    The <span class="term" data-term-id="term-bert">BERT</span> model is widely used in
    <span class="term" data-term-id="term-nlp">NLP</span> tasks…
  </div>

  <div class="reader-block__translation" lang="zh-CN"
       :class="{ 'is-pending': block.translation_status !== 'success' }">
    <span class="term" data-term-id="term-bert">BERT</span> 模型广泛应用于
    <span class="term" data-term-id="term-nlp">NLP</span> 任务……
  </div>

  <!-- 单块翻译失败：就地重试，不影响其他块（PRD 8.7、15.5） -->
  <div v-if="block.translation_status === 'failed'" class="reader-block__error">
    本段翻译失败 <button @click="retranslate(block.block_id)">重试</button>
  </div>
</section>
```

规则：
- `id="block-{block_id}"` + `data-block-id` 是全文唯一锚点（PRD 11.5 高亮笔记必须关联 block_id，不能依赖坐标）；
- `scroll-margin-top: var(--reader-toolbar-h)` 让 `scrollIntoView` 不被吸顶工具栏遮挡；
- 原文与译文**同块并列**，禁止"整篇英文一栏、整篇中文一栏"（业务规则 4）；
- 待翻译块显示原文 + "翻译中"浅色占位，不阻塞阅读。

### 4.2 CSS 布局：上下 / 左右 / 单语

```css
/* 阅读根容器：字号由工具栏写 CSS 变量，改字号不重挂组件 */
.reader-root { --reader-font-size: 17px; --reader-line-height: 1.75; }

.reader-block {
  max-width: 76ch;                /* 英文行长控制，提高可读性 */
  margin: 0 auto 1.6em;
  scroll-margin-top: var(--reader-toolbar-h);
  content-visibility: auto;
  contain-intrinsic-size: auto 180px;
}
.reader-block__original {
  font-family: Georgia, Cambria, "Times New Roman", serif;
  font-size: var(--reader-font-size);
  line-height: var(--reader-line-height);
}
.reader-block__translation {
  font-family: "PingFang SC", "Microsoft YaHei", "Noto Sans SC", sans-serif;
  color: var(--text-secondary);
  margin-top: 0.55em;
  padding-left: 0.9em;
  border-left: 2px solid var(--border-subtle); /_ 译文用左侧细线区分，而不是底色块 _/
}

/* 左右对照：同一块内两列，DOM 顺序不变，仅布局变化 */
.reader-root.is-horizontal .reader-block {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 2em;
  max-width: none;
}
.reader-root.is-horizontal .reader-block__translation { margin-top: 0; }

/* 单语模式：CSS 隐藏另一侧（块结构不变，锚点稳定） */
.reader-root.view-original  .reader-block__translation { display: none; }
.reader-root.view-translation .reader-block__original { display: none; }
```

设计说明：
- 模式和布局切换**只改根容器 class**，块 DOM 不重挂 → 滚动位置、content-visibility 状态都最稳定；
- 术语高亮：`border-bottom: 1px dashed`（不使用背景色，避免干扰阅读）；
- 表格块容器 `overflow-x: auto` 保留行列结构（PRD 6.5），不强制缩放变形；解析不可靠的表展示图片回退并标注"无法完整翻译"；
- 公式块居中、不翻译；代码块 `<pre>` 等宽字体、横向滚动。

### 4.3 术语高亮与受保护词渲染（安全富文本）

渲染管线（`utils/richText.ts`，**不用 v-html 直出原文**）：
1. 文本全量 HTML 转义（或直接走 Vue 文本插值）；
2. 先切出内联公式段（`$...$`、`\(...\)` 约定，契约见 Q2/Q3 相关），公式段走 KaTeX `renderToString`（KaTeX 输出自带安全转义，`trust: false`，不放开 `\href`）；
3. 再在纯文本段上做术语匹配：优先使用后端下发的 **`term_spans` 字符偏移**（精确）；无偏移时用前端 `useTermScanner` 兜底（Aho-Corasick 最长匹配、英文词边界、大小写规则——缩写全大写区分大小写，普通词忽略大小写）；
4. 切片生成渲染 run 数组：`{type:'text'} | {type:'term', termId} | {type:'math'}`，由 ParagraphBlock 用模板渲染（术语 span、文本节点），**全程无 innerHTML 注入点**；
5. 公式/代码/reference 块不做术语扫描（PRD 6.4、6.6）。

> 契约缺口提示：PRD 8.6 的 `protected_terms` 只有原始词和 preserved 标记，没有译文中的位置。若后端不补 `term_spans`，前端兜底扫描存在"译文中术语被改写导致漏检"的风险——这是建议补契约的第一优先级（Q2）。

### 4.4 术语浮卡定位（TermPopover）

触发：点击 `.term` span（PRD 7.5：点击 BERT 显示解释）；悬停仅做 300ms 延时预览（可设置关闭）。

实现要点：
- **`<Teleport to="body">` + `position: fixed`**：阅读容器存在 `overflow` 裁剪与 `content-visibility` 包裹，绝对定位会被裁剪/错位；fixed 相对视口，最稳；
- 位置算法：以触发元素 `getBoundingClientRect()` 为锚，默认下方 8px；下方空间不足翻转到上方；水平方向 clamp 到视口内 8px 边距：

```ts
function positionPopover(anchor: DOMRect, card: { w: number; h: number }) {
  const GAP = 8, PAD = 8;
  let top = anchor.bottom + GAP;
  if (top + card.h > innerHeight - PAD) top = anchor.top - GAP - card.h; // 翻转
  const left = Math.min(Math.max(anchor.left + anchor.width / 2 - card.w / 2, PAD),
                        innerWidth - card.w - PAD);
  return { top: Math.max(top, PAD), left };
}
```

- **滚动策略**：点击打开的卡片"钉住"，滚动位移超过 8px 即关闭（论文长文滚动频繁，rAF 跟随会抖动且耗电；关闭后可再点，符合阅读直觉）；
- 卡片内容（PRD 7.5）：名称 / 中文解释 / 类别 / 用途；提供"允许翻译该术语"（用户自定义术语库）快捷入口（V1）；
- 键盘：Esc 关闭、focus 可见；移动端改为**底部弹层**（触控友好，替代小气泡）。

### 4.5 划词浮卡（WordPopover）

- 监听 `selectionchange`（debounce 150ms）→ `getSelection()` 判定：非空、单块内（`range.commonAncestorContainer.closest('[data-block-id]')` 唯一）、长度 1–40 字符；
- 首版只对**英文单词/短语**弹卡；跨块长选区留作 V1「AI 解释选中内容」（PRD 10.1）；
- 卡片定位同 4.4 原则（fixed + Teleport，选中矩形上方优先）；
- 收藏单词时记录 `{ block_id, start, end, quote }`——高亮恢复时用"块 id + 字符偏移 + 前后文模糊匹配"三重校验，避免结构更新后错位（对齐 PRD 11.5 要求）。

### 4.6 各类块的渲染要点

| block_type | 渲染 | 交互 |
| --- | --- | --- |
| heading | 按层级 h2/h3，字号阶梯，带 `id="sec-{section_id}"` 供目录跳转 | 点击锚点链接 |
| paragraph | 4.1 结构，术语 + 内联公式 | 点击术语/划词 |
| figure | 原图 `<img>`（宽高预留、懒加载），**不翻译**；缺失时显示提示 + PDF 本页入口 | 点击放大 |
| caption | 图注原文 + 译文双行（PRD 6.3 示例） | — |
| table | 优先结构化表格（后端下发清洗后的 HTML → 前端 DOMPurify 二次消毒）；不可靠时展示原表图片并标注 | 横向滚动 |
| formula | KaTeX 渲染，失败降级为等宽 LaTeX 源码 + "查看原版 PDF"入口；**永不翻译** | 可复制 LaTeX（V1） |
| code | `<pre><code>` 原文，不翻译 | 复制 |
| citation | 行内保持 `[1]`、`(Smith et al., 2024)` 原样 | V1：跳转参考文献 |
| reference | 英文原文列表，首版不翻译（PRD 6.6） | V1：链接解析 |
| list | ul/ol 保留列表语义，项内富文本同上 | — |

---

## 5. 与后端契约对接

### 5.1 与 PRD 第 15 章接口的映射

| 前端场景 | 接口（PRD 15 章） | 前端要点 |
| --- | --- | --- |
| 上传 PDF/DOCX | `POST /papers/upload` | XHR 上传进度；重复文件检测提示（PRD 18）；返回 paper + job |
| URL 导入 | `POST /papers/import-url` | 前端做基础格式校验，SSRF 防护在后端（PRD 16.2）；失败提示"上传本地文件" |
| 任务进度 | `GET /jobs/{id}`、`GET /translations/jobs/{id}` | **接口重复**：两组 job 查询建议合并（Q4）；前端统一按 job_id 轮询 |
| 结构化内容 | `GET /papers/{id}/content` | 建议支持 `?section_id`、返回 `version`（Q1） |
| 目录 | `GET /papers/{id}/outline` | 首屏优先请求，驱动分章节加载与 scroll spy |
| 图片 | `GET /papers/{id}/figures` + 资源 URL | 鉴权方式待定（Q6） |
| 阅读进度 | `GET/PUT /papers/{id}/progress` | payload 见 2.2 锚点模型；PUT 节流 + sendBeacon |
| 翻译结果 | `GET /papers/{id}/translations` | 若 content 已带译文，可不需要单独拉取；建议 content 直接内联译文，减少请求 |
| 单段重试 | `POST /blocks/{id}/retranslate` | 阅读页失败块就地重试按钮（PRD 17.3 幂等：前端携带 client_request_id） |
| 术语 | `GET/POST/PUT/DELETE /glossary` | 术语浮卡"添加解释"入口（V1） |
| 词汇 | `GET/POST /vocabulary` 等 | 右栏与词库页共用 api 层 |

### 5.2 任务进度：轮询还是 SSE

**决策：MVP 用轮询；SSE 列为 V1 升级项，前端从第一天就抽象掉传输差异。**

理由：
- PRD 12.7 与 15.3 已按"创建任务 → 前端查询状态"设计，轮询与 PRD 一致，后端零额外基础设施；
- SSE 需要后端 `StreamingResponse`、反向代理关闭缓冲（`proxy_buffering off`）、心跳与断线重连（`Last-Event-ID`）、鉴权方案（EventSource 不支持自定义头），属于"值得做但不必阻塞 MVP"；
- 前端封装统一接口后，升级 SSE 不改页面逻辑：

```ts
// composables/useJobWatcher.ts —— 传输层可替换
interface JobEvent {
  stage: 'uploaded'|'parsing'|'structuring'|'term_extracting'|'translating'
       |'validating'|'vocabulary_extracting'|'completed'|'failed'|'canceled';
  progress: number;            // 0-100
  done: number; failed: number; total: number;
  error?: { code: string; message: string };
}
interface JobWatcher {
  start(): void;  stop(): void;
  onEvent(cb: (e: JobEvent) => void): void;
}
// MVP：PollingJobWatcher —— setInterval 带退避
// V1：SseJobWatcher —— EventSource / fetch-stream，事件粒度可到 block_id
```

**轮询参数（PollingJobWatcher）**：
- 间隔：1s 起步，10s 后 2s，30s 后 3s，上限 5s；接近完成（progress > 90%）回到 1s；
- 页面隐藏（`document.visibilityState === 'hidden'`）暂停，恢复可见立即查询一次；
- 请求带 `If-None-Match` / `version`，后端可返回 304 或轻量响应（Q5）；
- 连续失败 2 次后指数退避，超过 5 次显示"进度查询失败，点击重试"；
- 终态（completed/failed/canceled）停止并清理。

**V1 SSE 事件草案（供架构参考）**：

```text
event: job.progress      data: {stage, progress, done, total, failed}
event: block.translated  data: {block_id, translation_content, term_spans}
event: job.done          data: {status}
```

### 5.3 前端建议的契约补充（待架构确认，汇总见第 8 章）

1. `PaperContentDTO.version`：结构/翻译版本号，前端缓存失效与进度兼容性判断依据；
2. 块级 `term_spans`：译文术语字符偏移 `[{term_id, start, end}]`（精确术语高亮与浮卡锚定）；
3. `content` 支持 `?section_id=` 按章节加载（超阈值场景）；
4. 统一 job 查询端点并输出 `stage` 枚举 + `version`（轮询减载）；
5. `bounding_box` 坐标系定义（PDF 左下原点转视口坐标由前端 `viewport.convertToViewportRectangle` 完成，需后端明确坐标系与单位）；
6. 图片资源访问鉴权方式（Cookie 会话或签名 URL）；
7. 阅读进度 PUT 允许携带锚点对象（block_id + offset + page + percent）；
8. 翻译状态枚举与"跳过翻译"语义：`pending | translating | success | failed | skipped`（`skipped` 含公式/代码/参考文献等 PRD 规定不翻译的类型，前端据此显示原文不显示"翻译失败"）。

### 5.4 前端错误与状态规范

- 所有 API 错误归一化为 `{ code, message, details? }`；401 → 登录过期提示；404 论文不存在 → 空态页；409 重复上传 → 提示复用已有记录；
- 每个页面/组件实现三态：loading（骨架屏）/ error（可重试）/ empty（引导操作）——SOUL 交付要求中的"页面状态"；
- 论文处理中允许进入阅读页：已翻译块正常读，未翻译块显示原文 + "翻译中"徽标 + 顶部整体进度条（进度来自 job 轮询）；翻译完成后静默刷新可见章节。

### 5.5 前端不触碰的安全红线

- DeepSeek Key 不出现在任何前端代码、环境变量、构建产物中（PRD 16.3）；
- 文件类型校验后端为准，前端只做提前友好的格式提示（不能作为安全边界）；
- 不渲染后端未经消毒的任意 HTML（表格 HTML 需服务端消毒 + DOMPurify 二次消毒）。

---

## 6. 风险清单

| 编号 | 风险 | 触发场景 | 影响 | 缓解措施 | 验收关注 |
| --- | --- | --- | --- | --- | --- |
| R1 | **位置不同步** | 结构化 ↔ PDF 视图切换；双语/原文/译文切换；字号/布局切换；图片加载后高度突变 | 用户被"甩"到无关位置，阅读体验断裂，PRD 11.3 进度恢复失败 | block_id 唯一锚点 + 块内偏移；page_number 回退；percent 兜底；图片强制预留宽高（零 CLS）；切换统一走 `withAnchorPreserved`；恢复期间禁用平滑滚动 | 各操作后误差 ≤ 1 屏；刷新恢复与 PDF 互跳误差 ≤ 1 屏 / ±1 页 |
| R2 | **block_id 不稳定** | 论文重新解析/换解析器后 block_id 全变 | 阅读进度、高亮、笔记、术语关联全部失效 | 契约为每篇论文维护结构 `version`；结构变化时前端提示"解析已更新，进度已重置"并允许从原 percent 近似恢复；高亮存 `{block_id, quote, 前后文}` 三重冗余 | 同一文件重复解析后进度可保留或给出明确提示 |
| R3 | **超长段落** | 单段数千字符（或解析把整节并成一段）；翻译后中文长度膨胀 | 单块 DOM 巨大导致滚动/测量变慢；锚点块内偏移粒度粗；术语扫描变慢；搜索跳转定位不准 | 渲染层按句子边界拆"显示子块"（wrapper 仍是一个 block_id 锚点单元，纯展示拆分不违反"不截断语义"）；测量缓存按块缓存高度；术语扫描 O(n) 单遍自动机；Vocabulary 跳转用字符偏移高亮 | 5000 字符段落下滚动仍流畅；块内跳转定位到句子级偏移 |
| R4 | **公式渲染** | KaTeX 不支持的宏/环境；内联公式混排；公式字体加载失败；公式块解析成纯文本 | 公式显示乱码/红字，破坏阅读 | KaTeX `throwOnError:false` 降级为等宽 LaTeX 源码 + "查看原版 PDF 该页"入口；公式块永不翻译（PRD 6.4）；字体本地打包；公式懒渲染（入视口才渲染）；内联公式先分段再渲染，避免与术语扫描冲突 | PRD 测试集含公式论文全部可读，支持降级展示，无白屏 |
| R5 | **移动端三栏塌陷** | <960px 视口；平板竖屏；触控操作 | 三栏挤压正文不可读，浮卡出界，工具栏拥挤 | 断点方案：≥1280 三栏；960–1279 目录变抽屉、右栏保留；<960 单栏 + 目录/词汇抽屉（`el-drawer`）、底部 Tab；术语浮卡→底部弹层；PDF 单页模式；触控目标 ≥44px；正文最小 16px | 375/414/768/1280 四档宽度走查；抽屉不遮正文锚点恢复 |
| R6 | **翻译中的阅读体验** | 长论文翻译耗时数分钟，用户提前进入阅读页 | 空白/闪烁/进度不明 | 未译块显示原文 + "翻译中"徽标；顶部进度条；完成后静默刷新；失败块就地重试；不阻塞阅读原文 | 翻译中页面可读、状态清晰；完成后无需手动刷新 |
| R7 | **首屏 JSON 过大** | 超长论文（数百页、含参考文献全量）content 响应巨大 | 首屏慢、内存高 | 预估 0.4–1.5 MB 常规可接受；超 2 MB 触发按章节加载（Q1）；DTO 只含阅读所需字段；gzip 必开 | 100 页论文首章可读 ≤ 2.5s |
| R8 | **Ctrl+F 失效** | 若采用真虚拟滚动 | 浏览器自带查找找不到屏外内容 | 默认方案 content-visibility 保留可搜索性；仅极端文档窗口化，并提供应用内全文搜索（PRD 11.4）替代 | 默认模式下 Ctrl+F 可命中全文章节 |
| R9 | **图片鉴权** | 私有论文图片经对象存储/本地目录服务 | `<img>` 无法带 Authorization 头导致 401/403 | 后端下发签名 URL 或走 Cookie 会话；URL 有效期覆盖阅读时长；防防盗链 | 私有论文图片稳定加载 |
| R10 | **bbbox 坐标系错位** | PDF 页高亮矩形叠层 | 高亮框偏移，误导用户 | 后端明确 bbox 坐标系（PDF 点坐标）；前端用 PDF.js `viewport.convertToViewportRectangle` 换算；无法确认时该功能仅作 V1 | 高亮框与原文位置吻合（V1） |
| R11 | **术语浮卡漂移/裁剪** | 滚动、缩放、容器 overflow 裁剪 | 浮卡错位或被裁掉 | fixed + Teleport；滚动即关闭策略；视口内 clamp 翻转 | 各屏宽下浮卡完整可见 |
| R12 | **多标签页进度覆盖** | 同一论文两个标签页同时阅读 | 进度互相覆盖 | LWW + BroadcastChannel 广播提示"检测到其他页更新进度"；不在 MVP 阻塞项 | 双开标签页后进度不异常 |
| R13 | **DOCX 无原版页回退** | DOCX 无 PDF 原页；图片/公式解析失败 | "查看原版 PDF 本页"入口不存在 | PDF 视图按数据可用性隐藏；DOCX 失败块给"原文块"与图注说明；PRD 6.3 的回退入口仅对 PDF 来源适用，需在验收条款中写明 | DOCX 测试文件失败场景有可理解提示 |
| R14 | **性能回归** | 后续迭代组件膨胀 | 阅读页变慢 | 建立 3 篇基准论文（普通/双栏/图表多）跑性能预算；关键路径 Vitest 单测（锚点、扫描、进度） | 每次迭代过基准 |

---

## 7. 测试要点（前端侧，预研）

| 层 | 工具 | 覆盖 |
| --- | --- | --- |
| 单元测试 | Vitest | `anchor.ts` 换算（块内偏移、页码回退、percent 兜底）、`richText.ts`（转义/公式分段/术语匹配边界）、`useTermScanner` 最长匹配、进度恢复优先级 |
| 组件测试 | Vitest + Vue Test Utils | BilingualBlock 三模式渲染、BlockRenderer 按类型分发、失败块重试、空/错/加载态 |
| 端到端（第七阶段扩展） | Playwright | PRD 19.7 全流程：上传 → 进度 → 阅读 → 切模式 → 点术语 → 收藏 → 恢复进度；位置同步专项用例 |

**位置同步专项用例（建议进测试计划）**：
1. 双语模式滚到第 5 页中部 → 切原文 → 切译文 → 切原版 PDF → 切回双语，观察落点误差；
2. 字号 A+ 两次后位置不跳；
3. 刷新页面恢复进度误差 ≤ 1 屏；
4. 缩放窗口（1280 → 375）后锚点仍在；
5. 图片懒加载完成后位置不漂。

---

## 8. 待确认问题清单（给架构设计师 / 负责人）

| 编号 | 问题 | 影响 | 前端建议 |
| --- | --- | --- | --- |
| Q1 | `GET /papers/{id}/content` 是否支持 `?section_id=` 按章节加载，并返回 `version`？ | 超长论文首屏加载策略 | 支持；前端阈值 2MB 自动切换 |
| Q2 | 译文术语位置：`protected_terms` 是否补充 `term_spans` 字符偏移？ | 术语高亮精度与浮卡锚定 | 补；否则前端兜底扫描，漏检风险自担 |
| Q3 | 内联公式在段落里的表示约定（`$...$` / `\(...\)` / 独立字段）？ | 富文本安全渲染管线 | 约定一种分隔符，后端原样透传 |
| Q4 | `/jobs/{id}` 与 `/translations/jobs/{id}` 两组任务接口是否统一？ | 前端轮询封装复杂度 | 统一 job_id 与 stage 枚举 |
| Q5 | 轮询是否支持 `If-None-Match`/`version` 轻量返回？ | 长任务轮询成本 | 支持 |
| Q6 | 私有论文图片/PDF 资源鉴权方式（Cookie 会话 / 签名 URL）？ | `<img>` 加载可行性 | 签名 URL 或 Cookie 会话二选一 |
| Q7 | `bounding_box` 坐标系与单位定义？ | PDF 高亮叠层（V1） | 明确为 PDF 点坐标（左下原点）|
| Q8 | 原版 PDF 视图是否纳入 MVP 验收？PRD 5.3 未列、22.1 要求回退入口 | 阅读页组件范围 | 建议 MVP 提供入口（回退价值高），高亮叠层放 V1 |
| Q9 | 登录是否进 MVP（PROJECT_CONTEXT 待确认 2）？ | 路由守卫与进度归属 | 单用户先跑通，登录接口预留 |
| Q10 | 是否接受 Element Plus + 自研阅读样式 的分工？ | UI 一致性 | 管理区 EP，阅读区自研 |
| Q11 | 论文结构 `version` 与 block_id 稳定性策略（R2） | 进度/高亮可恢复性 | 后端保证同文件同结构 id 稳定；变化时升版本 |
| Q12 | 翻译阶段允许进入阅读页（边读原文边等译文）是否可接受？ | 进度页与阅读页关系 | 接受，体验更好 |

---

## 附录 A：核心 TS 类型草案（契约建议稿）

```ts
// —— 与后端 PaperDocument / DocumentBlock（PRD 6.2、14.3）对应 ——
type BlockType = 'heading' | 'paragraph' | 'figure' | 'caption' | 'table'
               | 'formula' | 'code' | 'citation' | 'reference'
               | 'list' | 'footnote';

type TranslationStatus = 'pending' | 'translating' | 'success' | 'failed' | 'skipped';

interface TermSpanDTO { term_id: string; start: number; end: number; } // 建议新增（Q2）

interface ProtectedTermDTO {
  term_id: string;
  original: string;
  preserved: boolean;
  explanation?: string; // 术语卡内容（PRD 7.5：名称/解释/类别/用途）
  category?: string;
}

interface FigureAssetDTO {
  asset_id: string;
  block_id: string;
  url: string;
  format: string;
  width: number;   // 必须下发，用于预留占位防抖动（R1）
  height: number;
  figure_number?: string;
  caption?: string;
  page_number?: number | null;
}

interface DocumentBlockDTO {
  block_id: string;                       // 全文唯一、跨解析稳定（R2）
  section_id: string;
  page_number: number | null;             // DOCX/部分解析器可能为 null
  order_index: number;
  block_type: BlockType;
  original_content: string;
  translation_content: string | null;
  translation_status: TranslationStatus;
  protected_terms: ProtectedTermDTO[];
  term_spans?: TermSpanDTO[];             // 译文术语偏移（Q2）
  formula_latex?: string;                 // formula 块
  table_html?: string;                    // table 块（服务端已消毒）
  asset?: FigureAssetDTO;                 // figure/table 回退图片
  bounding_box?: { x0: number; y0: number; x1: number; y1: number } | null;
}

interface SectionDTO {
  section_id: string;
  title: string;
  level: number;          // 目录层级（heading 嵌套）
  order_index: number;
  block_count: number;    // 前端估算章节加载/渲染成本
}

interface PaperContentDTO {
  paper_id: string;
  version: number;        // 建议新增：结构/翻译版本（Q1）
  sections: SectionDTO[];
  blocks: DocumentBlockDTO[];
  figures?: FigureAssetDTO[];
}

// —— 任务（PRD 14.10、15.3） ——
interface JobDTO {
  job_id: string;
  paper_id: string;
  type: 'parse' | 'translate' | 'vocabulary';
  stage: string;          // 见 5.2 枚举
  status: 'queued' | 'running' | 'succeeded' | 'failed' | 'canceled';
  progress: number;       // 0-100
  total: number;
  done: number;
  failed: number;
  errors?: { block_id?: string; code: string; message: string }[];
  updated_at: string;
  version: number;        // 轮询减载（Q5）
}

// —— 阅读进度（PRD 11.3、2.2 锚点模型） ——
interface ReadingProgressDTO {
  paper_id: string;
  block_id: string | null;
  block_offset: number;   // 0~1
  page_number: number | null;
  percent: number;        // 0~1
  updated_at: string;
}
```

## 附录 B：PRD 需求追踪对照（前端部分）

| PRD 编号 | 需求 | 前端落点 |
| --- | --- | --- |
| PRD-001 | PDF 上传 | UploadView / DropZone，上传进度与错误态 |
| PRD-002 | DOCX 上传 | 同上；PDF 原页视图按数据可用性隐藏 |
| PRD-003 | URL 导入 | UrlImportForm；失败引导本地文件 |
| PRD-004 | 文档结构解析 | ReaderView 按 block_type 渲染（4.6） |
| PRD-005 | 图片保留 | FigureBlock：原图、宽高预留、懒加载、原比例、点击放大 |
| PRD-006 | 公式保护 | FormulaBlock：KaTeX + 降级，永不送译 |
| PRD-007 | 术语保护 | term span 高亮、TermPopover 术语卡（4.3/4.4） |
| PRD-008 | DeepSeek 翻译 | 前端不含 Key；进度条、失败块重试（5.2/5.4） |
| PRD-009 | 双语阅读 | BilingualBlock 三视图 + 左右布局（2、4.2） |
| PRD-010 | 词汇提取 | VocabularySidebar 右栏展示 |
| PRD-011 | 个人词库 | VocabularyView / ReviewView |
| PRD-012 | 阅读进度 | 锚点模型 + 节流保存 + 恢复（2.2/2.6） |
| PRD-013 | 任务管理 | JobWatcher 轮询封装（5.2） |
| PRD-014 | 安全与权限 | 路由守卫预留、无 Key、上传校验仅前端提示 |
| PRD-015 | AI 问答（V1） | 选中内容浮卡预留入口，MVP 不做 |

---

**文档结束** — PaperLingo AI 前端技术预研 v1（2026-12-08，待评审）

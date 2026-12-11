# PaperLingo AI · 奶黄色 + 奶龙视觉方案 v1

| 项目 | 内容 |
| --- | --- |
| 文档名称 | 奶黄色 + 奶龙视觉方案 v1（色彩 / 阅读排版 / 手机端 / 素材 / 放图 / 落地 / 验收） |
| 版本 | v1.6（负责人 2026-12-09 新指令：本轮只做奶龙主题、直接用 6 张官方原画，旧原创角色退为回退方案） |
| 日期 | 2026-12-09 |
| 负责人 | UI/UE 设计师（Bot 04） |
| 项目 | PaperLingo AI，根目录 `D:\Users\23716\Desktop\Vibecoding\Project1` |
| 基线 | 项目当前源码（`frontend/src` 60 个源文件，build 通过）；**不使用** `PaperLingo-Yellow.zip` |
| 上游依据 | `TOKENS-v1.md`、`UX-页面清单与任务流-v1.md`、`UI-阅读页三栏-v1.md`、`PROJECT_CONTEXT.md` |
| 关联交付 | `docs/design/ASSETS-奶龙素材清单-v1.md`、`frontend/public/brand/*.svg`（7 个文件） |
| 状态 | v1.1 已定稿（含变量→色值→对比度总表），前端可照此实施；实施后由我在真实页面截图复核（见第 9 节） |

> **一句话结论**：奶黄只做「底」和「边角」，墨金（深棕）做「字、线、焦点」；页面因此更暖、更可爱，但正文对比度只升不降（正文 13.5:1，最高 14:1），阅读页正文区 0 装饰。
> **硬性规则**：不允许用奶黄 `#FFC93C` 作为正文、图标、细线或焦点色（对奶白底仅 1.45:1）；奶黄只允许出现在按钮底色、装饰块、纹理背景中，其上的文字必须是 `#3A2E12`（8.66:1）。

---

## 0. 本轮做什么 / 不做什么

| 做 | 不做 |
| --- | --- |
| 用一套新色板覆盖 `tokens.css` 的浅色语义令牌，复用原有变量名（前端改 1 个文件生效） | 不重写页面结构、不改路由、不改接口调用、不改信息架构 |
| 首页 / 上传页加吉祥物插槽与纹理背景；阅读页只加边角与文末装饰 | 不在阅读正文、论文插图、图注、公式、表格、术语弹卡上叠任何装饰 |
| 给出 360px 起的移动端布局参数与触达尺寸 | 不新增依赖、不引入 Web 字体、不加动画库 |
| 交付 7 个原创 SVG 素材（已放入 `frontend/public/brand/`） | 不交付真实「奶龙」IP 图片（详见第 5 节与 ASSETS 清单的授权说明） |
| 给出逐项验收清单（第 9 节）供前端自检、供我复核 | 不改后端、不改 PRD、不改 API 契约 |

**色彩与层次的唯一来源**：本文第 2 节。它与 `TOKENS-v1.md` 的关系是「只覆盖色彩与阅读排版参数」，间距、圆角、阴影层级、动效、断点、无障碍规则全部沿用 `TOKENS-v1.md`，不重复定义。合并为 `TOKENS-v1.1` 由我下一轮统一完成，本轮不改 v1 文件，避免两个版本同时被引用。

---

## 1. 设计原则（先看这 5 条，再看数值）

1. **暖而不糊**：画布是奶黄（`#FFF8E7`），纸面是奶白（`#FFFDF7`），两者只差一点明度，靠 1px 暖边框 + 极淡投影分层，不靠加大色差。
2. **黄色只做底，不做字**：奶黄 `#FFC93C` 只出现在按钮底、装饰块、纹理里；所有文字、图标、进度、焦点一律用墨金 `#8A5A00`（5.8:1 起）。这条是整份方案唯一不能商量的规则。
3. **可爱在边角，专业在中间**：装饰只出现在页头、卡片角、栏底、文末、空态；**正文视觉区（阅读正文列）不放任何图**。
4. **阅读页以舒适度为准，不接受为可爱让路**：字号 17px 起、行高 1.75/1.8、正文对比 13.5:1、正文测量宽 700px（满足产品 Y-04 的 640–760px 区间）、正文列背景纯奶白、无纹理、无阴影、无圆角卡片化。
5. **不加新资产负担**：只有 7 个 SVG（每个 ≤ 3KB）、1 张 120×120 无缝纹理，全部走 CSS/`<img>`，无网络请求外链、无字体。

---

## 2. 颜色与层次

### 2.1 变量 → 新色值 → 对比度（唯一权威表）

> 本表是本次改版的**唯一色值来源**。前端只允许改 `tokens.css` 中以下变量的取值，**变量名全部保持不变**；组件里出现的每一个颜色都必须写成 `var(--…)`，不得写死十六进制（例外只有两处：`tokens.css` 自身、SVG 素材内部）。对比度为 WCAG 2.x 计算值，取两位小数；标「装饰」的颜色不承载信息，按 WCAG 不作对比度要求。

| 变量 | 新色值 | 对比度（前景 on 背景） | 用途与口径 |
| --- | --- | --- | --- |
| `--color-bg-canvas` | `#FFF8E7` | 正文 13.51:1 | 页面画布（奶黄） |
| `--color-bg-surface` | `#FFFDF7` | 正文 14.06:1 | 卡片、阅读纸面 |
| `--color-bg-raised` | `#FFFFFF` | 正文 14.30:1 | 浮层、弹窗、下拉（比纸面高一层） |
| `--color-bg-subtle` | `#FFF4E0` | 正文 13.12:1 / 墨金 5.44:1 | 次级区域、悬停底 |
| `--color-bg-sunken` | `#FBEFD4` | 次要文字 6.62:1 | 凹槽、代码、标签底、进度轨道底 |
| `--color-bg-translation` | `#FFF6E3` | 正文 13.31:1 | 译文块底（与 `--reader-translation-bg` 同值） |
| `--color-border-subtle` | `#F2E4C8` | 1.26:1（装饰） | 分割线、卡片描边 |
| `--color-border-default` | `#E8D5AE` | 1.45:1（装饰） | 一般边框、公式/表格竖线 |
| `--color-border-control` | `#A08A5F` | 3.28:1（纸面）/ 3.15:1（画布） | 输入框、按钮边框等可交互控件（非文本 ≥3:1） |
| `--color-text-primary` | `#2E2A20` | 14.06:1（纸面）/ 13.51:1（画布）/ 13.31:1（译文底）/ 14.30:1（纯白） | 正文、标题 |
| `--color-text-secondary` | `#5C5346` | 7.42:1（纸面）/ 7.13:1（画布）/ 7.55:1（纯白） | 次要文字、图注、元信息 |
| `--color-text-tertiary` | `#6B6153` | 5.97:1（纸面）/ 5.73:1（画布）/ 6.07:1（纯白） | 三级辅助文字 |
| `--color-text-placeholder` | `#7A7062` | 4.78:1（纸面）/ 4.52:1（译文底） | 输入占位 |
| `--color-text-disabled` | `#A99E8C` | 2.59:1（仅禁用） | 禁用文字，不得用于可读内容 |
| `--color-primary` | `#8A5A00` | 5.83:1（纸面）/ 5.60:1（画布）/ 5.52:1（译文底）/ 5.19:1（凹槽） | 主色=墨金：文字、图标、链接、焦点、进度、选中、激活线 |
| `--color-primary-hover` | `#6F4900` | 7.54:1（画布） | 主色悬停 |
| `--color-primary-active` | `#5A3B00` | 10.02:1（纸面） | 主色按下 |
| `--color-primary-subtle` | `#FFF1C9` | 其上墨金 5.27:1 / 正文 12.72:1 | 选中底、浅黄提示底 |
| `--color-primary-border` | `#F3D289` | 1.43:1（装饰） | 选中描边、装饰浅边框（不得单独承担状态信息） |
| `--color-on-primary` | `#FFFFFF` | 5.83:1（墨金底） | 墨金底上的文字 |
| `--color-link` | `#8A5A00` | 5.52:1（译文底）/ 5.60:1（画布） | 正文链接（必须带下划线） |
| `--color-term-underline` | `#8A6B2F` | 4.89:1（纸面）/ 4.63:1（译文底） | 受保护术语点状下划线（可点击线索 ≥3:1） |
| `--color-learning` | `#0F6B5C`（沿用） | 6.05:1（画布） | 学习/收藏/已掌握（唯一冷色，与操作色区分） |
| `--color-learning-subtle` | `#E8F3F0`（沿用） | 其上 5.65:1 | 学习标签底 |
| `--color-success` | `#1F6B3A` | 6.41:1（纸面） | 成功文字/图标 |
| `--color-success-subtle` | `#E8F5E9` | 其上 5.79:1 | 成功标签底 |
| `--color-warning` | `#8A4B00` | 6.69:1（纸面）/ 6.02:1（浅底） | 警告文字/图标（比主色更橙，避免与主色混淆） |
| `--color-warning-subtle` | `#FFEFD6` | 上述 6.02:1 | 警告标签底 |
| `--color-danger` | `#B3261E` | 6.43:1（纸面）/ 5.72:1（浅底） | 失败/错误文字、图标 |
| `--color-danger-subtle` | `#FDECEA` | 上述 5.72:1 | 失败标签底 |
| `--color-selection` | `#FFE08A` | 正文 11.09:1 | 文本选中底 |
| `--color-search-hit` | `#FFF1A0`（沿用） | 正文 12.49:1 | 搜索普通命中 |
| `--color-search-hit-current` | `#FFD666`（沿用） | 正文 9.54:1 | 搜索当前命中（另加 2px 描边） |
| `--color-focus-ring` | `#8A5A00` | 5.60:1（画布） | 键盘焦点环（≥3:1） |
| `--color-overlay` | `rgba(58, 46, 18, 0.45)` | — | 模态/抽屉遮罩（暖棕，不用冷黑） |
| `--color-overlay-strong` | `rgba(58, 46, 18, 0.86)` | — | 灯箱遮罩；论文图不加滤镜 |
| `--shadow-sm` | `0 1px 2px rgba(90, 64, 10, 0.06)` | —（阴影） | 卡片、小浮层 |
| `--shadow-md` | `0 4px 12px rgba(90, 64, 10, 0.10)` | —（阴影） | 浮卡、下拉、Toast |
| `--shadow-lg` | `0 12px 32px rgba(90, 64, 10, 0.16)` | —（阴影） | 抽屉、对话框、灯箱按钮 |
| **新增** `--color-brand-yellow` | `#FFC93C` | 1.45:1（画布，仅作底） | 品牌奶黄：主按钮底、Logo 底、装饰块 |
| **新增** `--color-brand-yellow-soft` | `#FFE9A8` | 其上墨金 4.93:1 | 进度轨道、徽标底、装饰衬底 |
| **新增** `--color-brand-yellow-deep` | `#F7B900` | 其上 `--color-brand-ink` 7.53:1 | 主按钮描边、悬停底 |
| **新增** `--color-brand-ink` | `#3A2E12` | 12.56:1（画布）/ 8.66:1（奶黄底） | 一切奶黄底上的文字/图标 |
| **新增** `--color-action-bg` | `#FFC93C` | 其上 `--color-on-action` 8.66:1 | `.btn-primary` 背景 |
| **新增** `--color-action-bg-hover` | `#F7B900` | 7.53:1 | `.btn-primary:hover` |
| **新增** `--color-action-bg-active` | `#E9A800` | 6.37:1 | `.btn-primary:active` |
| **新增** `--color-on-action` | `#3A2E12` | 8.66:1（奶黄底） | `.btn-primary` 文字 |
| **新增** `--color-mascot-surface` | `#FFF3D4` | 正文 12.96:1 / 次要 6.84:1 | 奶龙装饰的衬底：气泡底、空态衬底 |
| **新增** `--color-mascot-border` | `#F0D79A` | 1.39:1（装饰） | 奶龙装饰的描边：气泡描边、插槽边框 |
| **新增** `--color-pattern-line` | `#C79A3E` | 2.44:1（装饰） | 画布纹理描边（透明度已烘焙在 SVG，别再叠 opacity） |
| **新增** `--shadow-action` | `0 1px 0 rgba(90, 64, 10, 0.12)` | — | 主按钮底部 1px 压边（避免组件里写 rgba） |
| `--reader-translation-bg` | `#FFF6E3` | 正文 13.31:1 | 阅读页译文底 |
| `--reader-translation-border` | `#F0B84A` | 1.68:1（装饰） | 译文左侧 2px 色条（同时有字体/底色区分） |
| `--reader-term-underline` | `#8A6B2F` | 4.63:1（译文底） | 阅读页术语虚线 |
| `--reader-failed-bg` | `#FDECEA` | 其上失败色 5.72:1 | 单段翻译失败条底 |
| `--reader-failed-text` | `#B3261E` | 5.72:1（失败条底） | 失败条文字 |
| `--reader-highlight` | `#FFF1A0` | 正文 12.49:1 | 定位/搜索高亮 |
| `--reader-highlight-text` | `#2E2A20` | 12.49:1 | 高亮上的文字 |
| `--reader-link-underline` | `#8A5A00` | 5.52:1（译文底） | 阅读正文链接下划线 |
| `--reader-paper` | `#FFFDF7` | 正文 14.06:1 | 阅读纸面（与 `--color-bg-surface` 同值，便于阅读页单独调整） |
| `--reader-measure` | `700px` | —（尺寸） | 阅读正文测量宽（产品 Y-04 要求 640–760px；700px 在区间内，17px Georgia 约 74 字符/行；移动端 100%） |

### 2.2 新增语义变量（只加变量，不改组件）

新增 11 个变量，全部是「动作 / 装饰」语义，目的是让组件里连装饰色也不用写死；其余一律复用既有变量名。

| 新变量 | 值 | 允许用在哪 | 禁止用在哪 |
| --- | --- | --- | --- |
| `--color-action-bg` / `-hover` / `-active` | `#FFC93C` / `#F7B900` / `#E9A800` | 仅 `.btn-primary` 三态 | 不准用于其他按钮、标签、状态 |
| `--color-on-action` | `#3A2E12` | 仅奶黄按钮上的文字 | 不准用在白底上做正文 |
| `--color-brand-yellow` / `-soft` / `-deep` | `#FFC93C` / `#FFE9A8` / `#F7B900` | 品牌标识底、装饰块、进度轨道 | 不准做文字、图标、细线、焦点 |
| `--color-brand-ink` | `#3A2E12` | 奶黄底上的文字/图标 | 不准替代 `--color-text-primary` 做正文 |
| `--color-mascot-surface` | `#FFF3D4` | 奶龙气泡底、空态衬底、插槽底 | 不准做页面/卡片/正文背景 |
| `--color-mascot-border` | `#F0D79A` | 奶龙气泡描边、插槽边框 | 不准做输入框等控件边框 |
| `--color-pattern-line` | `#C79A3E` | 画布纹理 | 不准做任何线条/边框 |
| `--shadow-action` | `0 1px 0 rgba(90,64,10,.12)` | 主按钮底部压边 | 不准用于浮层 |

> 装饰色也只给"底"，不给"字"：`--color-mascot-surface` 上如果需要文字，用 `--color-text-primary`（12.96:1）或 `--color-text-secondary`（6.84:1）。

### 2.3 与现有 CSS 变量的映射（前端照抄）

**改法**：只改 `frontend/src/styles/tokens.css` 的 `:root` 块中下列变量的值，变量名一个都不新增到旧组件里；新增品牌令牌追加在 `:root` 末尾。深色 `[data-theme="dark"]` 块保留 v1 值，本轮不验收深色（见 §2.6）。

```css
/* tokens.css · :root 覆盖（浅色默认） */
--color-bg-canvas: #FFF8E7;          /* 原 #F4F6F8 */
--color-bg-surface: #FFFDF7;         /* 原 #FFFFFF */
--color-bg-raised: #FFFFFF;          /* 不变 */
--color-bg-subtle: #FFF4E0;          /* 原 #F8FAFC */
--color-bg-sunken: #FBEFD4;          /* 原 #EDF1F5 */
--color-bg-translation: #FFF6E3;     /* 原 #F0F6FB */
--color-border-subtle: #F2E4C8;      /* 原 #E3E8ED */
--color-border-default: #E8D5AE;     /* 原 #D7DEE5 */
--color-border-control: #A08A5F;     /* 原 #7C8896 */
--color-text-primary: #2E2A20;       /* 原 #1B2430 */
--color-text-secondary: #5C5346;     /* 原 #52606F */
--color-text-tertiary: #6B6153;      /* 原 #5F6B7A */
--color-text-placeholder: #7A7062;   /* 原 #667382 */
--color-text-disabled: #A99E8C;      /* 原 #98A2AE */
--color-primary: #8A5A00;            /* 原 #1F5E9C */
--color-primary-hover: #6F4900;      /* 原 #184C7F */
--color-primary-active: #5A3B00;     /* 原 #123A61 */
--color-primary-subtle: #FFF1C9;     /* 原 #E8F1FA */
--color-primary-border: #F3D289;     /* 原 #BFD4E8 */
--color-on-primary: #FFFFFF;         /* 不变 */
--color-link: #8A5A00;               /* 原 #185E9E */
--color-term-underline: #8A6B2F;     /* 原 #5E8BB8 */
--color-success: #1F6B3A;            /* 原 #176B30 */
--color-success-subtle: #E8F5E9;     /* 原 #E6F4EA */
--color-warning: #8A4B00;            /* 原 #8A5A00 */
--color-warning-subtle: #FFEFD6;     /* 原 #FFF4D6 */
--color-danger: #B3261E;             /* 原 #B42318 */
--color-danger-subtle: #FDECEA;      /* 原 #FEF3F2 */
--color-selection: #FFE08A;          /* 原 #CFE3F7 */
--color-focus-ring: #8A5A00;         /* 原 #1F5E9C */
--color-overlay: rgba(58, 46, 18, 0.45);
--color-overlay-strong: rgba(58, 46, 18, 0.86);
--shadow-sm: 0 1px 2px rgba(90, 64, 10, 0.06);
--shadow-md: 0 4px 12px rgba(90, 64, 10, 0.10);
--shadow-lg: 0 12px 32px rgba(90, 64, 10, 0.16);

/* 新增品牌令牌（追加在 :root 末尾） */
--color-brand-yellow: #FFC93C;
--color-brand-yellow-soft: #FFE9A8;
--color-brand-yellow-deep: #F7B900;
--color-brand-ink: #3A2E12;
--color-action-bg: #FFC93C;
--color-action-bg-hover: #F7B900;
--color-action-bg-active: #E9A800;
--color-on-action: #3A2E12;

/* 新增奶龙装饰令牌（装饰只给"底"和"描边"，不给"字"） */
--color-mascot-surface: #FFF3D4;
--color-mascot-border: #F0D79A;
--color-pattern-line: #C79A3E;
--shadow-action: 0 1px 0 rgba(90, 64, 10, 0.12);

/* 阅读页专用令牌（保持原变量名） */
--reader-translation-bg: #FFF6E3;
--reader-translation-border: #F0B84A;
--reader-term-underline: #8A6B2F;
--reader-failed-bg: #FDECEA;
--reader-failed-text: #B3261E;
--reader-highlight: #FFF1A0;
--reader-highlight-text: #2E2A20;
--reader-link-underline: #8A5A00;
--reader-paper: #FFFDF7;
--reader-measure: 700px;
```

### 2.4 三处必须改的组件级样式（否则会出现"黄底白字"或"棕色 Logo"）

`--color-primary` 从蓝改成墨金后，以下 3 处在原代码里直接把 primary 当底色用，必须同步改；其余组件全部靠变量自动变暖，无需改动。

```css
/* 1) base.css · 主按钮改成"奶黄底 + 深棕字"（唯一允许大面积用黄的地方） */
.btn-primary {
  background: var(--color-action-bg);
  color: var(--color-on-action);
  border-color: var(--color-brand-yellow-deep);
  box-shadow: var(--shadow-action);
}
.btn-primary:hover:not(:disabled) { background: var(--color-action-bg-hover); }
.btn-primary:active:not(:disabled) { background: var(--color-action-bg-active); }

/* 2) AppShell.vue · Logo 方块（原 background: var(--color-primary) 会变成深棕块） */
.shell-logo-mark {
  background: var(--color-brand-yellow);
  color: var(--color-brand-ink);
  border: 1px solid var(--color-brand-yellow-deep);
}

/* 3) ProgressBar.vue · 进度轨道（原用 bg-sunken，改成淡黄轨道更"奶"；填充仍是 primary，4.93:1 ≥3:1） */
.progressbar-track { background: var(--color-brand-yellow-soft); }
```

> 为什么主按钮不直接复用 `--color-primary`：`--color-primary` 同时被 25 处文字/图标/焦点引用（`.stat-link`、`.tab.is-active`、`.rt-progress`、`outline-item.is-active` 等）。若把它设成奶黄，这 25 处会全部掉到 1.45:1。所以采用「primary = 墨金（文字层）/ action = 奶黄（底）」的双令牌，改一处 CSS 即可，不动 25 处调用。

> **组件零硬编码（架构约束，验收硬指标）**：除 `tokens.css` 与 SVG 素材内部，组件与样式文件里不得出现 `#RRGGBB`、`rgb()`、`rgba()`、`hsl()` 字面量。落地后用下面这条命令复核，命中只允许出现在 `styles/tokens.css`：
>
> ```powershell
> Select-String -Path frontend\src\**\*.vue,frontend\src\**\*.css -Pattern '#[0-9A-Fa-f]{3,8}\b|rgba?\(' |
>   Where-Object { $_.Path -notlike '*styles\tokens.css' }
> ```
>
> 原来写在组件里的 `box-shadow: 0 1px 0 rgba(90, 64, 10, .12)` 这类值，一律提成令牌（本文已新增 `--shadow-action`）；SVG 素材内部的色值是文件常量，不算组件硬编码，但必须与 §2.1 调色表一致（见 ASSETS §A）。

### 2.5 状态与层次规则

- **层次只用三档**：画布 `#FFF8E7`（最底）→ 纸面 `#FFFDF7`（内容）→ 浮层 `#FFFFFF`（+ shadow）。不新增第四种底色。
- **选中态**：底色 `--color-primary-subtle` + 左边 3px `--color-primary`（导航）/ 2px 下划线（Tab）；文字同时变墨金 + 加粗，不只靠颜色。
- **失败**：浅红底 `#FDECEA` + 2px `#B3261E` 描边 + 文字；不允许只用红色边框。
- **成功**：浅绿底 `#E8F5E9` + `#1F6B3A` 文字 + 图标；不铺大面积绿。
- **警告**：`#FFEFD6` + `#8A4B00`；与主按钮的黄色区分（警告更橙、且只用于小面积）。
- **进度**：轨道淡黄 `#FFE9A8`，填充墨金 `#8A5A00`（4.93:1 / 旧轨道 5.19:1，非文本 ≥3:1）；百分比文字保持 `text-secondary`。
- **禁用**：`opacity: .55` 沿用，不加额外颜色。

### 2.6 深色主题（本轮策略）

- 本轮**不做**深色奶黄验收（与 v1 §10 一致：P5）。`[data-theme="dark"]` 保留 v1 深色值，只补品牌令牌，避免变量未定义：`--color-brand-yellow: #FFD666; --color-brand-yellow-soft: #4A3A14; --color-brand-yellow-deep: #E8B55B; --color-brand-ink: #2A2109; --color-action-bg: #FFD666; --color-action-bg-hover: #FFE08F; --color-action-bg-active: #E8B55B; --color-on-action: #2A2109;`（深黄底 + 深字 11.41:1）；装饰：`--color-mascot-surface: #3A3218; --color-mascot-border: #5A4A22; --color-pattern-line: #7A6533; --shadow-action: 0 1px 0 rgba(0, 0, 0, 0.40);`。
- 深色下阅读页仍按 v1：论文图不反相、不叠色、不降亮度。

---

## 3. 字体与阅读（长读页以对比度与舒适度优先）

### 3.1 字体族：保持不变（不引入 Web 字体）

| 令牌 | 值 | 说明 |
| --- | --- | --- |
| `--font-family-sans` | `-apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans SC", sans-serif` | 界面 + 中文译文 |
| `--font-family-serif-en` | `Georgia, "Times New Roman", "Noto Serif", "Songti SC", serif` | 英文原文 |
| `--font-family-mono` | `"SFMono-Regular", Consolas, "Liberation Mono", Menlo, monospace` | 公式 / 代码 / DOI |

理由：本项目规则是依赖先报批；Web 字体要额外体积与许可证。中文界面字体已经能表达"圆润"，可爱感由配色、圆角与插画承担，不由字体承担。

### 3.2 阅读页版式参数（照此设值，数值均已与现有 CSS 变量对齐）

| 参数 | 令牌 / 选择器 | 桌面（≥1024） | 平板（768–1023） | 手机（360–767） |
| --- | --- | --- | --- | --- |
| 正文字号（用户可调） | `--reader-size`（内联覆盖） | 17px 默认，15–22px | 同左 | 同左（默认 17，不缩小） |
| 英文原文行高 | `--reader-line-en` | 1.75 | 1.75 | 1.8（窄栏更松） |
| 中文译文行高 | `--reader-line-zh` | 1.8 | 1.8 | 1.85 |
| 正文测量宽（measure） | `--reader-measure` | 700px（≈74 字符/行 @17px Georgia） | 680px（≈72 字符/行） | 100%（受 16px 内边距限制） |
| 阅读列最大宽 | `--layout-reading-max` | 760px（三栏上限；文本实际 700px） | 680px | 100% |
| 原文与译文间距 | `--reader-pair-gap` | 6px | 6px | 8px |
| 段落配对间距 | `--reader-paragraph-gap` | 20px | 20px | 18px |
| 章节间距 | `--reader-section-gap` | 40px | 36px | 32px |
| 图注字号 / 行高 | `--reader-caption-size` | 13px / 1.6（不随正文字号放大） | 同左 | 13px / 1.65 |
| 公式 / 代码字号 | `calc(var(--reader-size) - 2px)` | 15px 起 | 同左 | 同左 |
| 段落缩进 | — | 无首行缩进（英文习惯），靠段间距 | 同左 | 同左 |

补充：
- **阅读字号口径（已确认）**：默认 **17px**（16–18px 是「默认正文的推荐区间」，不是硬上限）；英文行高 1.75、中文行高 1.8，均 ≥1.75。用户可调范围 **保留 15–22px**（B-14 既有行为，按现状验收）；架构 2026-12-09 明确不削掉 A+ 到 22px 的能力，本轮不改范围。
- 标题层级：H2 = `calc(var(--reader-size) + 5px)`，H3 = `+2px`，行高 1.35，字重 600（沿用现有 `BilingualBlock` 规则）。
- 数字统计统一 `font-variant-numeric: tabular-nums`（`.tabular`）。
- 中文不用斜体；英文强调用 600 字重，不用 `font-style: italic`。
- **行宽是本次唯一的排版改动**：现在 `.reader-article` 上限 760px，17px Georgia 长行约 76–80 字符，偏长。改为正文段落 `max-width: var(--reader-measure)`（700px）并居中，原文与译文共用同一容器宽度，左侧目录/右侧学习栏宽度不变。700px 在 17px Georgia 下约 74 字符/行，既比现状短，又落在产品 Y-04 要求的 640–760px 内。
  - 为什么不用 `66ch`：`ch` 取字体「0」的宽度，Georgia 约 0.55em，17px 时 66ch ≈ 620px，**会低于 Y-04 的 640px 下限**（测出来会被判不通过）。所以令牌改用 px 语义；如果以后换字体，仍按 640–760px 区间调，不要用 ch。
  - 验收口径（产品 REQ v1.7 D-02）：正文测量宽按 **640–760px 区间**判定，不按固定 760px；本轮取值 700px，测试按区间判。**架构师 2026-12-09 确认 700px（≈74 字符/行）；`66ch` 仅作参考值，不作为硬指标。**

### 3.3 原文 / 译文区分方式（四重线索，任一失效仍可区分）

| 线索 | 原文 | 译文 |
| --- | --- | --- |
| 字体族 | Georgia 衬线（`--reader-font-en`） | 系统无衬线（`--reader-font-zh`） |
| 背景 | 纸面 `#FFFDF7`，无块 | `#FFF6E3` 浅奶黄块 |
| 左侧色条 | 无 | 2px `#F0B84A`（装饰性，不承担唯一信息） |
| 语言标记 | `<p lang="en">` | `<p lang="zh-CN">`（读屏可辨） |

- 译文块圆角 6px、内边距 `2px 12px`（沿用 `BilingualBlock` 现有值），不加大圆角、不加阴影，避免"卡片化"打断阅读。
- 译文块背景不得比正文更深：`#FFF6E3` 与纸面亮度差约 1.6%，只做"轻轻托一层"。
- 标题的译文小一号、无底色、无左条（沿用现有规则），避免标题区出现两个色块。

### 3.4 图注、公式、表格、代码

| 元素 | 规格 | 颜色 |
| --- | --- | --- |
| 论文插图 | `max-width:100%; height:auto; object-fit:contain`，容器圆角 4px、1px 边框，**不裁剪、不 cover、不加滤镜、不叠色**，最大高 70vh | 容器描边 `#F2E4C8`，底 `#FFFDF7` |
| 图注（原文） | 13px / 1.6，衬线 | `#5C5346` |
| 图注（译文） | 13px / 1.6，无衬线，上方 2px 间距 | `#5C5346` |
| 图注与图 | 8px | — |
| 公式 | 等宽、`overflow-x:auto`、左 3px 竖线，**不翻译、不回炉** | 竖线 `#E8D5AE`，底 `#FFF4E0`，文字 `#2E2A20` |
| 表格 | 表头 `bg-sunken`，1px 分隔线，横向滚动在容器内 | 表头底 `#FBEFD4` |
| 代码 | 等宽 14px / 1.6，圆角 4px | 底 `#FBEFD4` |
| 参考文献 | 英文保留，13px，`#5C5346`，不做黄色高亮 | — |

> 公式、表格、代码、论文插图这四类**不允许**加吉祥物、贴纸、纹理或黄色底纹；它们的容器背景可以是 `bg-subtle`，但不得用 `brand-yellow`。

### 3.5 长读舒适度策略（可复核的 5 条）

1. 正文对比度 ≥ 13.3:1（远超 4.5:1），且比原蓝灰方案（14.4:1）差异在感知阈值内。
2. 阅读正文区背景统一 `#FFFDF7`，**不含纹理、不含插画**；纹理只出现在正文列之外的外边距，且 ≥1280px 才显示。
3. 阅读页的暖色只来自纸面与译文底；工具栏、目录栏、学习栏保持纸面色 + 1px 边框，不做黄色大块。
4. `prefers-reduced-motion` 沿用 v1：关闭平滑滚动、骨架闪烁、淡入。
5. 关灯/夜间场景本轮不新增（深色不验收）；如果用户在系统开了深色，页面仍以浅色呈现，不做半成品深色。

---

## 4. 手机端布局（360px 起）

断点沿用 v1：`xs 360–767 / sm 768–1023 / md 1024–1279 / lg 1280–1439 / xl 1440–1919 / 2xl ≥1920`。最小支持宽度 360px，320px 不出现整页横向滚动。**产品验收视口**为桌面 1920/1440/1280/1024、平板 768、手机 430/390/375：这三档都在 360 之上，其中 375 为最窄必测档、430 为最宽必测档，全部按单列阅读验（Q6：手机不做左右排布）。

### 4.1 全局移动端参数

| 项 | 值 |
| --- | --- |
| 页面左右内边距 | 16px（`--layout-mobile-gutter`） |
| 卡片内边距 | 16px（桌面 20–24px） |
| 卡片间距 | 12px（桌面 16–24px） |
| 主按钮高度 | 44px（桌面 32px；`.btn-lg` 桌面 40 → 移动 48） |
| 次按钮 / 图标按钮热区 | ≥44×44px（视觉可 32，热区用 padding 补到 44） |
| 表单控件高度 | 44px（桌面 40px） |
| 正文最小字号 | 14px（界面）/ 17px（阅读） |
| 底部标签栏 | 高 56px + `env(safe-area-inset-bottom)` |
| 圆角 | 卡片 12px（移动用 12 更有"软"感，桌面保持 8px） |

### 4.2 首页（Dashboard）

- 页头：标题 22px（`--font-size-xl`）+ 副标题 14px，纵向排列；"＋ 新建阅读"按钮**全宽 48px**，跟随标题下方。
- 快捷导入卡：输入框与按钮改为纵向（各 100%，按钮 44px）；卡片右上角不放装饰（移动端隐藏 `mascot-peek`）。
- 统计卡：3 列 → **1 列**（360px 单列），卡片高度 92px，数字 32px 与标签同左对齐；三张卡之间 12px。
- 首次使用卡：步骤列表 14px / 1.7，吉祥物移到卡片底部居中（96px），不占正文宽度。
- 最近阅读：标题 + 元信息两行，进度条整行；右侧"继续阅读 →"移到元信息下一行，避免挤压标题。
- 移动端隐藏：页头 hero 吉祥物、快捷卡 peek、统计卡 mini 头（保留卡片配色与圆角即可）。

### 4.3 上传页

- 页面宽 `--layout-form-max: 720px` 不变，移动端 100%。
- Tab 切换：两段等宽（各 50%，44px 高）。
- 拖拽区（`DropZone`）：`min-height: 200px` 保留；**内部图不放**，只在它上方放一行 80px 吉祥物 + 气泡文案；拖拽区左右内边距 16px，图标 32px。
- 已选文件行：文件信息与"开始上传"按钮**纵向**，按钮全宽 44px。
- 上传进度：进度条 6px 高（桌面 4px），百分比文字 13px，同行右对齐。
- 任务进度卡：4 个步骤从横向 `flex-wrap` 改为 **2×2 网格**（每格 44px 高，圆点 + 阶段名 + 状态两行），`当前阶段` 文字 13px 不换行；进度条 6px。禁止把步骤压成一行小字。
- 完成态吉祥物：移动端隐藏（垂直空间紧张，优先"开始阅读"按钮）。
- 底部安全区：页面 `padding-bottom: calc(40px + env(safe-area-inset-bottom))`，避开底部标签栏。

### 4.4 阅读页

- 工具栏沿用现有两行结构（56px 首行 + 44px 第二行）：第一行返回/目录/标题/状态，第二行 原文·双语·译文 / 上下·左右 / A- A+ / 进度；字号按钮热区 44px，段控按钮 36px 高。
- 正文：`padding: 16px`，`--reader-size` 默认 17px；`max-width:100%`；段落间距 18px；译文块内边距 `2px 10px`。
- 三栏：<1024px 目录/学习栏变抽屉，宽 90vw / 92vw，遮罩 `rgba(58,46,18,.45)`；打开时禁滚动。
- 论文插图：宽 100%，高 auto，`max-height: 70vh`，不裁剪；点击进灯箱（`90vw × 85vh` 内 contain）。
- 图注：13px，两行内换行，不截断。
- 术语弹卡：宽 `min(340, 100vw - 24)`（现有逻辑），位置 fixed，不因新增装饰改变；**任何装饰不得设置高于 `--z-popover` 的层级**。
- 回到顶部按钮：48×48，右下 16px，`bottom: calc(80px + env(safe-area-inset-bottom))`，不压正文最后一段（正文底部留 `--space-11`）。
- 隐藏项（≤767）：目录栏底部吉祥物、工具栏头像、正文纹理（移动端本来不放）。

### 4.5 栅格与缩放

- 首页统计卡：桌面 `repeat(3, minmax(0,1fr))` → 移动 `1fr`（不改 HTML，只改 `grid-template-columns`）。
- 上传页：桌面单列（720 上限）→ 移动单列 100%，无变化。
- 阅读页：桌面「目录 200–260 + 正文 ≤760 + 学习栏 290–340」→ 移动单列 + 两个抽屉。
- 图片：统一 `max-width:100%; height:auto`，禁止 `cover`；用户 200% 文字缩放时图片不放大、不溢出容器。
- 安全区：底部标签栏、阅读页底部按钮、抽屉底部都加 `env(safe-area-inset-bottom)`；顶部不加（避免与浏览器 UI 打架）。

---

## 5. 奶龙素材：交付了什么、为什么不是"官方奶龙"

### 5.1 结论（重要，请先读）

1. **本轮交付的是原创吉祥物「奶黄小龙」**（7 个手写 SVG），形态语言参照"奶龙式"的圆头、奶黄、小短手、腮红，但**不是**官方奶龙形象，不含任何第三方素材。
2. **没有交付任何真实「奶龙」IP 图片**。原因：奶龙 IP 归**第七印象文化传媒（深圳）有限公司**，商用/公开使用需书面授权；公开渠道（微信表情商店、社交平台流传图、第三方聚合站）不构成授权。把来源不明的图放进 `frontend/public` 会把这个风险写进代码库，因此我不放。
3. 真实奶龙素材的**来源、授权状态、替换规范**记录在 `docs/design/ASSETS-奶龙素材清单-v1.md`：负责人已批准「仅本地演示、不对外发布」，实际文件放独立目录 `local-nailong/`（不进公开仓库、不部署、不对外传播，截图仅给负责人并标注 `local-only`）；其余候选来源仍只登记不用。

### 5.2 视觉规范（吉祥物怎么用才不土）

| 项 | 规范 |
| --- | --- |
| 原型 | 圆头（头身比约 1:1.1）、奶黄身体、浅米色肚子、两只小角、腮红、无描边阴影的扁平风 |
| 线宽 | 统一 1.5px（160 画布），小尺寸（≤48px）用 1.2px |
| 留白 | 素材四周自带 ≥8%（画布内），使用时不再裁切 |
| 朝向 | 默认朝右；需要朝左时用 `transform: scaleX(-1)`（整图镜像，不改细节） |
| 尺寸梯度 | 28 / 48 / 72 / 88 / 96 / 112 / 176px 七档，中间值不用，避免半像素模糊 |
| 透明度 | 只允许整图 `opacity: .9–1`；不做半透明贴纸、不做彩色滤镜 |
| 禁止 | 不叠在文字上、不做按钮图标、不做加载动画的主角（加载用骨架） |
| 动效 | 不新增循环动画；只允许 hover 时 `transform: translateY(-2px)`（120ms，`prefers-reduced-motion` 下关闭） |

### 5.3 文件与位置

| 文件 | 画布 | 形象 | 主用途 |
| --- | --- | --- | --- |
| `brand/mascot-hello.svg` | 160×160 | 挥手打招呼 | 首页页头 / 上传页引导 |
| `brand/mascot-peek.svg` | 120×120 | 探头 + 两爪 | 首页快捷卡角 / 空态 / 目录栏底 |
| `brand/mascot-read.svg` | 160×160 | 抱书阅读 | 首页首次使用卡 / 阅读文末 / 解析中 |
| `brand/mascot-cheer.svg` | 160×160 | 举双手庆祝 | 上传完成态 |
| `brand/mascot-sad.svg` | 160×160 | 沮丧（含一滴泪） | 404 / 页面级失败 |
| `brand/mascot-head.svg` | 64×64 | 头像 | 小尺寸徽标 / 工具栏 |
| `brand/pattern-scales.svg` | 120×120 | 无缝鳞片纹理 | 画布背景（透明度已烘焙 16%/10%） |

素材已放入 `frontend/public/brand/`，可直接以 `/brand/xxx.svg` 引用（详见第 7 节）。

---

## 6. 放图位置（明确到组件与尺寸）

### 6.1 首页 `DashboardView.vue`

| # | 位置 | 素材 | 桌面（≥1024） | 平板（768–1023） | 手机（≤767） | 实现 | 遮挡约束 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| H1 | 页头右侧新增 `.dashboard-hero`（`.page-header` 内第三个 flex 项） | `mascot-hello.svg` | 176×176（≥1280）；1024–1279 降 132×132，与标题/CTA 抢空间时隐藏 | 132×132 | **隐藏** | `<img>` | 与标题/副标题/CTA 同一 flex 行，`flex: 0 0 auto`；不给 absolute，不压标题；1440/1280 首屏 CTA 与标题不得换行 |
| H2 | 快捷导入卡右下角 `.quick-url::after` | `mascot-peek.svg` | 96×96，`bottom:8px; right:8px` | 隐藏 | 隐藏 | CSS 背景图（伪元素） | 卡片 ≥1024 时 `padding-right: 120px`，输入框与"前往导入"按钮不被覆盖；层级 `z-index:0` |
| H3 | 统计卡右上角 `.stat-card::before` | `mascot-head.svg` | 28×28，`top:10px; right:10px`，`opacity:.92` | 28×28 | 隐藏 | CSS 背景图（伪元素） | 数字在左下、标签在上，不重叠；`pointer-events:none` |
| H4 | 首次使用卡 `.first-use`（仅 `firstUse` 为真时存在） | `mascot-read.svg` | 112×112，绝对右列（`display:flex; gap:24px`） | 96×96 | 96×96，移到卡片底部居中 | `<img>` | 不与步骤列表重叠：桌面右列固定宽，移动端换行 |
| H5 | 最近阅读空态 `.recent-empty` | `mascot-peek.svg` | 88×88 左 | 88 左 | 88 上（居中） | `<img>` | 文本在右/下，`flex-wrap`；不压"新建阅读"按钮 |
| H6 | 全局画布纹理 `.shell` | `pattern-scales.svg` | `background-image`，`120px` 平铺，`background-attachment: fixed` | 同左（不 fixed） | 隐藏（省电 + 避免视觉噪声） | CSS 背景 | 只在画布层；卡片/正文自带底色，纹理不会透到文字下 |

### 6.2 上传页 `UploadView.vue` + `JobProgress.vue`

| # | 位置 | 素材 | 桌面 | 平板 | 手机 | 实现 | 遮挡约束 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| U1 | 拖拽区**上方**新增一行 `.upload-mascot`（DropZone 之外） | `mascot-hello.svg` | 96×96 + 气泡文案 | 88 | 80 | `<img>` + 文本块（同一 flex 行） | 在 DropZone 上方独占一行；**绝不放进虚线框内**，不遮挡"拖拽文件到此处/点击选择"与大小提示 |
| U2 | 上传页 URL Tab 面板 `.upload-panel` 右上角（仅轻装饰） | 不放图 | — | — | — | — | 避免分散注意力；URL 表单保持纯净 |
| U3 | 任务完成态（`JobProgress` 的 `doneStep.state === 'done'/'warning'`） | `mascot-cheer.svg` | 88×88，`.job-actions` 下一行右对齐 | 88 | **隐藏** | `<img>` | 独立一行，不覆盖进度条、百分比、阶段文字与按钮 |
| U4 | 页面级失败 / 重复论文对话框 | 不放图 | — | — | — | — | 失败场景保持严肃，用 `ErrorState` 现有图标 |

### 6.3 双语阅读页 `ReaderView.vue` / `OutlineSidebar.vue`

| # | 位置 | 素材 | 桌面 | 平板 | 手机 | 实现 | 遮挡约束 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| R1 | 文末 `.reader-end`（"已到达文末"处） | `mascot-read.svg` | 72×72，居中，替换纯文字节点 | 72 | 64 | `<img>` + 文字 | 只在文末，正文段落之间**零装饰** |
| R2 | 目录栏内容末尾（**不是**栏底固定） | `mascot-peek.svg` | 104×104，`position: static; margin-top: 24px` | 抽屉内隐藏 | 隐藏 | `<img>` | 作为目录滚动内容的一部分，随列表一起滚走；**禁止 sticky/fixed**（Y-06③：阅读页正文区不允许固定悬浮装饰）；与最后一个目录项间距 ≥12px |
| R3 | 解析中 / 未就绪状态卡 `.reader-state-card` | `mascot-read.svg` | 96×96，标题上方居中 | 96 | 88 | `<img>` | 状态卡是独立页面，不与正文共存 |
| R4 | 404 / 论文不存在 `.reader-state-card` | `mascot-sad.svg` | 96×96 | 96 | 88 | `<img>` | 同上；不加大红大绿 |
| R5 | 工具栏 `.rt-left` 前（可选，P2） | `mascot-head.svg` | 28×28，仅 ≥1440 显示 | 隐藏 | 隐藏 | `<img>` | 工具栏 56px 高，28px 头像不挤压标题；<1440 隐藏避免拥挤 |
| R6 | 正文区 / 插图 / 图注 / 公式 / 表格 / 术语弹卡 / 单词弹卡 / 灯箱 | **禁止放任何装饰** | — | — | — | — | 见 §6.5 硬约束 |

### 6.4 其他页面（本轮不动，只吃配色）

我的论文 `PaperListView` / 词库 `VocabularyView` / 复习 `ReviewView` / 设置 `SettingsView`：只跟随令牌变暖，**不加**吉祥物（页面密度高、信息优先）。如后续要加，同类"空态 + 页头"位置，不改布局。

### 6.5 放图硬约束（前端自检用，违反即打回）

1. 上传拖拽区（`.dropzone` 虚线框内部）、"开始上传"/"开始阅读"/"重试"按钮、文件选择 input 的可点区域：**任何装饰都不得覆盖**。
2. 任务进度卡的百分比数字、`当前阶段` 文案、4 个步骤文字：不被图遮住，也不因图产生横向挤压换行。
3. 论文插图、图注、公式、表格、双语正文、术语弹卡、单词弹卡、图片灯箱：**装饰数量 = 0**。
4. 所有装饰 `pointer-events: none`、`aria-hidden="true"`、`alt=""`，不参与 Tab 顺序，不被读屏读成内容。
5. 装饰层级 ≤ `--z-base`（或伪元素 `z-index:0`）；**任何装饰不得高于 `--z-popover`**，不得盖住浮卡、抽屉、Toast、对话框。
6. 装饰不改变任何点击热区与滚动高度；不产生横向滚动条（360px 必检）。
7. 动效只允许 120ms 的 2px 上移；`prefers-reduced-motion` 下为 0。
8. 不使用 emoji 代替插画（🐉 等），不用第三方图床外链。
9. **安全间距（Y-05）**：装饰与受保护区域（拖拽区、选择/上传/获取按钮、进度条与百分比、四步状态文字、论文插图、图注、公式块、表格容器、双语正文行、对话框与浮卡）的边界间距 ≥ 8px；任何视口下不得覆盖一个文字像素。在 1920/1440/1280/1024/768/430/390/375 逐档截图核对。

---

## 7. 落地方式（背景图 / `<img>` / 伪元素，谁用哪个）

### 7.1 判断规则

| 用途 | 方式 | 理由 |
| --- | --- | --- |
| 全局画布纹理 | **CSS `background-image`**（`.shell`） | 纯装饰、随滚动重复、不需要 alt，不进 DOM |
| 卡片角 / 统计卡小头像 | **CSS 伪元素 `::before/::after` + background-image** | 不占 DOM、不参与布局；必须有预留 padding |
| 主体吉祥物（页头、空态、文末、完成态） | **`<img>`** | 需要宽高属性防 CLS、需要 `alt=""`+`aria-hidden`、需要按断点换尺寸 |
| 气泡文案 | **真实元素 `<span>`**（不是伪元素） | 文本要参与排版与换行；装饰性文案用 `aria-hidden="true"` |
| Logo 方块 | **纯 CSS**（`background` + `color`） | 不新增图片，可主题化 |

### 7.2 目录与引用

- **唯一素材目录**：`frontend/public/brand/`（Vite 静态目录，不经过打包 hash）。
  - 新增/复制：7 个 SVG 已放入，文件名见 §5.3。
  - 引用：`<img src="/brand/mascot-hello.svg" ...>`；CSS：`background-image: url('/brand/pattern-scales.svg')`。
  - 不要放到 `src/assets` 再 import：同一个图同时被 CSS 与 `<img>` 引用时，`src/assets` 需要两套写法（`url('~@/...')` / `new URL`），容易出错。
  - `public/` 目前不存在，本次新建，只放 `brand/`，不放其他静态资源。
- 不建议放到 `docs/design/assets`：设计稿目录会被打包工具忽略，复制两份必然漂移；`docs/design/ASSETS-奶龙素材清单-v1.md` 只记录清单，不存二进制。

### 7.3 建议的代码落点（只给位置，不改代码）

| 文件 | 改动 |
| --- | --- |
| `src/styles/tokens.css` | 替换 §2.3 的浅色变量值；追加品牌令牌；补深色品牌令牌（§2.6） |
| `src/styles/base.css` | `.btn-primary` 三态改色（§2.4-1）；`.card` 边框/阴影随令牌即可；移动端按钮高度 44px（新增 `@media (max-width:767px)`） |
| `src/styles/reader.css` | `.reader-content` 移动端 padding；`.reader-article` 正文测量宽（`--reader-measure`＝700px，移动 100%）；正文列背景与纹理（仅外边距）；`padding-bottom` 安全区 |
| `src/components/AppShell.vue` | `.shell-logo-mark` 改黄底棕字；`.shell` 加纹理背景（≥768）；移动按钮 44px |
| `src/views/DashboardView.vue` | H1–H5 插槽（新增元素 + 少量 scoped CSS） |
| `src/views/UploadView.vue` | U1 引导行（新增元素 + scoped CSS） |
| `src/components/upload/JobProgress.vue` | U3 完成态图（`v-if` 放在 `.job-actions` 之后）；移动端步骤 2×2 网格 |
| `src/views/ReaderView.vue` | R1 文末图；R3/R4 状态卡图 |
| `src/components/reader/OutlineSidebar.vue` | R2 栏底图 |
| `src/components/reader/ReaderToolbar.vue` | R5 头像（P2 可选） |
| `frontend/public/brand/*.svg` | 已就位，无需改动 |

### 7.4 性能与降级

- 7 个 SVG 合计 < 12KB，无需懒加载；`pattern-scales.svg` 由浏览器缓存。
- 所有 `<img>` 必须写 `width`/`height`（防 CLS）；除 hero 外可加 `loading="lazy"`。
- 图片加载失败时：`<img>` 隐藏即可（`onerror="this.style.display='none'"` 不建议内联脚本，可用 CSS `img[data-decor]` + 空 alt，失败不影响布局；装饰图崩了不允许出现破图图标，建议加 `alt=""` 后浏览器天然不显示图标）。
- 若后续换成真实奶龙 PNG：保持文件名、画布与显示尺寸不变，只替换文件 → 布局零改动（见 ASSETS §C）。

---

## 8. 实施顺序（前端按这个顺序做，风险最低）

| 优先级 | 内容 | 预计 |
| --- | --- | --- |
| P0-1 | `tokens.css` 变量覆盖 + 品牌令牌 | 30 分钟 |
| P0-2 | `base.css`：`.btn-primary` 三态、移动端按钮 44px | 20 分钟 |
| P0-3 | `AppShell.vue`：Logo 黄底、画布纹理 | 20 分钟 |
| P1-1 | 首页 H1/H2/H4/H5（`<img>` 插槽 + 空态） | 60 分钟 |
| P1-2 | 上传页 U1 + `JobProgress` U3 + 移动 2×2 步骤 | 60 分钟 |
| P1-3 | `reader.css` measure + 纸面 + 移动 padding | 30 分钟 |
| P2-1 | 阅读页 R1/R2/R3/R4 | 40 分钟 |
| P2-2 | R5 工具栏头像（可选）、H3 统计卡小头像 | 20 分钟 |

**P0 做完就能截第一张"整体变暖"的图**，P1 做完首页/上传页可验收，P2 做完阅读页可验收。建议每完成一个 P 级给我一张 1440px + 360px 截图，我按第 9 节逐条对。

---

## 9. 验收清单（我在真实页面上逐条对照，前端也照此自检）

### 9.1 P0 · 色彩与层次

- [ ] 画布 `#FFF8E7`、卡片 `#FFFDF7` 肉眼可分；卡片有 1px 暖边框 + 极淡阴影，不靠色差硬撑。
- [ ] 主按钮：奶黄底 + 深棕字，hover 变 `#F7B900`，active 变 `#E9A800`；文字始终 ≥4.5:1（实测 6.37–8.66）。
- [ ] 次按钮：奶白底 + `#A08A5F` 边框 + 深棕字，hover 底色 `#FFF4E0`。
- [ ] 正文 `#2E2A20`、次要 `#5C5346`、三级 `#6B6153` 三档可分；占位色不被当成正文。
- [ ] 分割线 `#F2E4C8` 只做装饰；输入框边框 ≥3:1。
- [ ] 选中/高亮：导航选中 = `#FFF1C9` 底 + 3px 墨金左边 + 加粗；Tab = 2px 下划线。
- [ ] 成功/警告/失败三色互不混淆，且都有文字或图标，不只靠颜色。
- [ ] 全站无"黄底白字"、无"黄字白底"、无黄色细线（`#FFC93C` 只出现在底色块里）。
- [ ] 无组件残留蓝色（旧 `#1F5E9C`/`#E8F1FA`/`#F0F6FB` 全部消失）。
- [ ] 组件零硬编码：全库 grep 十六进制 / `rgba(` 只命中 `styles/tokens.css`；装饰只用 `--color-mascot-surface` / `--color-mascot-border` / `--color-pattern-line` / `--shadow-action`。

### 9.2 P1 · 首页与上传页

- [ ] 首页 1440 / 768 / 360 三档：页头不重叠，CTA 可见；360 下 hero 图隐藏。
- [ ] 快捷导入卡：输入框、按钮完整可点，未被 peek 图覆盖（桌面右内边距 120px）。
- [ ] 统计卡在 360px 为单列，数字、标签齐全，小头像不压数字。
- [ ] 首次使用卡：图与步骤列表不重叠；360px 下图为独立一行。
- [ ] 最近阅读空态：图与文案、按钮不重叠。
- [ ] 上传页：吉祥物在虚线框**外**，拖拽区、大小提示、点击区域 100% 可点。
- [ ] 上传页 360px：已选文件行纵向，按钮 44px 全宽；无横向滚动。
- [ ] 任务进度卡：百分比、阶段文字、4 步在 360px 可读（2×2），完成态图不遮按钮。
- [ ] 上传成功 → 完成态出现庆祝图且不改变卡片高度导致按钮跳动（预留容器高度）。

### 9.3 P2 · 阅读页

- [ ] 1440px：正文测量宽 700px（在 Y-04 的 640–760px 内），约 74 字符/行；放大到 22px 仍不溢出、不出现整页横向滚动。
- [ ] 原文衬线、译文无衬线 + 浅奶黄底 + 左条；关掉颜色（灰度）仍能区分（字体 + 底块）。
- [ ] 译文底 `#FFF6E3` 不降低文字对比；图注 13px 不随正文字号放大。
- [ ] 论文插图：比例不变、不裁剪、无滤镜；图注紧跟其下；灯箱可开可关（Esc）。
- [ ] 公式、表格：容器内横向滚动，不加黄色底纹，不被装饰覆盖。
- [ ] 术语弹卡、单词弹卡：打开时不被任何装饰遮挡，层级正确，Esc/点外部关闭。
- [ ] 文末吉祥物只在"已到达文末"，段落之间 0 装饰；目录栏底部图不盖目录项。
- [ ] 解析中/404 状态卡装饰正常，且不出现"可爱图 + 错误红"的刺眼组合。
- [ ] 360px：工具栏两行可用，字号按钮 ≥44 热区；底部按钮避开 safe-area；图片宽 100% 不裁切。
- [ ] 阅读页无纹理透到正文下面（正文列背景为纯 `#FFFDF7`）。

### 9.4 无障碍与工程

- [ ] 所有装饰 `aria-hidden="true"` + `alt=""`，不进 Tab 顺序；键盘可达项与改版前一致。
- [ ] 焦点环 `#8A5A00` 在奶白、奶黄底上都可见（≥3:1）。
- [ ] `prefers-reduced-motion` 下装饰无位移、无淡入。
- [ ] 200% 文字缩放 + 320px 宽度：无内容丢失、无整页横向滚动。
- [ ] 深色主题（不验收）下不出现未定义变量导致的透明/黑块。
- [ ] `npm run build` 通过；`frontend/public/brand/` 下 7 个文件被正确复制到 `dist/brand/`。
- [ ] 全站无第三方图片外链、无新增依赖、无 Web 字体请求。

### 9.5 我的复核方式（交付后执行）

1. 等前端给出可运行的改版页面（本地 dev 或 dist）。
2. 抓 1440×900、768×1024、360×800 三档截图：首页、上传页（含选中文件 + 进度卡）、阅读页（双语上下 / 左右 / 译文三种模式，含一张插图 + 公式 + 术语弹卡）。
3. 按 9.1–9.4 逐条打勾，输出「截图 + 问题清单（编号、截图位置、期望值、当前值、严重度 P0/P1/P2）」。
4. 问题清单回给前端，P0 全清后我再出复核结论；结论同步给项目架构设计师。

---

## 10. 裁决记录（2026-12-09，架构设计师 + 产品 REQ）

| 编号 | 事项 | 裁决 | 落地 |
| --- | --- | --- | --- |
| Q-Y1 | 主按钮方案 | **批准**：奶黄底 `#FFC93C` + 深棕字 `#3A2E12`（8.66:1），hover/active/描边按设计值；「奶黄只做底不做字」为硬规则 | §2.4、§2.5 |
| Q-Y2 | 真实「奶龙」IP | **负责人最终定：本轮只做奶龙主题、仅本机学习练习，直接用官方公开图**。已交付 6 张不同官方原画（`local-nailong/nailong-01~06.png`）+ favicon + 清单（MANIFEST.md/json）；不对外发布/分发/上图床/部署/进公开仓库，截图仅负责人审阅并标 `local-only`。原创 SVG 保留作回退 | ASSETS §A.2、标注 §5.4 |
| Q-Y3 | 首页页头右列吉祥物 | **批准 176px**，条件：1440/1280 首屏标题与 CTA 不被挤压；1024 若拥挤降 132px 或隐藏；手机隐藏 | §6.1 H1、标注文档 §5.1 |
| Q-Y4 | 正文测量宽 | **已确认**：产品 REQ v1.7（D-02）定为 **700px**，测试按 **640–760px 区间**判定；**架构师 2026-12-09 确认 700px（≈74 字符/行），`66ch` 仅参考值**；A+ 到 22px 不得出现整页横向滚动 | §3.2、§9.3 |
| Q-Y5 | 深色主题 | **确认**：本轮只验收浅色，深色只补品牌/装饰变量防未定义，不出深色方案 | §2.6 |
| Q-Y6 | URL 提示文案 | 按产品 Q1 裁决**只改文案**，两句已定稿并交前端实施 | 标注文档 §7 |

> Q-Y4 的口径说明：架构批准文字里写的是 66ch，但同一句的底线是正文列 ≥640px，两者在 17px Georgia 下互相矛盾（66ch≈620px）。按底线执行 700px，同时满足产品 Y-04 的 640–760px 区间；如果后续要换字体，按 px 区间调，不要回到 ch。

---

## 11. 变更记录

| 版本 | 日期 | 变更 |
| --- | --- | --- |
| v1.0 | 2026-12-09 | 首版：奶黄色板（含对比度计算）、阅读排版、360px 移动端、7 个原创 SVG 素材、放图位置与硬约束、落地方式、验收清单。色彩章节覆盖 `TOKENS-v1.md` §1.2/§1.4/§9，其余章节沿用 v1。 |
| v1.1 | 2026-12-09 | 按架构约束修订：§2.1 合并为唯一「变量 → 新色值 → 对比度」总表（含新增变量）；新增奶龙装饰语义变量 `--color-mascot-surface/-border` 与 `--shadow-action`，组件不再出现任何色值/阴影字面量；补「组件零硬编码」落地命令与验收项；写明阅读字号默认 17px、推荐 16–18px、可调 15–22px 的口径与理由。变量名一律未改。 |
| v1.2 | 2026-12-09 | 按产品 REQ v1.2（Y-01~Y-16）修订：正文测量宽 `66ch/34em` 合并为 `--reader-measure: 700px`（`ch` 在 Georgia 下约 620px，会跌破 Y-04 的 640px 下限）；目录装饰改为随内容滚动、禁 sticky/fixed（Y-06③）；新增装饰与受保护区域 ≥8px 安全距硬指标（Y-05）；补齐 1920/1440/1280/1024/768/430/390/375 验收视口与单列口径（Y-12/Y-13）。逐插槽标注与 Y 对照另见 `UI-奶黄改版标注与验收对照-v1.md`。 |
| v1.3 | 2026-12-09 | 记录架构裁决：Q-Y1（奶黄按钮+深棕字）批准、Q-Y3 批准但 1024–1279 降 132px/拥挤隐藏、Q-Y4 以「正文列 ≥640px」为底线按 700px 执行、Q-Y5 只验收浅色、Q-Y2 交负责人在 item 29 选择、Q-Y6 文案定稿。§10 由「待确认」改为「裁决记录」。 |
| v1.4 | 2026-12-09 | 记录产品 REQ v1.3：D-02 确认测量宽 700px（按 640–760 区间判定）、D-03~D-07 回写 C1–C5 裁决、Q1 文案定稿为「DOI 需能导向公开 PDF」版本；§10 Q-Y4 与 §3.2 同步。 |
| v1.5 | 2026-12-09 | 记录架构 2026-12-09 确认：Q-Y4 定稿 700px（≈74 字符/行）、66ch 仅参考值、A+ 到 22px 无整页横滚仍验收；Q-Y2 负责人已选「官方奶龙仅本地演示」，素材落地 `frontend/public/brand/local-nailong/`（3 张 + README），不部署/不对外传播、截图仅给负责人并标注 local-only；Q-Y1/Q-Y3/Q-Y5/目录归属按原写执行。 |
| v1.6 | 2026-12-09 | 负责人改口径：本轮只做奶龙主题、仅本机学习练习，直接用官方公开图，旧原创「奶黄小龙」不再作主视觉（文件保留回退）。已交付 6 张不同官方原画 + favicon + MANIFEST（manifest.json），落点见标注 §5.4：首页/上传/论文/词库/复习/阅读六处；旧 3 个官方文件删除。 |

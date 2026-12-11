# PaperLingo AI 测试报告：注意力机制.pdf 验收测试

| 项目 | 内容 |
| --- | --- |
| 报告编号 | REPORT-ATTN-20261208-01 |
| 报告版本 | v1.2 |
| 测试日期 | 2026-12-08 21:00–21:12；P1 回归 21:30–21:35；P2 快测 21:46（+0800） |
| 测试工程师 | 测试工程师（Bot 05） |
| 需求基线 | PRD 1.0（25 章） |
| 被测系统 | PaperLingo AI MVP（backend FastAPI 127.0.0.1:8000，frontend Vite 127.0.0.1:5173） |
| 测试对象 | `D:\Users\23716\Desktop\论文\注意力机制.pdf` |
| 测试对象哈希 | SHA-256 `bdfaa68d8984f0dc02beaca527b76f207d99b666d31d1da728ee0728182df697`（2,215,244 字节，15 页） |
| 论文记录 | `34a8e008-ca4a-44b3-9022-4788f88b9af5`（原始文件完整记录）；`71fea6a2-9c4a-403b-ba2d-9af787508274`（仅追加尾部字节的等价副本，SHA-256 `9ce1cb44a229f2334994cd43128ca8876cb5ae1ef2d99269033abdd173847a67`） |
| 执行状态 | **部分执行**；未执行项见第 5 节，均不得视为通过 |

## 0. 结论摘要

**验收结论：不通过（需修复 P1 缺陷后回归）。**

> **v1.1 更新（2026-12-08 21:35）：** 独立环境 `paperlingo_test` / 8010 上 BUG-01~04 已全部回归通过（API + UI 路由拦截验证），详见第 9 节。v1.0 的“不通过”保留为基线记录；完整验收仍需补测第 5 节未执行项及残余 P2。

已实际验证通过的部分：

1. 文件导入链路可用：等价副本上传返回 201 并进入解析；同文件重复上传返回 409 `PAPER_DUPLICATE` 且携带已有 `paper_id`。
2. 解析任务成功：15 页、标题 "Attention Is All You Need"、Abstract（1140 字符）、arXiv ID 均正确提取；147 个块，`block_id` 无重复，`order_index` 严格递增。
3. 翻译链路稳定：126 个可译单元全部成功，0 个失败；147 条 TranslationEntry 与 147 个块一一对应，无孤儿、无缺失、无重复。
4. 原文保留：通过 API 下载的原始文件 SHA-256 与用户文件完全一致。
5. 已提取的 3 张图片字节哈希与 PDF 内嵌图片资源完全一致；翻译后图片哈希不变。
6. 已识别的 5 类术语（41 次出现）在译文中全部原样保留，无占位符残留。

阻断验收的主要问题（详见第 4 节）：

1. **P1**：第 1 页阅读顺序错误——首个内容块是页脚致谢，标题排第 2，作者行、页脚、版权声明交错，Abstract 排到第 16 个块；Figure 2 图注排在其图片之前。
2. **P1**：Figure 3–5 的矢量图完全没有提取，阅读页只有图注文字，没有图片、没有“查看原 PDF 页面”回退提示，属于静默缺失。
3. **P1**：公式被截断并拆成多个普通段落块；同时一个完整正文段落被误判为公式并整体跳过翻译（“We used the Adam optimizer…”）。
4. **P1**：目录被作者行、arXiv 戳、版权语句“scholarly works.”和脚注行“5 We used values…”污染；UI 目录前 10 项均不是章节。

## 1. 测试环境与执行说明

### 1.1 环境

| 项 | 值 |
| --- | --- |
| 操作系统 | Windows 11 |
| 后端 | FastAPI，`http://127.0.0.1:8000` |
| 前端 | Vite，`http://127.0.0.1:5173` |
| 数据库 | PostgreSQL 16（127.0.0.1:5433，库 paperlingo） |
| 缓存 | Redis 7（127.0.0.1:6381） |
| 翻译模型 | DeepSeek `deepseek-chat`（服务端持有 Key） |
| 认证模式 | `single_user` |
| 解析器 | PyMuPDF 2.2 |
| 浏览器验证 | Chrome Headless 渲染阅读页 DOM（默认双语模式） |

### 1.2 执行方式

1. 通过真实 HTTP API 执行上传/重复上传/解析/翻译/内容/图片/词汇接口。
2. 直接调用产品 `PdfParser` 对同一 PDF 做离线解析，与 API 结果交叉核对（不写数据库）。
3. 使用 Chrome Headless 打开阅读页，导出 DOM，核对 147 个阅读块、3 张图片、目录与公式渲染。
4. 所有图片哈希由独立脚本对 API 下载文件计算，并与 PyMuPDF 从原始 PDF 提取的嵌入图片字节核对。
5. 未修改数据库记录；未删除任何论文；未修改开发代码。

### 1.3 测试期间环境事件（影响结果有效性）

1. 20:48 上传的原始文件记录在核验过程中一度被软删除并恢复；架构师协调后于冻结窗口内清除软删标记，`34a8e008` 恢复为 `ready`。
2. 21:07:01 后端进程被重启（PID 24276 → 33204），并上线 CR-006（自动词汇提取停用）；我们的词汇任务被取消，错误码 `VOCABULARY_DISABLED`。
3. 因此：解析、翻译、图片、双语映射的结论来自重启前已完成的实测；词汇完整验收因环境变更中断，列为「未判定/未执行」。
4. 测试输入说明：`34a8e008` 为用户原始文件；`71fea6a2` 为排除重复记录干扰而生成的字节等价副本（仅在 PDF EOF 后追加注释字节，PDF 页数、文本块、内嵌图片流不变）。两者解析结果与翻译结果一致。

## 2. 执行结果总表

| 编号 | 检查项 | 方法 | 结果 | 关键证据 |
| --- | --- | --- | --- | --- |
| T-01 | 等价副本上传 | `POST /papers/upload` | 通过 | HTTP 201；paper `71fea6a2`；15 页；parse queued |
| T-02 | 同文件重复上传 | 再次上传原始文件 | 通过 | HTTP 409 `PAPER_DUPLICATE`，`existing_paper_id=34a8e008…`，`title=Attention Is All You Need` |
| T-03 | 原始文件保留 | `GET /papers/34a8e008…/file` + SHA-256 | 通过 | 下载文件哈希 `bdfaa68d…` 与源文件完全一致 |
| T-04 | 解析基本结果 | 详情/内容/目录接口 + 离线解析 | 部分通过 | 标题、摘要、arXiv ID 正确；147 块；但顺序/章节问题见 BUG-01/04 |
| T-05 | 翻译任务 | 任务接口 + 内容接口 | 通过 | 126/126 成功，0 失败；21 个 skipped（3 figure、7 formula、4 table、5 公式碎片段落、1 heading、1 reference） |
| T-06 | 双语块对应 | 147 条 TranslationEntry 与块比对 | 通过 | 147 条唯一 block_id；孤儿 0、缺失 0、重复 0；成功块 126/126 有非空译文 |
| T-07 | 已提取图片无损 | 图片文件 SHA-256 对比源 PDF 嵌入流 | 通过 | 3/3 哈希完全一致；尺寸一致（见 3.1） |
| T-08 | 图片覆盖 | 图注/图片块/回退检查 | **失败** | 原文 Figure 1–5，仅 Figure 1 与 Figure 2 的 2 个图像资源存在；Figure 3–5 无资源、无回退提示（BUG-02） |
| T-09 | 公式完整性 | 公式块文本 + 相邻块 + UI 渲染 | **失败** | 公式 1、2、6 被截断；碎片成为普通段落；正文段落被误判为公式并跳过翻译（BUG-03） |
| T-10 | 目录/章节结构 | outline 接口 + 阅读页 DOM 目录 | **失败** | 37 个 section、UI 目录 36 项，前 10 项为 arXiv 戳、作者行和“scholarly works.”；另有脚注“5 We used values…”被当成章节（BUG-04） |
| T-11 | 作者元数据 | PaperDetail | **失败** | `authors=[]`，页面作者行仅作为 heading 出现在正文/目录（BUG-05） |
| T-12 | 术语保护（已识别项） | 41 次受保护术语出现检查 | 部分通过 | 41/41 在译文中原样出现，无占位符残留；但机构名 “University of Toronto” 被译为“多伦多大学”（BUG-06）；98% 正式抽样未执行 |
| T-13 | 阅读页渲染 | Chrome Headless DOM | 部分通过 | 147 个 `reader-block`、3 个 `<img>`、4 个 `<table>`；默认双语；目录与顺序缺陷同 BUG-01/04；模式切换/术语点击未执行 |
| T-14 | 词汇提取 | 词汇接口 + 任务接口 | **未判定** | 已有 30 个词条；9 个多词词条缺音标；原记录词汇任务失败（`E_JSON`，10/36 单元失败，取消标志为 true）；干净副本任务被 CR-006 取消，无法完成验收 |
| T-15 | 原始文件不变性 | 解析/翻译前后哈希 | 通过 | API 下载原文件哈希始终为 `bdfaa68d…` |
| T-16 | 翻译缓存/耗时观察 | 任务时间戳 | 观察项 | 解析 43 s / 74 s；翻译 40 s / 61 s（命中缓存，非正式性能测试） |

## 3. 关键实测数据

### 3.1 图片哈希（全部相等）

| 图片 | 尺寸 | 产品保存资产 SHA-256 | 源 PDF 嵌入资源 SHA-256 | 结果 |
| --- | --- | --- | --- | --- |
| Figure 1 | 1520×2239 | `f0e88648…56637d` | `f0e88648…56637d` | 一致 |
| Figure 2（左） | 445×884 | `827a6c83…24c14d0` | `827a6c83…24c14d0` | 一致 |
| 未命名（Figure 2 右） | 835×1282 | `0cf5d2c7…b77d8645` | `0cf5d2c7…b77d8645` | 一致 |

完整哈希：
- Figure 1：`f0e88648b2624eb7aaedf794c8e74ee8131d5770999d501d55c496c3e856637d`
- Figure 2 左：`827a6c83e4853cf97569c4080e72f454ec1efc1e22e8c2c0198cc75d924c14d0`
- Figure 2 右：`0cf5d2c7cc2f368c97b4936094c5845265e464ab09bd1215ccee7742b77d8645`

### 3.2 翻译与 block_id

- 总块数 147；成功 126；跳过 21；失败 0。
- TranslationEntry 147 条；唯一 `block_id` 147；孤儿 0、缺失 0、重复 0。
- 成功块中译文为空：0。
- 译文中 `[TERM_数字]` 占位符残留：0。
- 成功块中译文与原文完全相同的 10 个：7 个作者/机构行、1 个邮箱行、1 个仅术语标题 “3.2 Attention”、1 个公式碎片段落。前 8 个属于作者信息被当作 heading 的结构问题，不是翻译失败。
- 77 个成功 paragraph 中仅 4 个不含中文：邮箱行、2 个公式碎片、1 个公式续行；正文普通段落均有中文译文。

### 3.3 阅读顺序（API 与 UI 一致）

前 18 个阅读块：

| order | 类型 | 原始文本（截断） |
| --- | --- | --- |
| 0 | paragraph | `∗ Equal contribution. Listing order is random...`（页脚致谢） |
| 1 | heading | `Attention Is All You Need` |
| 2 | heading | `arXiv:1706.03762v7 [cs.CL] 2 Aug 2023` |
| 3–7 | heading/paragraph | 作者行、机构、邮箱交错 |
| 8 | paragraph | `† Work performed while at Google Brain...` |
| 9 | paragraph | `31st Conference on Neural Information Processing Systems...` |
| 10 | paragraph | `Provided proper attribution is provided...` |
| 11 | heading | `scholarly works.` |
| 12–15 | heading | 其余作者行 |
| 16 | heading | `Abstract` |
| 17 | paragraph | Abstract 正文 |

源 PDF 中标题位于页面顶部、Abstract 紧随作者信息，页脚致谢位于页面底部；当前顺序与原始阅读顺序不符。

Figure 2：图注块 order 38，两个图片块 order 47、52；UI 先渲染图注，再渲染图片，和“图片→图注”的阅读流相反。

### 3.4 公式实测

| 问题 | 证据 |
| --- | --- |
| 公式 1 截断 | 公式块原文仅为 `Attention( Q, K, V ) = softmax( QK T`；缺失部分 `√ d k`、`) V (1)` 分别成为 order 53、54 的普通段落块；UI 在“公式（不翻译）”后把这些碎片当正文显示 |
| 公式 2 截断 | 公式块仅为 `MultiHead( Q, K, V ) = Concat(head 1 , ..., head h ) W O`；`i , KW K`、`i , V W V`、`i )` 等成为 order 70–72 的普通段落 |
| 公式 6 拆散 | `lrate = d − 0 . 5` 为公式块，续行 `model · min(...) (3)` 为 order 105 段落 |
| 正文误判为公式 | order 103 完整段落 `We used the Adam optimizer [ 20 ] with β 1 = 0 . 9 ...` 被标为 formula 且 `translation_status=skipped`，该段正文没有译文 |
| 公式计数 | formula 块共 7 个，其中至少 1 个为正文误判，至少 3 个展示公式不完整 |

### 3.5 图片覆盖

- 源 PDF 有 Figure 1–5 五组图注（Figure 1 第 3 页、Figure 2 第 4 页、Figure 3–5 第 13–15 页）。
- 产品只产生 3 个 figure 资源：Figure 1、Figure 2 左、Figure 2 右（无图号）。
- Figure 3–5 只有 caption 块，无 figure 块、无 `url`、无 `fallback.pdf_url`、无“查看原 PDF 页面”提示；UI 对应位置只有图注文字。

### 3.6 目录与作者

- API outline：37 个 section；UI 目录：36 项。
- UI 目录前 10 项：`arXiv:1706.03762v7…`、`Ashish Vaswani ∗`、`Noam Shazeer…`、`Llion Jones…`、`Aidan N. Gomez…`、`scholarly works.`、`Niki Parmar…`、`Jakob Uszkoreit…`、`Łukasz Kaiser…`、`Illia Polosukhin…`；第 11 项才是 `Abstract`。
- 另有一个伪章节 “5 We used values of 2.8, 3.7, 6.0 and 9.5 TFLOPS…”，来自正文脚注行。
- PaperDetail 的 `authors` 为 `[]`，与页面作者行不一致。

## 4. 缺陷清单

### BUG-01【P1】第 1 页阅读顺序与 Figure 2 图注顺序错误

- 复现：上传/打开 `注意力机制.pdf`，查看阅读页开头的块顺序与 Figure 2 区域。
- 期望：阅读流从标题开始，随后作者、Abstract、正文；Figure 2 先图后注（PRD 6.1、6.2、6.3、19.4）。
- 实际：首个 block 为页脚“Equal contribution”致谢；标题排第 2；arXiv 戳、作者、页脚、版权声明交错；Abstract 排到第 16 个块。Figure 2 图注 order 38 出现在图片块 order 47/52 之前。UI DOM 同样按此错误顺序渲染 147 个块。
- 代码位置：`backend/app/parsers/pdf_parser.py:538-546`（`key_for` 对通栏块统一返回 `(0, 0, y0, x0)`，使本页所有通栏块排在任何栏内块之前，未按垂直带与栏内容交错排序）；`backend/app/parsers/pdf_parser.py:521-568`（页内排序与合并流程）。
- 修复建议：按页面垂直带（band）切分，通栏块只在其所属带内排最前；栏内块按栏序与 y 排序；为首页与双栏页增加固定的顺序回归测试。修复后重跑本报告 T-04 与 UI 顺序检查。

### BUG-02【P1】Figure 3–5 矢量图静默缺失，无回退

- 复现：打开论文第 13–15 页；或调用 `GET /papers/{id}/figures`。
- 期望：图片无法提取时，标记提取失败、保留原 PDF 页面入口、在阅读页显示提示，不得静默删除（PRD 6.3、18、19.2）。
- 实际：读取到 Figure 3、4、5 的 caption 块，但没有任何 figure 块/资源/fallback；UI 只显示图注文字，无图片、无“查看原 PDF 页面”提示。API 仅返回 3 个 figure，其中 Figure 2 右图无图号。
- 代码位置：`backend/app/parsers/pdf_parser.py:261-327`（`_vector_regions` 只把矢量图区域用于排除文字，不生成图片或回退）；`backend/app/parsers/pdf_parser.py:665-690`（只有 `kind == "image"` 的嵌入图像会生成 figure；无矢量图分支）；README 已知限制第 1 条。
- 修复建议：为矢量图聚类区域生成 figure 或 fallback 记录（页面裁剪图/原 PDF 页码入口），在阅读页渲染“图片提取失败，查看原 PDF 第 X 页”；对无法提供图像的情况也必须在块级状态中标记，不得只有 caption。

### BUG-03【P1】公式截断、碎片化与正文误判为公式

- 复现：查看第 4、5、7 页公式及其前后块；或检索 `translation_status=formula` 的块。
- 期望：展示公式作为独立块完整保留、不翻译；正文段落正常翻译（PRD 6.4、8.3、8.5、19.4）。
- 实际：
  1. `Attention(...)` 公式块缺少 `√ d k` 与 `) V (1)`；缺失部分成为普通段落块（order 53、54）。
  2. `MultiHead(...)` 公式块缺少 head 定义；碎片成为 order 70–72 段落。
  3. `lrate = d^-0.5` 的续行成为 order 105 普通段落。
  4. 完整正文段落 “We used the Adam optimizer ...” 被标为 formula 并跳过翻译；该段正文在阅读页显示为“公式（不翻译）”。
- 代码位置：`backend/app/parsers/pdf_parser.py:98-107`（`_looks_like_formula` 仅按字符密度/等号判断，长句含数学符号会被误判）；`backend/app/parsers/pdf_parser.py:760-762`（分类为 formula）；`backend/app/parsers/pdf_parser.py:916-924`（公式块不参与片段合并，导致被拆分的公式无法重组）。
- 修复建议：公式按相邻块/字体/行高/包围盒聚类重组为完整表达式；限制公式启发式只作用于短行且不允许整句；公式与正文边界需要可回归的测试集；修复后重跑 T-05、T-09 与 126 个成功块清单。

### BUG-04【P1】目录/章节被作者行、arXiv 戳与脚注污染

- 复现：调用 `GET /papers/{id}/outline`，或打开阅读页左侧目录。
- 期望：目录只包含论文结构标题（Abstract、1 Introduction、…、7 Conclusion、References 等）（PRD 5.3、6.2、19.1）。
- 实际：37 个 section 中前 10 个为 arXiv 戳、8 个作者行和 “scholarly works.”；另有脚注行 “5 We used values…” 被识别为章节；UI 目录 36 项前 10 项均非章节。
- 代码位置：`backend/app/parsers/pdf_parser.py:110-130`（`_headingish` 将任何短粗体文本视为 heading）；`backend/app/parsers/pdf_parser.py:33-35` 与 `115-119`（`SECTION_NUM_RE` 把以数字开头的脚注当章节编号）；`backend/app/parsers/pdf_parser.py:605`（`authors` 初始化后从未填充）。
- 修复建议：增加作者区识别与排除；对首页 arXiv 戳/版权行/邮箱/机构行建立噪声过滤；章节标题需结合字号、与正文的比例、编号连续性和停用词判断；脚注行不应参与章节编号匹配。修复后重跑 T-10/T-11。

### BUG-05【P2】PaperDetail 作者元数据为空

- 复现：`GET /papers/34a8e008…`。
- 期望：`authors` 返回论文作者列表（PRD 6.2、14.2）。
- 实际：`authors=[]`，而正文第 1 页存在 8 位作者及邮箱。
- 代码位置：`backend/app/parsers/pdf_parser.py:605`（`authors: list[...] = []` 后无赋值）；`backend/app/parsers/pdf_parser.py:893-898`（返回空列表）。
- 修复建议：解析首页作者区，至少提取姓名与机构；作者行从正文/目录中移除，避免翻译与章节污染。

### BUG-06【P2】机构名保护覆盖不足

- 复现：查看第 1 页作者区译文。
- 期望：人名、机构名默认不翻译（PRD 7.2）。
- 实际：`University of Toronto` 被译为“多伦多大学”；`Google Research` 未在术语库中，靠模型自行保留；内置术语只覆盖 `Google Brain`（`backend/app/bootstrap.py:51`）。
- 代码位置：`backend/app/bootstrap.py:51`（内置术语表）；`backend/app/translators/prompts.py:78`（提示词要求保护机构，但未覆盖该词）。
- 修复建议：扩充机构/大学/会议名术语表，或从作者区提取机构自动加入保护；为 `University of Toronto` 等加入回归用例。

### BUG-07【P2】表格提取质量与表注/正文误判

- 复现：查看 Table 1–4 的 table block 与周围 caption；或查看 Table 2 后的正文段落。
- 期望：表格行列、表头、合并单元格、表格编号与表注正确；正文段落不得被当 caption（PRD 6.5）。
- 实际：
  1. 表格 markdown 中含 `<br>` 与 `Col3` 等提取占位，表头结构不干净。
  2. Table 1 的 caption（order 79）与 table 块（order 90）不相邻。
  3. 正文段落 “Table 2 summarizes our results…” 被标记为 caption（order 117），因为 `CAPTION_RE` 只要文本以 Table 数字开头就命中。
- 代码位置：`backend/app/parsers/pdf_parser.py:31-32`（CAPTION_RE）、`736-745`（caption 优先分类）、`405-419`（`page.find_tables()` 结果直接转 markdown）。
- 修复建议：table caption 与 table 块建立关联而不是仅按正则分类；正文段落中出现 “Table 2 summarizes” 不应被当作 caption；清理 `<br>`/`Col3` 等占位；若 MVP 不翻译表格，UI 需明确“表格保留原文”的状态。

### BUG-08【P2/未判定】词汇任务失败与词条缺音标

- 复现：查看论文词汇任务与 `GET /papers/{id}/vocabulary`。
- 期望：每篇 10–30 个词，词条包含音标、词性、释义、语境、例句等；任务完成状态不为 partial（PRD 9.3、9.4、19.6）。
- 实际：
  1. `34a8e008` 词汇任务 `7260b92d…`：failed，progress 90，36 个单元中 10 个失败，`cancel_requested=true`，错误 `E_JSON`；该任务在论文被软删除/恢复期间发生，原因不能完全归因于产品。
  2. 干净副本 `71fea6a2` 任务 `2e2c8dcd…`：80% 时 32/36 完成、10 个失败；随后后端重启并上线 CR-006（`VOCABULARY_DISABLED`）将任务取消，完整验收无法完成。
  3. 现有 30 个词条中 9 个多词词条缺音标（encoder-decoder、auto-regressive、residual connection、byte-pair encoding、training step、learning rate、positional encoding、label smoothing、sequence transduction）。
- 判定：**不作为已确认产品缺陷**；需要独立环境、CR-006 定版后复测。缺音标对多词短语可能属于“尽可能提供”的边界，建议产品确认。
- 建议：复测自动词汇提取任务的成功率与词条完整率；对多词短语音标缺失给出产品口径（可为空或需要生成）。

## 5. 未执行 / 未判定清单

以下项目**未实际执行**，不得视为通过：

1. 术语保护 98% 正式验收：TD-012 指定术语清单与抽样尚未建立，未按第 3 节算法执行；本报告只对已识别术语做了 41 次出现检查。
2. UI 交互：原文/译文/双语模式切换的实际点击、术语点击解释卡片、任意词收藏、阅读进度保存/恢复、全文搜索均未执行。
3. DOCX、扫描版 PDF、arXiv URL、DOI URL、无法访问 URL、SSRF、安全边界等用例未执行。
4. 词汇提取完整验收未完成（见 BUG-08）。
5. 正式性能与 DeepSeek Token 成本统计：仅有任务耗时观察，未做基准测试。
6. 回归测试：尚无代码修复，未执行回归。

## 6. 测试有效性说明

本轮测试在共享环境中执行，期间出现记录软删除/恢复与 21:07 后端重启（CR-006）。因此：

- T-01～T-13 的解析/翻译/图片/双语结论基于重启前完成的实测数据，可信；`34a8e008` 与 `71fea6a2` 的解析结果一致，交叉印证。
- 词汇结论受环境变更影响，列为未判定。
- 架构师已批准独立测试库方案（paperlingo_test + 8010 + 独立 Redis/存储），建议在该环境复跑本报告全部未执行项与缺陷回归。

## 7. 建议修复顺序

1. P1-01 阅读顺序（BUG-01）——影响所有双栏论文首页与图文顺序，优先级最高。
2. P1-02 矢量图回退（BUG-02）——影响 PRD 最高优先级“图片保留”。
3. P1-03 公式重组与误判（BUG-03）——影响公式保护与正文翻译完整性。
4. P1-04 目录/作者结构（BUG-04）——影响章节导航与作者元数据，连带 BUG-05/BUG-06。
5. P2 表格与词汇问题（BUG-07/BUG-08）——在独立环境复测后再定级。

## 8. 证据索引

- 论文记录：`34a8e008-ca4a-44b3-9022-4788f88b9af5`（原始文件）、`71fea6a2-9c4a-403b-ba2d-9af787508274`（等价副本）。
- 解析块数/类型：147（paragraph 82、heading 37、figure 3、caption 10、formula 7、list 3、table 4、reference 1）。
- 翻译：126 succeeded / 21 skipped / 0 failed；TranslationEntry 147 条，孤儿 0、缺失 0。
- 图片哈希：见 3.1。
- UI DOM：147 个 reader-block、3 个 `<img>`、4 个 `<table>`；目录 36 项，前 10 项非章节。
- 任务耗时：parse 43 s（原始）/74 s（副本）；translate 40 s（原始）/61 s（副本，缓存命中）。

## 9. P1 回归结果（独立环境 8010）

### 9.1 回归环境与方法

| 项 | 内容 |
| --- | --- |
| 回归时间 | 2026-12-08 21:30–21:35（+0800） |
| API 基址 | `http://127.0.0.1:8010` |
| 数据库 | `paperlingo_test`（独立库） |
| 测试论文 | `71bbdf18-4d33-42df-b5c5-c4787d76db98`，15 页 |
| 原始文件哈希 | API 下载 SHA-256 `bdfaa68d8984f0dc02beaca527b76f207d99b666d31d1da728ee0728182df697`，与源文件一致 |
| API 回归 | 只读调用详情、内容、目录、图片、翻译接口 |
| UI 回归 | 共享前端 5173 + Chrome CDP 路由拦截：将 `/api`、`/files` 请求实时转发到 8010；未修改 Vite 配置，未写入 8000 共享库 |
| 交互回归 | 阅读模式切换、术语点击、阅读进度 API 保存/读取 |

### 9.2 四项 P1 回归结果

| 缺陷 | 结果 | 实测证据 |
| --- | --- | --- |
| BUG-01 阅读顺序与 Figure 2 图文顺序 | **通过** | API 首块为 `heading: Attention Is All You Need`，第 2 块为 `Abstract`；Figure 1：figure order 15 → caption order 16；Figure 2：image order 24、26 → caption order 27；UI 首屏同样为标题→Abstract，目录首项为 Abstract |
| BUG-02 Figure 3–5 缺失与回退 | **通过** | 共 6 个 figure：Figure 1、Figure 2 左、Figure 2 右、Figure 3/4/5；Figure 3/4/5 状态为 `fallback_page_crop`，fallback 页码 13/14/15，caption 紧随其后；UI 6 个图片全部加载成功，Figure 3/4/5 实际尺寸 803×455、796×1079、790×1001，无“图片加载失败”占位 |
| BUG-03 公式截断与正文误判 | **通过** | 5 个 formula 块完整：Attention、MultiHead（含 head 定义）、FFN、PE sin/cos、学习率公式；源公式碎片段落（`√ d k`、`) V (1)`、`i , KW K` 等）数量为 0；Adam 整段 order 81 为 paragraph 且 `succeeded`，译文为中文；UI 公式 5 条完整显示，Adam 段显示中文译文 |
| BUG-04 目录/章节污染与 authors | **通过（authors 残余见 9.4）** | outline 共 25 个 section，首项 Abstract，随后 1 Introduction…7 Conclusion、References、Attention Visualizations；无 arXiv 戳、作者行、“scholarly works.”、脚注伪章节；UI 目录首项 Abstract；`authors` 非空 7 人 |

### 9.3 翻译与双语侧回归

- 总块数 127（heading 26、paragraph 72、figure 6、caption 10、formula 5、list 3、table 4、reference 1）。
- 翻译：110 succeeded、0 failed、17 skipped；TranslationEntry 127 条，唯一 block_id 127，孤儿 0、缺失 0、重复 0；成功块译文为空 0；占位符残留 0。
- 术语：受保护术语出现 35 次，35/35 原样保留；译文中无 `University of Toronto`/`多伦多大学` 等作者区文本（作者行已移出正文）。
- 原文完整性：原始文件哈希与源文件一致；图片哈希回归在 UI/API 均可用。
- UI：127 个 reader-block、6 个 img、4 个 table，状态 chip 为“已就绪”；模式切换实测：原文模式 111 个原文/0 个译文，译文模式 1 个原文/110 个译文，双语模式 111/110；术语点击弹层显示 “Attention / 算法 / 注意力机制 / 受保护术语，保留英文原形”；阅读进度 PUT/GET 37.5% 一致。

### 9.4 残余问题与未执行项

| 项 | 状态 | 说明 |
| --- | --- | --- |
| authors 完整性 | 已修复（见 §10） | 8010 新解析论文 `91e9326c-e6e4-43f7-a1c2-6f853b40460d` 提取 8/8（含 Łukasz Kaiser）；旧论文 71bbdf18 仅 authors 更新，表格块仍为旧数据 |
| 98% 术语正式抽样 | 未执行 | TD-012 指定术语清单尚未建立；本轮仅验证 8010 论文已识别术语 35/35 |
| 词汇提取 | 未执行/未判定 | 8010 论文 `vocabulary_status=not_started`；CR-006 已停用自动词汇提取，需产品确认后再验 |
| 单词收藏、全文搜索、UI 阅读进度恢复 | 未执行 | 本轮只验证模式切换、术语弹层、进度 API；其余交互未执行 |
| DOCX、扫描版 PDF、URL、安全用例 | 未执行 | 不属于本 PDF 的回归范围 |
| 正式性能/成本 | 未执行 | 仅记录任务耗时，未做基准测试 |

**回归结论：** BUG-01~04 在独立环境 8010 上全部通过 API + UI 回归；P2 快测见第 10 节（BUG-05/07 通过）。完整验收仍未成立：BUG-08 按 CR-006 重定性，第 5 节未执行项未补测。

## 10. P2 快速复测（BUG-05 / BUG-07）

| 项 | 内容 |
| --- | --- |
| 复测时间 | 2026-12-08 21:46（+0800） |
| 环境 | 8010 / `paperlingo_test`，后端已重启最终代码 |
| 论文 | `91e9326c-e6e4-43f7-a1c2-6f853b40460d`（新解析，15 页，标题 Attention Is All You Need） |
| 方式 | 只读 API 核验；未扩展其他测试 |

### 10.1 BUG-05（authors）复测

- `authors` 返回 8 人：Ashish Vaswani、Noam Shazeer、Llion Jones、Aidan N. Gomez、Niki Parmar、Jakob Uszkoreit、Łukasz Kaiser、Illia Polosukhin。
- 与原文 8 位作者一致，包含此前缺失的 Łukasz Kaiser。
- **结果：通过，建议关闭 BUG-05（P2）。**

### 10.2 BUG-07（表格）复测

在 `91e9326c` 新解析结果中：

1. Table 1：caption order 58，table order 59，二者相邻；表注文本完整。
2. Table 2 的 “Table 2 summarizes our results…” 块为 `paragraph` 且 `translation_status=succeeded`，不再被标为 caption。
3. Table 1–4 的 `original_text` 中不再出现 `<br>`；Table 2 不再出现 `Col3` 这类列占位。
4. `table_data` 新增 `reliable` 字段：
   - Table 1、Table 4：`reliable=true`；
   - Table 2、Table 3：`reliable=false`，`note="表格结构自动提取可能不完整，请参考原始 PDF 页面"`。
5. 前端 `TableBlock.vue` 已包含不可靠表格提示渲染。
- **结果：在新解析论文上通过，建议关闭 BUG-07（P2）。**

### 10.3 记录状态说明

`71bbdf18`（此前回归用论文）的 `authors` 已更新为 8 人，但其表格块仍是旧数据：`original_text` 含 `<br>`/`Col3`，Table 2 summaries 仍为 `caption`。这不构成新的产品缺陷；架构师已确认 `91e9326c-e6e4-43f7-a1c2-6f853b40460d` 为最终基准，不重解析 `71bbdf18`，后者仅保留为 P1 历史回归记录。

### 10.4 第二批收尾核验（Table 相邻与 CR-006）

- Table 1–4 均为「caption → table」相邻：58/59、86/87、98/99、107/108。
- “Table 2 summarizes our results…” 块为 `paragraph` 且 `translation_status=succeeded`。
- `91e9326c`：`display_status=ready`、`parse_status=succeeded`、`translation_status=succeeded`、`vocabulary_status=not_started`、`progress.vocabulary=0`；`latest_jobs.vocabulary=null`；`GET /papers/{id}/vocabulary` 返回 200 且 `items=[]`。
- 符合 CR-006「翻译完成即 ready、不创建自动 vocabulary 任务」。
- **结果：第二批（authors、Table 1–4、caption 误判、BUG-08/CR-006）通过。** 第一批 98% 术语抽样与 UI 收藏/搜索/进度按负责人要求暂停，未执行。

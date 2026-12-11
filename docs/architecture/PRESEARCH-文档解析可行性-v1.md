# 文档解析可行性预研报告 v1

> 项目：PaperLingo AI（Project1）
> 阶段：第一阶段 · 项目初始化与架构设计
> 作者：AI 后端开发工程师
> 日期：2026-12-08
> 状态：桌面调研（未安装任何软件、未执行任何安装/运行命令）
> 依据：`docs/PRD/PRD_论文双语阅读与英语学习平台.md`（PRD 1.0，25 章）

---

## 0. 结论摘要

| 角色 | 选型 | 一句话理由 |
| --- | --- | --- |
| 首选解析引擎 | **Docling**（2.157.0） | 唯一同时满足：许可证友好（代码 MIT、模型宽松）、结构化输出带页码与坐标、图片/表格/公式/DOCX/OCR 全覆盖、CPU 可起步、官方支持离线。 |
| 学术结构补充 | **GROBID**（0.9.1） | Apache-2.0；标题/作者/机构/摘要/参考文献的 TEI 结构化提取能力是五者中最强的，可补 Docling 元数据短板；但无图片/公式/坐标/DOCX/OCR，不能做主解析器。 |
| 备选解析引擎 | **MinerU**（4.4.0） | 复杂版面、扫描件、公式与表格识别能力强，JSON 输出带 bbox；但代码为 Apache-2.0 附加条款、核心 VLM 权重为 AGPL-3.0，硬件与镜像成本高，仅建议作为 Docling 失败样本的隔离 fallback。 |
| 不采用（仅作技术参考） | **PDFMathTranslate**（1.x / 2.x-next） | AGPL-3.0 网络服务传染风险；产品形态是“生成双语 PDF”，不输出结构化文档、无 DOCX、无图片资源与块级坐标，与本项目“HTML 结构化阅读器 + PaperDocument”架构不匹配。 |
| 不采用（仅作技术参考） | **BabelDOC**（0.8.1） | 同上（AGPL-3.0 + 双语 PDF 引擎）；官方自述作者区/参考文献解析错误、线条不支持、超大页面跳过、表格实验性、API 为内部接口，不适合作为业务解析层。 |

**关键判断**：本项目的硬需求是“把论文变成带 `page_number`、`order_index`、`bounding_box`、图片资源引用的结构化 `PaperDocument`”（PRD 第 6 章、第十四章）。因此解析器必须输出**结构化数据**而不是**排版好的 PDF**。这一条直接排除 PDFMathTranslate 与 BabelDOC 作为解析引擎，无论其许可证如何。

---

## 1. 调研范围与判定口径

### 1.1 对比对象

| 项目 | 仓库 | 调研版本（2026-12-08 查询） |
| --- | --- | --- |
| Docling | https://github.com/docling-project/docling | 2.157.0（PyPI） |
| GROBID | https://github.com/grobidOrg/grobid | 0.9.1（2026-08-04 发布） |
| MinerU | https://github.com/opendatalab/MinerU | 4.4.0（PyPI） |
| PDFMathTranslate | https://github.com/PDFMathTranslate/PDFMathTranslate | 1.x（主仓库）；2.x 主线已迁至 PDFMathTranslate-next（pdf2zh_next 2.10.2） |
| BabelDOC | https://github.com/funstory-ai/BabelDOC | 0.8.1（PyPI） |

### 1.2 判定维度（对应 PRD）

1. **许可证**：代码许可证与模型权重许可证分开核查；单独标注 AGPL-3.0 及类似强传染条款的风险。
2. **部署依赖**：Python/Java 版本、系统依赖、GPU、镜像体积、离线运行。
3. **能力**：多栏阅读顺序、图片提取与位置、公式转 LaTeX、表格、DOCX、OCR。
4. **已知失败模式**：作者区、参考文献、矢量图、超大页面、扫描件。
5. **结论**：首选 + 备选 + 不采用理由。

> 说明：本报告只做桌面调研。所有版本号、许可证、镜像体积来自公开官方渠道（GitHub API、PyPI、HuggingFace、官方文档、Docker Hub API），未经本地安装实测；标注“待验证”的条目需在验证阶段确认。

---

## 2. 总对比表

| 维度 | Docling | GROBID | MinerU | PDFMathTranslate | BabelDOC |
| --- | --- | --- | --- | --- | --- |
| 代码许可证 | MIT | Apache-2.0 | MinerU Open Source License（Apache-2.0 + 附加条款） | AGPL-3.0 | AGPL-3.0 |
| 主要模型权重许可 | CDLA-Permissive-2.0 / Apache-2.0（部分 MIT） | 随发行包（Apache-2.0） | VLM 权重 AGPL-3.0；传统小模型 Apache-2.0 | DocLayout-YOLO ONNX 模型 Apache-2.0 | DocLayout-YOLO ONNX 模型 Apache-2.0 |
| AGPL-3.0 风险 | 无 | 无 | **有（VLM 权重）** | **高（整库）** | **高（整库）** |
| 语言/运行时 | Python ≥3.10 | Java 21 | Python 3.11–3.14 | Python 3.11–3.12（1.x）/ 3.10–3.13（2.x） | Python 3.11–3.14 |
| GPU | 可选（CPU 可跑） | CRF 档可纯 CPU；full 档建议 GPU 4GB+ | standard 档建议 8GB+ 显存 | 不需要 | 不需要（ONNX CPU） |
| 官方镜像体积 | docling-serve：4.4GB（CPU）/ 8.7GB（amd64 base） | full ≈9.25GB；crf ≈0.42GB | 官方 Dockerfile 基于 vllm（GPU 必需）；社区打包含模型约 12GB | pdf2zh ≈1.45GB | 无官方 Docker |
| 离线运行 | 官方明确支持（air-gapped） | 镜像自带模型，官方未明确承诺 | 支持（models download + local 模式） | 仅 OCR 缓存；模型需预下载 | 支持离线资产包（generate/restore） |
| 多栏阅读顺序 | ✓ | ~（逻辑顺序，无坐标） | ✓（模型预测） | ~（2.x 有改进） | ~（跨栏段落未完成） |
| 图片提取与位置 | ✓（PNG + provenance 坐标） | ✗ | ✓（images + bbox） | ~（仅在输出 PDF 中保留） | ~（区域保护，不抽取） |
| 公式转 LaTeX | ✓（CodeFormulaV2，需开启） | ✗ | ✓ | ~（保留公式，不转 LaTeX） | ~（模式识别，不承诺） |
| 表格结构 | ✓（TableFormer V1/V2） | ✗（仅文本） | ✓（HTML；复杂表有错） | ~（保持原样） | ~（实验性，默认关） |
| DOCX | ✓ | ✗ | ✓（flash 档） | ✗ | ✗ |
| OCR | ✓（auto，默认 RapidOCR 系） | ✗（需外部预 OCR） | ✓（109 语言） | ~（实验性，白底扫描） | ~（auto/on/off，白底 workaround） |
| 结构化输出 | DoclingDocument（JSON/MD/HTML） | TEI XML | Markdown + JSON（content_list） | 双语 PDF | 双语 PDF |
| 与本项目架构匹配度 | **高** | **中**（补充模块） | **中高**（fallback） | **低** | **低** |

图例：✓ 支持；~ 部分支持/有限；✗ 不支持。

---

## 3. 许可证对比（代码与模型权重分开核查）

### 3.1 Docling

- **代码**：MIT（GitHub API `license.spdx_id = MIT`）。
- **模型权重**：
  - 版面模型（RT-DETR）与 TableFormer：HuggingFace `ds4sd/docling-models` 同时标注 `cdla-permissive-2.0` 与 `apache-2.0`，各子模型分别适用，需逐个登记。
  - 公式/代码模型 CodeFormulaV2：`cdla-permissive-2.0`（0.3B 参数，输出 LaTeX；v1 CodeFormula 为 MIT）。
  - OCR：RapidOCR（PP-OCR 系，Apache-2.0）、EasyOCR（Apache-2.0）、Tesseract（Apache-2.0）均可选。
  - 可选 VLM：Granite Docling（Apache-2.0）、SmolDocling（MIT）。
  - 图片分类模型 DocumentFigureClassifier 的许可需在合规清单中单独确认（待验证）。
- **AGPL 风险**：无。全部为 MIT / Apache-2.0 / CDLA-Permissive 级别，适合闭源商业产品集成。
- **合规动作**：建立模型清单，逐项记录模型名、版本、许可证、下载哈希。

### 3.2 GROBID

- **代码**：Apache-2.0。
- **模型权重**：CRF 模型与深度学习模型随发行包/镜像提供，仓库按 Apache-2.0 发布，未发现单独的模型限制条款；训练数据来源多样（PubMed 等），需在许可证清单中登记说明。
- **AGPL 风险**：无。
- **注意**：GROBID 依赖 PDF 文本层；它的价值是元数据与参考文献结构化，不是图像/公式解析。

### 3.3 MinerU

- **代码**：**MinerU Open Source License**（GitHub 识别为 `NOASSERTION`）。原文要点：
  - “基于 Apache License 2.0，并受以下附加条款约束”；
  - 商业使用无需额外许可，直到“月活跃用户数（MAU）超过 1 亿”或“月总收入超过 2000 万美元”（按合并口径），超过门槛需向 MinerU Team 获取商业许可；
  - 以线上服务形式使用时，必须“清晰明确地标明其使用了 MinerU”；
  - 违反条款时许可自动终止，许可方无需另行通知。
- **模型权重**（分开看）：
  - **VLM 核心模型**：`opendatalab/MinerU2.5-2509-1.2B`，HuggingFace `license = agpl-3.0`。这是 standard/advanced 档位的核心解析模型，**存在 AGPL 权重风险**。
  - **传统小模型**：`MinerU-4_models_torch` / `MinerU-4_models_onnx`，HuggingFace `license = apache-2.0`；包含 PP-DocLayoutV2（版面）、PP-OCRv6（OCR）、PP-FormulaNet plus-M（公式）、表结构模型等；页面注明原模型保留各自许可。
- **AGPL 风险**：**有**。如果采用 VLM 档位（standard/advanced），核心权重为 AGPL-3.0；模型权重是否构成“衍生作品”在法务上有争议，但 HF 页面明确标注 agpl-3.0，按保守原则处理。
- **建议**：如进入验证，优先确认“仅 basic 档（ONNX/Torch 小模型，Apache-2.0）+ 不启用 VLM 权重”能否满足需求；若必须用 VLM，则先过法务，并保持独立容器、独立进程、不修改其代码。

### 3.4 PDFMathTranslate

- **代码**：AGPL-3.0（LICENSE 原文 “GNU AFFERO GENERAL PUBLIC LICENSE / Version 3”）。
- **模型/依赖**：
  - DocLayout-YOLO ONNX 模型（`wybxc/DocLayout-YOLO-DocStructBench-onnx`）标注 Apache-2.0；但上游 DocLayout-YOLO 项目本身为 AGPL-3.0，来源与训练数据需登记。
  - PyMuPDF、pdfminer.six、Gradio、BabelDOC 等依赖各有许可，需逐项登记。
- **AGPL 风险**：**高**。AGPL 第 13 条要求：通过网络向用户提供程序服务时，须向用户提供对应源码。把 PDFMathTranslate 作为后端服务组件（用户经 Web 访问）会触发该义务，整个衍生作品（包括集成代码）可能被要求以 AGPL 开源。对闭源产品不可接受。
- **结论**：不集成代码、不进程内调用；只阅读其思路（公式保护、排版重建、翻译缓存），不复制实现。

### 3.5 BabelDOC

- **代码**：AGPL-3.0（LICENSE 原文 “GNU AFFERO GENERAL PUBLIC LICENSE / Version 3”）。
- **模型/依赖**：DocLayout-YOLO ONNX 模型（Apache-2.0 标注版）；字体（Go Noto Universal，SIL OFL）；Rust 扩展依赖等。
- **AGPL 风险**：**高**，理由同 PDFMathTranslate。
- **结论**：不集成、不服务化；仅作技术参考。

### 3.6 AGPL 风险汇总

| 项目 | 代码许可 | 模型权重许可 | 可作为服务端组件集成？ |
| --- | --- | --- | --- |
| Docling | MIT | 宽松（CDLA/Apache/MIT） | 可以 |
| GROBID | Apache-2.0 | 随发行包（Apache-2.0） | 可以 |
| MinerU | Apache-2.0 + 附加条款 | 小模型 Apache-2.0；VLM AGPL-3.0 | 小模型档可评估；VLM 档需法务确认 |
| PDFMathTranslate | AGPL-3.0 | 依赖模型 Apache-2.0 | **不可以**（网络服务传染） |
| BabelDOC | AGPL-3.0 | 依赖模型 Apache-2.0 | **不可以**（网络服务传染） |

---

## 4. 部署依赖对比

### 4.1 Docling

| 项 | 情况 |
| --- | --- |
| Python | >=3.10,<4.0（PyPI 2.157.0）；3.9 支持已在 2.70.0 移除 |
| 安装方式 | `pip install docling`；extras：`easyocr`、`rapidocr`、`tesserocr`、`vlm`、`onnxruntime` 等 |
| 系统依赖 | 纯 Python/ONNX/PyTorch 栈；使用 Tesseract 时才需系统二进制与语言包 |
| GPU | 可选。CPU 可完整运行；CUDA GPU 可加速版面/表格推理 |
| 官方镜像 | docling-serve：CPU 版 4.4GB；base amd64 8.7GB、arm64 4.4GB；CUDA 镜像按版本标签发布（体积官方标 TBD） |
| 离线 | 官方 README 明确支持 “air-gapped environments”；模型需预先下载到本地缓存/制品目录 |
| OCR 默认 | `auto`：纯 pip 安装通常落到 RapidOCR（PyTorch 后端），装 `onnxruntime` 后走 ONNX；Tesseract 不会被自动选中；EasyOCR 需显式安装 |
| 公式 | 默认关闭；`do_formula_enrichment=True` 时用 CodeFormula 模型输出 LaTeX（模型约 1.3GB，0.3B 参数） |
| 已知资源问题 | 请求图片输出时内存随页数增长（issue #4163，1356 页峰值约 5.5GB RSS）；密集矢量大页面处理极慢（issue #4490，A1 图纸从 1.5s 退化到 82.9s）；超大页面有渲染像素上限（默认 15000px/边，约 5000pt） |

### 4.2 GROBID

| 项 | 情况 |
| --- | --- |
| 运行时 | Java 21（构建使用 OpenJDK 21） |
| 安装方式 | Docker（推荐）或源码构建；Web 服务模式默认端口 8070 |
| 系统依赖 | JDK；无 Python 依赖 |
| 内存 | `processFulltextDocument` 建议 4GB；仅页眉 2GB；引文 3GB；密集并行 6–8GB |
| GPU | full 镜像含深度学习模型，建议 GPU（至少 4GB 显存，仅 Linux 容器支持 GPU）；无 GPU 时回退 CPU，更慢更耗内存；crf 镜像纯 CPU |
| 官方镜像 | `grobid/grobid:0.9.1-full` ≈9.25GB；`0.9.1-crf` ≈0.42GB（Docker Hub 当前数据） |
| 离线 | 镜像自带全部模型资源；官方文档未明确承诺断网部署，需验证 |
| 关键限制 | 无内置 OCR；扫描件必须先经 OCRmyPDF/Tesseract/Abbyy 等生成文本层再送入 |

### 4.3 MinerU

| 项 | 情况 |
| --- | --- |
| Python | >=3.11,<3.15（PyPI 4.4.0） |
| 安装方式 | `pip install mineru`；extras：`torch`（ONNX+PyTorch+llama.cpp）、`full`（再加 vLLM/LMDeploy/mlx）、`all` |
| 档位 | flash（原生文本直读 + 扫描 OCR，最快）/ basic（ONNX 或 Torch 小模型，CPU 可跑）/ standard（小模型 + VLM）/ advanced（standard 模型更多推理） |
| 系统依赖 | ONNX Runtime、llama.cpp；GPU 档需 CUDA/驱动；官方 Dockerfile 基于 `vllm/vllm-openai` |
| GPU | standard/advanced 依赖 VLM：建议 8GB+ 显存（Turing 及以上；Docker 官方要求 CUDA 12.9.1+），8GB 只是规划起点而非保证；高吞吐建议 16GB 系统内存；CPU 只能到 basic 档（按核心数自动降档） |
| 官方镜像 | 官方未发布带体积的镜像清单；官方 Dockerfile 基于 vllm（GPU 必需）；社区打包含模型约 12GB；官方部署说明建议预留 20GB+ 磁盘 |
| 离线 | 支持：`mineru-kit models download --tier ...` → `models verify` → `model.source=local`；模型默认在 `~/.mineru/models` |
| 资源风险 | 可能报 `parse_oom`（内存/显存耗尽）、`parse_timeout`、`parse_failed`；4.4.0 起对超长页面启用自适应分页（`MINERU_LONG_PAGE_MAX_HEIGHT_PX` 默认 3400） |

### 4.4 PDFMathTranslate

| 项 | 情况 |
| --- | --- |
| Python | 1.x：3.11–3.12；2.x（PDFMathTranslate-next）：>=3.10,<3.14 |
| 安装方式 | `pip install pdf2zh`（1.x）/ uv / Windows EXE（2.x）/ Docker |
| 系统依赖 | Windows 若用 ZIP 版需 vc_redist.x64；OCR 用 PyMuPDF 内置 Tesseract，无需外部 exe；首次下载语言数据后可离线复用 |
| GPU | 未要求（ONNX CPU 推理） |
| 镜像 | `byaidu/pdf2zh`，latest（1.9.11）约 1.45GB |
| 离线 | 整机离线未官方承诺；OCR 语言数据可缓存复用；模型下载可配 `HF_ENDPOINT` 镜像 |
| 定位 | 生成单语/双语 PDF；不是结构化文档解析 API |

### 4.5 BabelDOC

| 项 | 情况 |
| --- | --- |
| Python | >=3.11,<3.15（Intel macOS 3.11–3.13） |
| 安装方式 | `uv tool install --python 3.12 BabelDOC`；源码安装需 Rust 1.100.1 + maturin 1.15.0 编译 `babeldoc._rust_il` |
| 系统依赖 | Windows 构建需 MSVC 下 freetype/zlib；无 GPU 要求（ONNX CPU） |
| 镜像 | 官方 README 未提供 Docker 方案 |
| 离线 | 支持生成/恢复离线资产包（字体 + 模型，SHA3-256 校验）；翻译服务本身仍需外部模型接口 |
| 定位 | PDF 翻译引擎（双语/单语 PDF），API 为内部接口 |

---

## 5. 能力对比（按 PRD 硬需求）

### 5.1 多栏阅读顺序

| 项目 | 结论 | 说明 |
| --- | --- | --- |
| Docling | ✓ | 版面模型 + 阅读顺序模型，输出逻辑顺序；支持 provenance 定位 |
| GROBID | ~ | 输出的是逻辑结构（TEI），不是页面重排；双栏正文顺序一般正确，但无坐标，图表附近标题可能丢 |
| MinerU | ✓ | 版面模型预测阅读顺序；官方承认“极复杂版面下顺序可能出错” |
| PDFMathTranslate | ~ | 1.x 多栏重排有限；2.x（BabelDOC）跨栏/跨页段落仍列为未完成路线图 |
| BabelDOC | ~ | 同上；跨页/跨栏段落支持未完成 |

### 5.2 图片提取与位置

| 项目 | 结论 | 说明 |
| --- | --- | --- |
| Docling | ✓ | 可导出整页/插图/表格 PNG；每个元素在 DoclingDocument 中带 provenance（page_no + bbox），满足 `FigureAsset` 的页码与坐标需求；示例未直接演示坐标读取，接口存在需验证 |
| GROBID | ✗ | 不提取图片资源，不输出图形坐标 |
| MinerU | ✓ | 输出 images 目录 + content_list.json（img_path、page_idx、bbox），可直接映射 FigureAsset |
| PDFMathTranslate | ~ | 输出 PDF 中图片保留，但不抽取为独立资源，不提供块级坐标 |
| BabelDOC | ~ | 以“区域保护”方式避免图形被翻译覆盖，不输出图片资源 |

### 5.3 公式转 LaTeX

| 项目 | 结论 | 说明 |
| --- | --- | --- |
| Docling | ✓（需开启） | `do_formula_enrichment=True`，CodeFormula 模型输出 LaTeX；默认关闭；公式块可独立成块 |
| GROBID | ✗ | TEI 中公式仅为文本，无 LaTeX 转换 |
| MinerU | ✓ | PP-FormulaNet（小模型档）或 VLM 输出 LaTeX；部分公式 Markdown 渲染问题为已知项 |
| PDFMathTranslate | ~ | 公式作为“受保护区域”保留原样，不翻译、不转 LaTeX |
| BabelDOC | ~ | 通过公式字体/字符模式识别，保留公式外观；不承诺完整公式保留 |

> 对 PRD 而言，“公式保护”是硬需求，“转 LaTeX”是锦上添花。Docling/MinerU 可提供 LaTeX 表示，PDFMathTranslate/BabelDOC 只保证不改公式。

### 5.4 表格

| 项目 | 结论 | 说明 |
| --- | --- | --- |
| Docling | ✓ | TableFormer V1/V2 结构识别，可导出 HTML/结构化数据；V2 在超长多页表上有重复单元格缺陷（issue #3553），可切 V1 |
| GROBID | ✗ | 无表格结构；甚至已知会把大段文本误标为 table |
| MinerU | ✓ | 表结构模型输出 HTML；官方承认复杂表格存在行列识别错误 |
| PDFMathTranslate | ~ | 表格区域保持不动，不重建结构；复杂表建议普通模式 |
| BabelDOC | ~ | 表格文本翻译为实验性且默认关闭；“Add table support”仍在路线图未完成 |

### 5.5 DOCX

| 项目 | 结论 | 说明 |
| --- | --- | --- |
| Docling | ✓ | 官方支持 DOCX；可走同一 DoclingDocument 模型（图片、表格、段落） |
| GROBID | ✗ | 仅 PDF 学术论文 |
| MinerU | ✓ | 支持 .doc/.docx，但 Office 文件在 flash 档本地解析（质量档位最低，需实测图片/公式保留） |
| PDFMathTranslate | ✗ | 仅 PDF |
| BabelDOC | ✗ | 仅 PDF |

### 5.6 OCR

| 项目 | 结论 | 说明 |
| --- | --- | --- |
| Docling | ✓ | 多引擎：RapidOCR（默认 auto 兜底）、EasyOCR、Tesseract、OcuMac 等；`do_ocr=True` 默认开启；扫描件可处理，质量随引擎 |
| GROBID | ✗ | 无内置 OCR；扫描件必须先外部 OCR（OCRmyPDF + Tesseract 等）成文本层 PDF |
| MinerU | ✓ | 自动检测扫描/乱码 PDF 并启用 OCR；支持 109 种语言；扫描质量依赖清晰度 |
| PDFMathTranslate | ~ | 实验性 OCR，仅面向白底扫描；部分扫描页跳过；手写与行内公式可能识别错误 |
| BabelDOC | ~ | OCR auto/on/off 三态；auto 模式 80% 无文本页会抛 ScannedPDFError；workaround 仅适合白底黑字 |

### 5.7 输出形态与 PaperDocument 映射

| 项目 | 输出 | 映射到 PaperDocument 的可行性 |
| --- | --- | --- |
| Docling | DoclingDocument（JSON/Markdown/HTML），元素含类型、页码、bbox | **高**：可直接映射 block_type、page_number、bounding_box、asset_reference；标题层级需后处理 |
| GROBID | TEI XML（标题/作者/摘要/章节/参考文献） | **中**：元数据与参考文献直接可用；无坐标/图片，不能单独构成 PaperDocument |
| MinerU | Markdown + JSON（content_list 带 type/page_idx/bbox/img_path） | **高**：可映射 block 与图片；标题层级与元数据需后处理 |
| PDFMathTranslate | 双语 PDF | **低**：需反向解析 PDF 才能得到结构，等于重做解析 |
| BabelDOC | 双语 PDF | **低**：同上 |

---

## 6. 已知失败模式对比（按 PRD 关注点）

### 6.1 作者区

| 项目 | 已知问题 | 证据来源 |
| --- | --- | --- |
| Docling | 元数据提取（标题、作者、参考文献、语言）在 README 中仍标为 “Coming soon”，即当前版本不自动提取作者信息；作者区按普通文本/标题处理 | Docling README |
| GROBID | 作者与机构归属可能错误（多机构、复杂版式）；作者地址段是经典难点；但整体是五者中作者结构化能力最强 | GROBID 文档与社区实践 |
| MinerU | IEEE 论文作者与单位分组错误（issue #3921，2.5+ 复现）；页眉/页脚/脚注被移除，作者单位脚注可能丢失 | GitHub issue #3921 |
| PDFMathTranslate | 1.x 无专门记录；2.x 基于 BabelDOC，继承其“作者区解析错误” | BabelDOC README |
| BabelDOC | 官方明确：“Parsing errors in the author and reference sections”，翻译后可能合并为一段 | BabelDOC README |

### 6.2 参考文献

| 项目 | 已知问题 | 证据来源 |
| --- | --- | --- |
| Docling | 参考文献元数据提取尚未提供（Coming soon）；TableFormer V2 在多页参考文献表上会重复单元格（issue #3553，V1 可规避） | README、issue #3553 |
| GROBID | 参考文献解析是强项；但差 OCR/老论文会分段错误；部分文本会被误标为表格 | GROBID issue #507、教程 |
| MinerU | 官方无专门参考文献限制；社区报告参考文献密集内容存在 OCR 伪影（如下划线变空格）、缺交叉引用图 | 社区报告 |
| PDFMathTranslate | 继承 BabelDOC 的作者/参考文献区解析错误 | BabelDOC README |
| BabelDOC | 官方明确作者与参考文献区解析错误，可能整段合并 | BabelDOC README |

### 6.3 矢量图

| 项目 | 已知问题 | 证据来源 |
| --- | --- | --- |
| Docling | 密集矢量大页面（如 A1 图纸）处理极慢（82.9s，issue #4490）；图片输出时内存随页数增长（#4163）；超大页面有渲染像素上限（约 15000px/边） | GitHub issues |
| GROBID | 不处理图形，无该能力 | 能力缺失 |
| MinerU | 未在官方限制中单列矢量图；4.4.0 长页/长图自适应分页（按矢量切分，保留文本层与图形） | MinerU 4.4.0 发布说明 |
| PDFMathTranslate | 2.x/BabelDOC 明确 “Lines are not supported”（线条元素不支持） | BabelDOC README |
| BabelDOC | 同上 | BabelDOC README |

### 6.4 超大页面

| 项目 | 已知问题 | 证据来源 |
| --- | --- | --- |
| Docling | Rust 解析后端有 `DOCLING_RS_MAX_RENDER_PIXELS`（默认 15000px/边，约 5000pt），超限页面被拒绝渲染；超大图内存峰值高 | 官方/第三方文档、issue #4163 |
| GROBID | 长文档/异常版面质量下降；无页面尺寸处理 | GROBID 教程 |
| MinerU | 4.4.0 起自适应分页（默认开启，`MINERU_LONG_PAGE_MAX_HEIGHT_PX=3400`，超长页按标准比例切分并保留映射计划）；此前版本可能 OOM | 4.4.0 发布说明 |
| PDFMathTranslate | 继承 BabelDOC：“Large pages will be skipped”（超大页面会被跳过） | BabelDOC README |
| BabelDOC | 官方明确超大页面会被跳过 | BabelDOC README |

### 6.5 扫描件

| 项目 | 已知问题 | 证据来源 |
| --- | --- | --- |
| Docling | OCR 支持完整（RapidOCR/EasyOCR/Tesseract），但识别质量取决于引擎与扫描质量；中文/英文混合需选对引擎语言 | 官方文档 |
| GROBID | **无内置 OCR**，扫描件必须先外部 OCR；OCR 质量差会导致正文丢失、参考文献分段错误 | GROBID issue #507 |
| MinerU | 自动 OCR（109 语言）；扫描质量依赖清晰度；4.0.0–4.0.5 advanced 档存在“静默丢弃文本块”回归（issue #5565），需避开该版本区间 | issue #5565、官方限制 |
| PDFMathTranslate | OCR 实验性、仅白底扫描；已有文字的页面上的局部扫描会跳过；手写/行内公式可能错 | README |
| BabelDOC | OCR auto/on/off；80% 无文本页抛 ScannedPDFError；workaround 仅白底黑字 | README |

### 6.6 失败模式对 PRD 的影响

- PRD 要求“图片提取失败不得静默删除，必须标记并回退原 PDF 页面”（第 6.3 节）。Docling/MinerU 的结构化输出可以支撑“标记失败 + 回退”；PDFMathTranslate/BabelDOC 作为 PDF 生成器无法提供这种块级失败信息。
- PRD 要求“作者姓名不得混入词汇榜”（第 9.3 节）。Docling 当前不提取作者，反而降低了“作者被当作普通文本”的干扰，但也意味着作者信息需要 GROBID 或规则补充。
- PRD 要求“参考文献首版保留英文”（第 6.6 节）。Docling/MinerU 均会把参考文献作为文本块输出，可直接按 block_type=reference 跳过翻译；GROBID 可额外提供结构化参考文献。

---

## 7. 结论：首选、备选与不采用理由

### 7.1 首选：Docling（主解析引擎）+ GROBID（学术结构补充）

**选择 Docling 的理由：**

1. **架构匹配**：DoclingDocument 是统一的结构化文档模型，元素自带类型、阅读顺序、页码与 bbox（provenance），可直接映射 PRD 的 `PaperDocument` / `DocumentBlock` / `FigureAsset`。
2. **能力覆盖**：多栏阅读顺序、图片导出、表格结构、公式转 LaTeX、DOCX、OCR 全部具备；且各能力可独立开关，便于按 PRD 验收标准逐项验证。
3. **许可证最友好**：代码 MIT，模型 CDLA-Permissive-2.0 / Apache-2.0 / MIT，适合闭源商业产品；无 AGPL 传染。
4. **部署成本最低**：Python ≥3.10，纯 pip 可装；CPU 可完整运行；官方支持离线与气隙环境；官方 docling-serve 镜像有 CPU 版（4.4GB）。
5. **可替换性**：`DocumentParser` 接口屏蔽解析器差异（PRD 12.5），Docling 作为首选实现，不影响后续替换或增加第二个引擎。

**为什么必须配 GROBID：**

- Docling 的标题/作者/参考文献元数据提取尚在路线图（README “Coming soon”），而 PRD 需要 `Paper.title`、`authors`、`abstract`、`references`。
- GROBID 是学术论文元数据与参考文献结构化的成熟方案（Apache-2.0，Java 21），与 Docling 互补：Docling 出正文/图片/坐标，GROBID 出元数据/参考文献。
- GROBID 可先用轻量 `crf` 镜像（0.42GB，纯 CPU）；只有需要深度学习头衔模型时才使用 `full` 镜像（9.25GB，GPU 4GB+）。首版建议先用 crf + 规则，验证后再决定是否上 full。

**首选方案的风险与缓解：**

| 风险 | 缓解 |
| --- | --- |
| 作者区/参考文献元数据弱 | 用 GROBID 补充；文档级元数据以 GROBID 为准 |
| 密集矢量/超大页面慢或被拒 | 预处理检测页面尺寸；超限页面回退原 PDF 页截图（PRD 允许的回退策略）；设置超时与资源上限 |
| 图片输出内存随页数增长 | 采用分页/分批解析；配置 `images_scale`；大文档拆批（验证阶段实测） |
| DOCX 图片/公式质量待验证 | 在验证阶段用带图/表的 DOCX 样本实测；不足时 DOCX 走独立解析路径 |
| OCR 默认引擎语言 | 默认 RapidOCR 中文优先；英文论文需显式配置英文或使用 Tesseract/EasyOCR；验证阶段锁定 |

### 7.2 备选：MinerU（仅作 Docling 失败样本的隔离 fallback）

**选择 MinerU 作为备选的候选理由：**

1. 复杂版面、扫描件、公式与表格识别能力强；JSON 输出（content_list）带 `page_idx`、`bbox`、`img_path`，同样能映射 PaperDocument。
2. 4.4.0 对超长页面有自适应分页，解决了此前的一类失败。
3. 支持 DOCX 与 109 语言 OCR。

**为什么不是首选：**

1. **许可证**：代码是 Apache-2.0 + 附加条款（线上服务需标明使用 MinerU；MAU 1 亿/月收入 2000 万美元门槛），核心 VLM 权重是 AGPL-3.0。对本产品而言，附加条款本身可接受，但 VLM 权重 AGPL 需法务确认；若只用 basic 档（Apache-2.0 小模型），能力是否够用需验证。
2. **部署成本**：standard/advanced 需要 GPU（8GB+ 显存规划起点）、16GB+ 系统内存、官方 Docker 基于 vllm（GPU 必需），镜像/磁盘成本显著高于 Docling；CPU 只能跑 basic。
3. **稳定性**：4.0.0–4.0.5 有 advanced 档静默丢弃文本块的回归；作者区分组问题已复现；版本间行为差异大。
4. **元数据**：同样不提供学术元数据结构化（标题/作者/参考文献），仍需 GROBID 或规则补充。

**备选使用方式（若验证通过）：**

- 仅在 Docling 解析失败或质量不达标的样本上启用；
- 独立容器、独立进程，不修改 MinerU 代码；
- 优先使用 Apache-2.0 小模型档位；若必须启用 VLM，先完成法务审批；
- 输出统一转换为 PaperDocument 后再入库，业务层不感知。

### 7.3 补充：GROBID 的定位（不作为主解析器）

GROBID 单独不能承担主解析器职责：不提取图片、不转公式 LaTeX、无表格结构、无坐标、无 DOCX、无内置 OCR。但它有：

- 学术论文标题/作者/机构/摘要/关键词/章节/参考文献的结构化提取（TEI XML）；
- Apache-2.0；
- 轻量 crf 镜像 0.42GB，CPU 即可运行。

因此定位为**元数据与参考文献的补充模块**，与 Docling 组成 “正文解析（Docling） + 学术结构（GROBID）” 双引擎。

### 7.4 不采用：PDFMathTranslate

**理由：**

1. **AGPL-3.0**：作为网络服务组件会触发源码开放义务，闭源产品不可接受。
2. **架构不匹配**：产品形态是生成双语 PDF，不输出结构化文档、块级坐标、图片资源清单；本项目需要 HTML 阅读器 + PaperDocument，反向解析它的 PDF 等于重做解析。
3. **能力缺口**：无 DOCX；多栏重排有限；OCR 实验性；表格不重建。
4. **定位**：可作为“公式保护、排版重建、翻译缓存”思路的技术参考，但**不复制代码、不服务化集成**。

### 7.5 不采用：BabelDOC

**理由：**

1. **AGPL-3.0**：同上，服务化集成触发源码开放义务。
2. **官方自述限制**：作者区/参考文献解析错误、线条不支持、超大页面跳过、表格实验性且默认关闭、跨栏段落未完成；API 明确为内部接口，CLI 不提供技术支持。
3. **架构不匹配**：输出双语 PDF，不是结构化文档；无 DOCX。
4. **定位**：仅作 PDF 重建与术语表机制的思路参考。

### 7.6 选型结论一句话

> 正文解析用 Docling，学术元数据用 GROBID，MinerU 作为隔离的 fallback 候选；PDFMathTranslate 与 BabelDOC 因 AGPL 与产品形态双重原因不采用，只借鉴思路。

---

## 8. 五步验证方案（只给方案，不执行安装）

> 以下步骤在进入“第四阶段：文档解析”前执行；本阶段只写方案，不安装任何依赖。

### 第 1 步：建设测试集（约 1 人日）

从公开渠道（arXiv、开放获取期刊）准备 15–20 篇样本，覆盖 PRD 第 19 章验收场景：

| 样本类型 | 数量 | 重点验证 |
| --- | --- | --- |
| 标准双栏论文（含公式/表格） | 4 | 阅读顺序、图片位置、公式块、表格 |
| 三栏/复杂版面论文 | 2 | 多栏顺序、图文混排 |
| 扫描版 PDF | 2 | OCR 质量、文本块完整性 |
| 公式密集论文 | 2 | LaTeX 转换、公式保护 |
| 多页表格/参考文献长表 | 2 | TableFormer 重复问题、参考文献跳过翻译 |
| 矢量图/海报式超大页面 | 2 | 耗时、内存、渲染上限、回退策略 |
| DOCX（带图/表/公式） | 3 | DOCX 图片与表格保留 |
| 复杂作者区（多机构） | 2 | 作者-机构归属（Docling + GROBID 对比） |
| 老论文/差 OCR 扫描 | 1 | GROBID 预处理必要性 |

每篇记录：来源 URL、页数、是否扫描、页面尺寸、图片数量、公式数量、表格数量、许可（仅内部测试用）。

### 第 2 步：合规与依赖预审（约 0.5 人日，可与第 1 步并行）

1. 锁定版本：Docling 2.157.0、GROBID 0.9.1、MinerU 4.4.0（备选）、Python 3.11/3.12、Java 21。
2. 建立第三方许可证清单（PRD 22.1 要求）：
   - Docling：代码 MIT；模型逐项登记（docling-models 的 layout/TableFormer、CodeFormulaV2、RapidOCR/EasyOCR/Tesseract 模型、可选 VLM）。
   - GROBID：Apache-2.0；模型随发行包，登记训练数据来源说明。
   - MinerU（若验证）：代码附加条款 + VLM 权重 AGPL-3.0 + 小模型 Apache-2.0。
3. 法务确认：AGPL 权重是否可用；MinerU 附加条款（标注义务、规模门槛）是否接受。
4. 部署基线确认：Docker 镜像 digest、磁盘（MinerU 20GB+ 规划）、内存（GROBID fulltext 4GB+）、GPU 是否需要。

### 第 3 步：结构化输出验证（约 2 人日）

对同一测试集分别运行 Docling（首选）与 MinerU（备选），并统一转换为 PaperDocument 映射，检查：

- block 顺序是否与阅读顺序一致；
- `page_number`、`bounding_box` 是否可读且准确；
- 图片是否导出为独立文件、与图注关联、出现在正确位置（PRD 19.2）；
- 表格是否可结构化（行/列/合并单元格）；
- 公式是否独立成块、LaTeX 是否正确（开启 enrichment）；
- DOCX 的图片/表格/公式保留情况；
- 输出 JSON 能否稳定反序列化为统一 schema。

统计指标：解析成功率（目标 ≥95%）、图片保留率（目标 100%）、标题/章节识别率、表格成功率、公式 LaTeX 成功率。

### 第 4 步：失败模式专项验证（约 1.5 人日）

对每类已知失败设计最小复现，记录失败率、耗时、内存峰值与回退表现：

| 专项 | 验证内容 | 通过标准 |
| --- | --- | --- |
| 作者区 | 多机构论文的作者-单位归属；Docling + GROBID 联合结果 | 作者姓名与机构正确关联率 ≥90%；否则启用人工/规则兜底 |
| 参考文献 | 多页参考文献表（TableFormer V2 重复问题）、参考文献不翻译 | 无重复爆量；reference 块正确标记并跳过翻译 |
| 矢量图 | 密集矢量页耗时、图片完整导出 | 单页耗时在阈值内；图片与页面截图回退可用 |
| 超大页面 | 页面尺寸上限、自适应分页/跳过行为 | 不崩溃；有明确的回退（原 PDF 页截图） |
| 扫描件 | OCR 文本准确率抽样、文本块完整性 | 抽样字符准确率达到约定阈值；失败页有标记 |

### 第 5 步：结论评审与选型冻结（约 0.5 人日）

1. 按 PRD 第二十四章指标打分：标准 PDF ≥95%、DOCX ≥95%、图片保留率 100%、段落对应率 100%、术语保护测试集 ≥98%（术语部分不依赖解析器，但依赖 block 边界）。
2. 输出《文档解析验证报告 v1》，包含：各样本通过/失败明细、性能数据、失败模式清单、回退策略、许可证结论。
3. 交架构设计师与负责人审批；批准后冻结“首选 + 备选 + 版本号 + 部署形态”，再进入第四阶段编码。

---

## 9. 风险与待确认事项

| 编号 | 事项 | 影响 | 处理建议 |
| --- | --- | --- | --- |
| R-01 | Docling 元数据（作者/参考文献）仍为 Coming soon | PRD 需要 title/authors/references | 以 GROBID 补充；或首版用启发式 + 用户可编辑 |
| R-02 | Docling 公式 enrichment 默认关闭，CodeFormulaV2 约 1.3GB | 首次部署需额外下载；CPU 推理耗时 | 部署时预下载模型；按需开启，失败回退原公式图片 |
| R-03 | Docling 图片导出内存随页数增长 | 长文档可能 OOM | 分批解析、限制并发、降 `images_scale`；实测确定阈值 |
| R-04 | 超大/矢量页面被拒或极慢 | 解析失败 | 预处理页面尺寸检测；超限页面回退原 PDF 截图（PRD 允许） |
| R-05 | MinerU VLM 权重 AGPL-3.0 | 法务合规 | 优先 basic 档 Apache-2.0 小模型；必须用 VLM 时先法务审批 |
| R-06 | MinerU 附加条款：线上服务需标明使用 MinerU | 产品展示义务 | 若采用，需在关于页/文档中标注 |
| R-07 | GROBID 模型训练数据版权 | 合规清单 | 在第三方许可证清单中登记说明；由负责人确认 |
| R-08 | PDFMathTranslate/BabelDOC 的 AGPL | 不可服务化集成 | 明确“只借鉴思路、不复制代码”；代码审查时防止误引入 |
| R-09 | 版本行为差异（MinerU 4.0.x 回归、Docling TableFormer V2 缺陷） | 质量不稳定 | 验证时锁定具体版本与模型；记录升级策略 |
| R-10 | 扫描件 OCR 质量 | 影响正文与词汇提取 | 验证阶段抽样；必要时引入预处理（去噪、纠偏） |

### 待负责人/架构师确认

1. 是否接受“Docling + GROBID”双引擎的首版组合（两个服务，部署复杂度略增）？
2. GROBID 首版用 crf 轻量镜像（0.42GB，CPU）还是 full 镜像（9.25GB，GPU 4GB+）？
3. MinerU 是否进入验证范围（作为 fallback）；若进入，是否接受 basic 档（Apache-2.0 小模型）作为默认，VLM 档需法务单独审批？
4. Docling 的公式 enrichment（LaTeX）是否列入 MVP 验证项，还是首版仅做“公式保护 + 原图回退”？

---

## 附录 A：版本与信息来源（查询日期 2026-12-08）

### Docling

- GitHub 仓库 API：license MIT，default_branch main，pushed_at 2026-12-08
  https://api.github.com/repos/docling-project/docling
- README（MIT、Python 3.10+、OCR、公式、布局、DOCX、离线）：
  https://raw.githubusercontent.com/docling-project/docling/main/README.md
- PyPI 2.157.0（Python <4.0, >=3.10）：
  https://pypi.org/project/docling/
- 模型许可（layout/TableFormer，CDLA-Permissive-2.0 + Apache-2.0）：
  https://huggingface.co/ds4sd/docling-models
- CodeFormulaV2（CDLA-Permissive-2.0，0.3B，输出 LaTeX）：
  https://huggingface.co/docling-project/CodeFormulaV2
- Enrichments 官方文档（公式用 CodeFormula 输出 LaTeX，多数 enrichment 默认关闭）：
  https://docling-project.github.io/docling/usage/enrichments/
- 图片导出示例：
  https://docling-project.github.io/docling/_generated/examples/export_figures/
- docling-serve 镜像与体积：
  https://github.com/docling-project/docling-serve
- 已知 issue：#3553（TableFormer V2 多页表重复）、#4163（图片输出内存）、#4490（矢量页慢）、#4694（LaTeX 源文件丢图）：
  https://github.com/docling-project/docling/issues/3553
  https://github.com/docling-project/docling/issues/4163
  https://github.com/docling-project/docling/issues/4490
  https://github.com/docling-project/docling/issues/4694

### GROBID

- GitHub 仓库 API：license Apache-2.0，default_branch master
  https://api.github.com/repos/grobidOrg/grobid
- 最新 release 0.9.1（2026-08-04）：
  https://api.github.com/repos/grobidOrg/grobid/releases/latest
- 安装文档（OpenJDK 21）：
  https://grobid.readthedocs.io/en/latest/Install-Grobid/
- Docker 文档（full 约 8GB、crf 约 500MB、内存与 GPU 要求）：
  https://grobid.readthedocs.io/en/latest/Grobid-docker/
- 无内置 OCR（issue #507）：
  https://github.com/grobidOrg/grobid/issues/507
- Docker Hub 体积（latest-full 9.25GB、latest-crf 0.42GB）：
  https://hub.docker.com/v2/repositories/lfoppiano/grobid/tags?page_size=10

### MinerU

- GitHub 仓库 API：license NOASSERTION（Other），default_branch master
  https://api.github.com/repos/opendatalab/MinerU
- README（Python >=3.11,<3.15、GPU/显存、Docker、DOCX、OCR、输出）：
  https://raw.githubusercontent.com/opendatalab/MinerU/master/README.md
- 许可证全文（Apache-2.0 + 附加条款：MAU 1 亿/收入 2000 万美元门槛、线上服务标注义务）：
  https://api.github.com/repos/opendatalab/MinerU/license
- PyPI 4.4.0：
  https://pypi.org/project/mineru/
- VLM 权重（AGPL-3.0，1.2B，Qwen2-VL 架构）：
  https://huggingface.co/opendatalab/MinerU2.5-2509-1.2B
- 传统小模型（Apache-2.0：PP-DocLayoutV2、PP-OCRv6、PP-FormulaNet、表结构模型）：
  https://huggingface.co/opendatalab/MinerU-4_models_torch
- 档位说明（flash/basic/standard/advanced、CPU/GPU）：
  https://raw.githubusercontent.com/opendatalab/MinerU/master/docs/en/usage/tiers.md
- 模型来源与离线（download/verify/local）：
  https://raw.githubusercontent.com/opendatalab/MinerU/master/docs/en/usage/model_source.md
- 已知 issue：#3921（作者-单位分组）、#5565（4.0.x advanced 静默丢块）：
  https://github.com/opendatalab/MinerU/issues/3921
  https://github.com/opendatalab/MinerU/issues/5565
- 4.4.0 长页面自适应分页（社区发布说明）：
  https://newreleases.io/project/github/opendatalab/MinerU/release/mineru-4.4.0-released

### PDFMathTranslate

- GitHub 仓库 API：license AGPL-3.0，default_branch main
  https://api.github.com/repos/PDFMathTranslate/PDFMathTranslate
- README（2.0 已迁移至 PDFMathTranslate-next、OCR 实验性、Ultrafast 限制）：
  https://raw.githubusercontent.com/PDFMathTranslate/PDFMathTranslate/main/README.md
- PDFMathTranslate-next README（基于 BabelDOC、AGPL v3）：
  https://raw.githubusercontent.com/PDFMathTranslate/PDFMathTranslate-next/main/README.md
- PyPI pdf2zh_next 2.10.2（Python <3.14, >=3.10，AGPL-3.0）：
  https://pypi.org/project/pdf2zh-next/
- LICENSE（AGPL-3.0）：
  https://raw.githubusercontent.com/PDFMathTranslate/PDFMathTranslate/main/LICENSE
- Docker Hub 体积（latest 约 1.45GB）：
  https://hub.docker.com/v2/repositories/byaidu/pdf2zh/tags?page_size=10
- DocLayout-YOLO ONNX 模型（Apache-2.0 标注）：
  https://huggingface.co/wybxc/DocLayout-YOLO-DocStructBench-onnx
- DocLayout-YOLO 上游仓库（AGPL-3.0）：
  https://api.github.com/repos/opendatalab/DocLayout-YOLO

### BabelDOC

- GitHub 仓库 API：license AGPL-3.0，default_branch main
  https://api.github.com/repos/funstory-ai/BabelDOC
- README（作者区/参考文献错误、线条不支持、超大页面跳过、表格实验性、API 内部接口、离线资产包）：
  https://raw.githubusercontent.com/funstory-ai/BabelDOC/main/README.md
- PyPI 0.8.1（Python <3.15, >=3.11）：
  https://pypi.org/project/BabelDOC/
- LICENSE（AGPL-3.0）：
  https://raw.githubusercontent.com/funstory-ai/BabelDOC/main/LICENSE

---

**报告结束。本报告未执行任何安装或运行命令；所有结论以验证阶段实测为准。**

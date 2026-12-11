# PaperLingo AI

PaperLingo AI 是一个面向英文论文的双语阅读与词汇学习工具。导入 PDF、DOCX 或可公开下载的论文链接后，可以按段落对照英文原文和中文译文，查看原图、公式与表格，并把阅读中遇到的单词加入个人词库。

## 当前功能

| 功能 | 当前实现 |
| --- | --- |
| 论文导入 | 拖拽或选择 PDF / DOCX。支持 arXiv 页面及可公开下载的 PDF 链接。论文库支持列表、搜索、改名、删除和查看原件。 |
| 结构化解析 | 将论文拆分为章节和内容块。PDF 可提取嵌入图片，也可在识别到图形区域时从原页裁出整图。DOCX 可读出段落、表格和内嵌图片。 |
| 学术翻译 | 使用 DeepSeek 按块将英文翻译为中文。支持批处理、术语占位符校验和失败重试。独立公式、表格、代码、参考文献及符合过滤规则的短图注片段保留原文。 |
| 双语阅读 | 原文、译文、双语三种模式。支持目录跳转、字号和双语排布设置、阅读进度恢复、插图放大和跳回原 PDF 页。缺失译文时显示原文。 |
| 词汇学习 | 点击受保护术语查看解释。原文双击或划词后可手动收藏，按需生成释义。个人词库支持搜索、取消收藏、复习和依据评分安排下次复习。 |
| 后台处理 | 导入、解析和翻译进度可轮询，支持取消和重试。解析完成后可先阅读原文。阅读器可重新解析原文件，替换解析结果和旧译文，并重新翻译可译内容。 |

## 快速开始

### 1. 准备运行环境

- 安装 Python 3.13 或更高版本、[uv](https://docs.astral.sh/uv/) 和带 npm 的 Node.js。Node.js 可使用 22 版本。
- 启动可连接的 PostgreSQL 与 Redis。为项目创建一个空的 PostgreSQL 数据库，并让应用账号拥有建表权限。FastAPI 首次启动时会初始化表和基础数据。
- 在 `backend/` 下新建本地 `.env`，填写下方列出的连接配置。配置 DeepSeek API Key 后可生成译文和按需释义，原文解析与阅读可独立使用。

### 2. 启动后端

在仓库根目录打开一个终端。

```powershell
cd backend
uv sync --locked
uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8000
```

后端提供 `/docs`（Swagger UI）、`/healthz`（存活）和 `/readyz`（依赖就绪）。默认随 API 启动内联 Worker。

### 3. 启动前端

在仓库根目录另开一个终端。

```powershell
cd frontend
npm ci
npm run dev
```

打开 [PaperLingo AI](http://127.0.0.1:5173)。Vite 开发服务器将 API 请求代理到本地 8000 端口。执行 `npm run build` 可生成 `frontend/dist/`。单独托管静态产物时，需要为同源 API 路径配置反向代理。

Windows 根目录的 `一键启动.cmd` 适用于已有 `backend/.venv` 和项目原本使用的 Docker 容器的本地环境。新环境使用上述命令即可。

### 环境变量

配置项由 [后端配置模块](backend/app/config.py) 读取。请将连接凭据和密钥保存在本地环境中。

| 用途 | 变量名 |
| --- | --- |
| PostgreSQL | `PAPERLINGO_DB`（可填完整连接串，也可与下列数据库参数组合使用） |
| 数据库参数 | `PAPERLINGO_DB_HOST`、`PAPERLINGO_DB_PORT`、`PAPERLINGO_DB_NAME`、`PAPERLINGO_DB_USER`、`PAPERLINGO_DB_ECHO` |
| Redis | `REDIS_URL` |
| DeepSeek | `DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL`、`DEEPSEEK_TIMEOUT_SECONDS` |
| 鉴权与媒体 | `AUTH_MODE`、`PAPERLINGO_SECRET_KEY`、`SEED_OWNER_EMAIL`、`MEDIA_TOKEN_TTL_SECONDS` |
| Worker 和文件 | `RUN_INLINE_WORKER`、`STORAGE_DIR` |
| 上传与 URL 导入 | `MAX_PDF_MB`、`MAX_DOCX_MB`、`MAX_PDF_PAGES`、`URL_FETCH_TIMEOUT_SECONDS`、`URL_MAX_REDIRECTS`、`URL_MAX_DOWNLOAD_MB` |
| 翻译与词汇 | `TRANSLATE_BATCH_MAX_BLOCKS`、`TRANSLATE_TOKEN_BUDGET`、`TRANSLATE_CONCURRENCY`、`VOCAB_BATCH_TOKEN_BUDGET` |
| 服务 | `CORS_ORIGINS`、`LOG_LEVEL` |

使用分项数据库配置时，`PAPERLINGO_DB` 填数据库密码。当前默认运行在本地单用户模式。

## 架构与目录

前端采用 **Vue 3、Vite 6、自定义 CSS 和 Hash 路由**。后端采用 **Python、FastAPI、Pydantic、SQLAlchemy**。**PostgreSQL** 保存论文元数据、解析块、译文、任务状态、阅读进度和词库。**Redis** 提供任务队列和翻译缓存，**本地文件系统**保存原件及插图。PDF 解析基于 **PyMuPDF**，DOCX 解析基于 **python-docx**，翻译和按需释义接入 **DeepSeek**。

```text
导入本地文件或公开链接
    → FastAPI 接收并创建任务
    → Redis 队列交给 Worker 下载、解析与翻译
    → 原件和插图落盘，章节、内容块和译文写入 PostgreSQL
    → Vue 阅读器按块展示，用户可收藏并复习词汇
```

| 路径 | 内容 |
| --- | --- |
| [frontend/src](frontend/src) | 首页、导入、论文库、阅读器、词库、复习、设置 |
| [backend/app/api](backend/app/api) | 导入、阅读、翻译、任务、术语、词库、鉴权与健康检查 API |
| [backend/app/parsers](backend/app/parsers) | PDF / DOCX 解析与解析器选择 |
| [backend/app/services](backend/app/services) | 论文、解析、翻译、阅读与学习逻辑 |
| [backend/app/tasks](backend/app/tasks) | Redis 队列、任务运行及恢复 |
| [backend/app/translators](backend/app/translators) | DeepSeek 客户端和提示词 |
| [backend/scripts](backend/scripts) | URL 导入、任务恢复验证脚本及隔离测试服务 |
| [docs](docs) | PRD、架构、接口、数据库、设计和测试记录 |

## 使用范围与路线图

- **解析边界**　PDF 章节、公式与图形区域依赖版面识别。扫描件、复杂多栏和部分矢量图可能提取不完整，可从阅读器回到原 PDF 对照。默认上传上限为 PDF 50 MB、DOCX 20 MB，PDF 页数上限为 500 页。
- **翻译边界**　用于翻译或生成释义的文本和必要上下文会发送到配置的模型服务。译文质量和耗时取决于文档及模型。公式、引用和表格可保留原文，表格译文属于路线图。
- **账号**　后端包含注册与登录 API。当前前端按本地单用户流程使用，多用户入口和部署验收仍待完成。
- **PRD 规划**　论文问答、长难句解释、章节总结、高亮批注、译文编辑、双语 DOCX 导出、Zotero 集成和多人协作。详见 [产品需求](docs/PRD/PRD_论文双语阅读与英语学习平台.md)。

## 演示资料

- [Symmetry 论文 PDF](symmetry-11-00694.pdf) 可用于体验导入、图表展示和双语阅读。来源为 *Symmetry* 2019, 11(5), 694，见[期刊原文](https://doi.org/10.3390/sym11050694)和 [CC BY 4.0 许可](https://creativecommons.org/licenses/by/4.0/)。
- [《Attention Is All You Need》PDF](注意力机制.pdf) 和[单页样例](backend/data/samples/sample.pdf)可用于测试论文解析。作者为 Ashish Vaswani 等，见 [arXiv 原文页](https://arxiv.org/abs/1706.03762)。
- [示意图 DOCX](示意图.docx) 可用于体验 DOCX 内嵌图片的解析和展示。
- [奶龙演示图片](frontend/public/brand/local-nailong)来源为第七印象文化传媒（深圳）有限公司的官方素材。[原创 SVG 插画](frontend/public/brand)也随仓库提供，页面装饰组件在演示图片缺失时会回退到 SVG。

## 验证

可先用一份有权限使用的 PDF 检查「导入 → 进度 → 原文阅读 → 双语对照 → 收藏 → 复习」。翻译与释义检查需要配置 DeepSeek。进一步的手工测试用例和历史记录见 [测试文档](docs/testing)，接口定义见 [接口规范](docs/api/API-接口规范-v1.md)。
